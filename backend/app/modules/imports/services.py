"""Importing a samity's existing register (paper khata typed into Excel).

Onboarding is where a samity decides whether to switch, so the import is
all-or-nothing and can be checked first:

1. dry_run=true: every row is validated (same rules as POST /members) and
   every problem is reported with its spreadsheet row number. Nothing is saved.
2. dry_run=false: if any row is invalid, nothing is saved (422 with the same
   report). Otherwise all members, and an opening savings deposit for each
   row that has one, are saved in ONE database transaction.
"""

from datetime import date, datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook, load_workbook
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, UnprocessableError
from app.modules.audit.services import audit
from app.modules.auth.models import User
from app.modules.auth.scope import narrow
from app.modules.imports.schemas import ImportResult, ImportRowResult
from app.modules.members.models import Member
from app.modules.members.schemas import MemberCreate
from app.modules.reports.excel import add_sheet, to_bytes
from app.modules.samities.models import Samity
from app.modules.transactions.models import Transaction, TransactionType

COLUMNS = ["member_no", "name", "phone", "joined_on", "opening_savings_taka"]
MAX_ROWS = 2000
MAX_BYTES = 5 * 1024 * 1024


def template() -> bytes:
    wb = Workbook()
    add_sheet(
        wb, "Members", COLUMNS,
        [["SSR-0001", "Rahima Begum", "01712345601", "2024-01-01", 12000],
         ["SSR-0002", "Karim Mia", "01812345602", "2024-03-01", 0]],
        first=True,
    )
    return to_bytes(wb)


def _cell_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = str(value).strip()
    return text or None


def _phone(value: Any) -> str | None:
    text = _cell_text(value)
    if text and text.isdigit() and len(text) == 10 and text.startswith("1"):
        text = "0" + text  # Excel drops the leading zero of 017...
    return text


def _date(value: Any) -> date | str | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return _cell_text(value)


class ImportService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def members(self, user: User, data: bytes, *, samity_id: int | None, dry_run: bool) -> ImportResult:
        samity_id = narrow(user, samity_id)
        if samity_id is None:
            raise UnprocessableError("Choose a samity: samity_id")
        if await self.session.get(Samity, samity_id) is None:
            raise NotFoundError("Samity not found")
        if len(data) > MAX_BYTES:
            raise UnprocessableError("The file is larger than 5 MB")

        rows = self._read(data)
        existing = set(
            (await self.session.execute(select(Member.member_no).where(Member.samity_id == samity_id))).scalars()
        )
        seen: dict[str, int] = {}
        results: list[ImportRowResult] = []
        valid: list[tuple[MemberCreate, int]] = []

        for number, raw in rows:
            errors: list[str] = []
            member_no, name = _cell_text(raw.get("member_no")), _cell_text(raw.get("name"))
            opening = 0
            try:
                opening_taka = raw.get("opening_savings_taka") or 0
                opening = round(float(opening_taka) * 100)
                if opening < 0:
                    errors.append("opening_savings_taka cannot be negative")
            except (TypeError, ValueError):
                errors.append("opening_savings_taka must be a number")
            try:
                member = MemberCreate(
                    samity_id=samity_id,
                    member_no=member_no or "",
                    name=name or "",
                    phone=_phone(raw.get("phone")) or "",
                    joined_on=_date(raw.get("joined_on")) or date.today(),
                )
            except ValidationError as exc:
                member = None
                for err in exc.errors():
                    field = ".".join(str(p) for p in err["loc"]) or "row"
                    errors.append(f"{field}: {err['msg']}")
            if member_no:
                if member_no in existing:
                    errors.append(f"member_no {member_no} already exists in this samity")
                if member_no in seen:
                    errors.append(f"member_no {member_no} is repeated (also on row {seen[member_no]})")
                seen.setdefault(member_no, number)
            results.append(ImportRowResult(row=number, member_no=member_no, name=name, errors=errors))
            if member is not None and not errors:
                valid.append((member, opening))

        result = ImportResult(
            dry_run=dry_run, samity_id=samity_id, total_rows=len(rows),
            valid_rows=len(valid), created=0, rows=results,
        )
        if dry_run:
            return result
        if len(valid) != len(rows):
            raise UnprocessableError(
                f"{len(rows) - len(valid)} of {len(rows)} rows have problems; nothing was imported. "
                "Run with dry_run=true to see them."
            )

        created = [Member(**m.model_dump()) for m, _ in valid]
        self.session.add_all(created)
        await self.session.flush()  # assigns ids, inside the same transaction
        for row, (_, opening) in zip(created, valid):
            if opening > 0:
                self.session.add(
                    Transaction(
                        member_id=row.id, type=TransactionType.DEPOSIT, amount_paisa=opening,
                        occurred_on=row.joined_on,  # an opening balance, dated when they joined
                        recorded_by=user.id,
                    )
                )
        audit(self.session, actor_id=user.id, samity_id=samity_id, entity="import", entity_id=None,
              action="members", after={"created": len(created), "member_nos": [m.member_no for m in created]})
        await self.session.commit()
        return result.model_copy(update={"created": len(created)})

    def _read(self, data: bytes) -> list[tuple[int, dict[str, Any]]]:
        try:
            wb = load_workbook(BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise UnprocessableError("Not a readable .xlsx file; download the template and fill it in") from None
        ws = wb.worksheets[0]
        rows = ws.iter_rows(values_only=True)
        header = [(_cell_text(h) or "").lower() for h in next(rows, ())]
        missing = [c for c in COLUMNS[:4] if c not in header]
        if missing:
            raise UnprocessableError(f"Missing column(s): {', '.join(missing)}. Use the template's header row.")
        out = []
        for number, values in enumerate(rows, start=2):
            if values is None or all(v is None or str(v).strip() == "" for v in values):
                continue
            out.append((number, dict(zip(header, values))))
            if len(out) > MAX_ROWS:
                raise UnprocessableError(f"At most {MAX_ROWS} members per file")
        wb.close()
        if not out:
            raise UnprocessableError("The sheet has no member rows")
        return out
