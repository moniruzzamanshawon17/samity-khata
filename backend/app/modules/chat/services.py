from datetime import date

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.exceptions import ServiceUnavailableError, TooManyRequestsError
from app.integrations.llm.base import ChatMessage, ChatModel, LLMError
from app.integrations.llm.prompts import build_system_prompt
from app.modules.auth.models import User
from app.modules.auth.scope import NO_SAMITY, samity_scope
from app.modules.chat.models import ChatUsage
from app.modules.chat.schemas import ChatRequest, ChatResponse, ToolUse
from app.modules.chat.tools import ChatTools
from app.modules.samities.models import CHAT_QUOTA, Samity, SamityPlan

# Per person, so one member can't use up the samity's monthly quota in a burst.
PER_USER_LIMIT, PER_USER_WINDOW = 10, 60


class ChatService:
    def __init__(self, session: AsyncSession, model: ChatModel | None) -> None:
        self.session = session
        self.model = model

    async def reply(self, user: User, data: ChatRequest) -> ChatResponse:
        if self.model is None:
            raise ServiceUnavailableError(
                "Chat model is not configured: set LLM_API_KEY and LLM_MODEL"
            )
        ratelimit.check(f"chat:user:{user.id}", PER_USER_LIMIT, PER_USER_WINDOW)
        await self._count_question(user)

        tools = ChatTools(self.session, user)
        system = build_system_prompt(
            name=user.name, role=user.role, own_members=await tools.own_members()
        )
        messages = [ChatMessage(turn.role, turn.content) for turn in data.history]
        messages.append(ChatMessage("user", data.message))

        try:
            result = await self.model.run(
                system=system, messages=messages, tools=tools.specs(), execute=tools.execute
            )
        except LLMError as exc:
            raise ServiceUnavailableError(str(exc)) from None

        return ChatResponse(
            reply=result.reply,
            sources=tools.sources,
            tools_used=[ToolUse(name=c.name, args=c.args) for c in result.tool_calls],
        )

    async def _count_question(self, user: User) -> None:
        """Count this question against the samity's monthly plan quota.

        The count is bumped atomically (INSERT ... ON CONFLICT DO UPDATE), so
        concurrent questions can't both slip past the limit. If the limit is
        exceeded, the request fails and the session rolls the bump back."""
        samity_id = samity_scope(user)
        if samity_id is None or samity_id == NO_SAMITY:
            return  # the platform operator, or a member not yet linked
        samity = await self.session.get(Samity, samity_id)
        if samity is None:
            return
        quota = CHAT_QUOTA[SamityPlan(samity.plan)]
        month = date.today().replace(day=1)
        stmt = (
            insert(ChatUsage)
            .values(samity_id=samity_id, month=month, questions=1)
            .on_conflict_do_update(
                index_elements=[ChatUsage.samity_id, ChatUsage.month],
                set_={"questions": ChatUsage.questions + 1},
            )
            .returning(ChatUsage.questions)
        )
        plan = samity.plan  # read now: rollback below expires the object
        used = (await self.session.execute(stmt)).scalar_one()
        if used > quota:
            await self.session.rollback()
            raise TooManyRequestsError(
                f"This samity has used all {quota} assistant questions for this month "
                f"on the {plan} plan. Upgrade the plan or wait until next month."
            )
