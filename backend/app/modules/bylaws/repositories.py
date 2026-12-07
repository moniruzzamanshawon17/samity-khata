from collections.abc import Sequence

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.bylaws.models import BylawChunk, BylawDocument
from app.modules.samities.models import Samity


class BylawRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_title_for_update(self, title: str, samity_id: int | None) -> BylawDocument | None:
        owner = BylawDocument.samity_id.is_(None) if samity_id is None else BylawDocument.samity_id == samity_id
        result = await self.session.execute(
            select(BylawDocument).where(BylawDocument.title == title, owner).with_for_update()
        )
        return result.scalar_one_or_none()

    async def list_documents(self, samity_id: int | None = None) -> Sequence[BylawDocument]:
        """Every document, or one samity's plus the shared (samity_id NULL) ones."""
        stmt = select(BylawDocument)
        if samity_id is not None:
            stmt = stmt.where(
                (BylawDocument.samity_id == samity_id) | BylawDocument.samity_id.is_(None)
            )
        result = await self.session.execute(stmt.order_by(BylawDocument.id))
        return result.scalars().all()

    async def document_ids_for_samity(self, samity: Samity) -> list[int]:
        """All documents of a samity (e.g. English and Bangla), plus the one its
        bylaw_document_id points at."""
        result = await self.session.execute(
            select(BylawDocument.id).where(BylawDocument.samity_id == samity.id)
        )
        ids = set(result.scalars().all())
        if samity.bylaw_document_id is not None:
            ids.add(samity.bylaw_document_id)
        return sorted(ids)

    async def shared_document_ids(self) -> list[int]:
        """Platform-wide template bylaws (not owned by any samity)."""
        result = await self.session.execute(
            select(BylawDocument.id).where(BylawDocument.samity_id.is_(None))
        )
        return sorted(result.scalars().all())

    async def delete_chunks(self, document_id: int) -> None:
        await self.session.execute(delete(BylawChunk).where(BylawChunk.document_id == document_id))

    async def search(
        self,
        query_vector: list[float],
        *,
        threshold: float,
        limit: int,
        document_ids: list[int] | None = None,
    ) -> list[tuple[BylawChunk, float]]:
        """Chunks closest to the query by cosine similarity, best first."""
        distance = BylawChunk.embedding.cosine_distance(query_vector)
        stmt = select(BylawChunk, (1 - distance).label("similarity")).where(
            distance <= 1 - threshold
        )
        if document_ids is not None:
            stmt = stmt.where(BylawChunk.document_id.in_(document_ids))
        result = await self.session.execute(stmt.order_by(distance).limit(limit))
        return [(chunk, float(similarity)) for chunk, similarity in result.all()]

    async def get_document(self, document_id: int) -> BylawDocument | None:
        return await self.session.get(BylawDocument, document_id)

    async def chunks_of(self, document_id: int) -> Sequence[BylawChunk]:
        result = await self.session.execute(
            select(BylawChunk)
            .where(BylawChunk.document_id == document_id)
            .order_by(BylawChunk.position)
        )
        return result.scalars().all()