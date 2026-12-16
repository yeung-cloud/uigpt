from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.core.storage import ObjectStorage
from veylo.domain.models import Asset, AssetVersion


class AssetAccessDeniedError(PermissionError):
    pass


class AssetService:
    """User-isolated unified asset & version management."""

    def __init__(self, storage: ObjectStorage) -> None:
        self.storage = storage

    async def create_asset(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        name: str,
        kind: str,
        mime_type: str,
        data: bytes,
        source: str = "upload",
        summary: str = "",
    ) -> tuple[Asset, AssetVersion]:
        asset_id = uuid4().hex
        version_id = uuid4().hex
        object_key = f"veylo/{user_id}/{asset_id}/{version_id}"
        self.storage.put_bytes(object_key, data)

        asset = Asset(
            id=asset_id,
            user_id=user_id,
            name=name,
            kind=kind,
            mime_type=mime_type,
            selected_version_id=version_id,
        )
        version = AssetVersion(
            id=version_id,
            asset_id=asset_id,
            user_id=user_id,
            version_number=1,
            parent_version_id=None,
            storage_provider=self.storage.provider_name,
            object_key=object_key,
            size_bytes=len(data),
            source=source,
            summary=summary,
        )
        db.add(asset)
        db.add(version)
        await db.flush()
        return asset, version

    async def add_version(
        self,
        db: AsyncSession,
        *,
        user_id: str,
        asset_id: str,
        data: bytes,
        source: str,
        summary: str = "",
        parent_version_id: str | None = None,
        select_as_current: bool = True,
    ) -> AssetVersion:
        asset = await self.get_asset(db, user_id=user_id, asset_id=asset_id)
        existing_res = await db.execute(
            select(AssetVersion)
            .where(AssetVersion.asset_id == asset_id, AssetVersion.user_id == user_id)
            .order_by(AssetVersion.version_number.desc())
        )
        existing = existing_res.scalars().all()
        next_num = (existing[0].version_number + 1) if existing else 1
        version_id = uuid4().hex
        object_key = f"veylo/{user_id}/{asset_id}/{version_id}"
        self.storage.put_bytes(object_key, data)

        ver = AssetVersion(
            id=version_id,
            asset_id=asset_id,
            user_id=user_id,
            version_number=next_num,
            parent_version_id=parent_version_id or asset.selected_version_id,
            storage_provider=self.storage.provider_name,
            object_key=object_key,
            size_bytes=len(data),
            source=source,
            summary=summary,
        )
        db.add(ver)
        if select_as_current:
            asset.selected_version_id = version_id
        await db.flush()
        return ver

    async def get_asset(self, db: AsyncSession, *, user_id: str, asset_id: str) -> Asset:
        res = await db.execute(select(Asset).where(Asset.id == asset_id))
        asset = res.scalar_one_or_none()
        if asset is None or asset.user_id != user_id:
            raise AssetAccessDeniedError("资产不存在或无权访问")
        return asset

    async def list_assets(self, db: AsyncSession, *, user_id: str) -> list[Asset]:
        res = await db.execute(
            select(Asset).where(Asset.user_id == user_id).order_by(Asset.created_at.desc())
        )
        return list(res.scalars().all())

    async def get_version_bytes(
        self, db: AsyncSession, *, user_id: str, version_id: str
    ) -> tuple[Asset, AssetVersion, bytes]:
        res = await db.execute(select(AssetVersion).where(AssetVersion.id == version_id))
        ver = res.scalar_one_or_none()
        if ver is None or ver.user_id != user_id:
            raise AssetAccessDeniedError("资产版本不存在或无权访问")
        asset = await self.get_asset(db, user_id=user_id, asset_id=ver.asset_id)
        data = self.storage.get_bytes(ver.object_key)
        return asset, ver, data
