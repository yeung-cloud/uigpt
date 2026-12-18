import asyncio
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.core.storage import ObjectStorage
from veylo.domain.commerce import policy
from veylo.domain.models import Asset, AssetVersion, ObjectIntent, User


class AssetAccessDeniedError(PermissionError):
    pass


class AssetService:
    """User-isolated unified asset & version management."""

    def __init__(self, storage: ObjectStorage, cfg=None, *, historical=None) -> None:
        self.storage = storage
        self.cfg = cfg
        self.stores = {**(historical or {}), storage.provider_name: storage}

    def _key(self, storage, uid, asset, version):
        prefix = f"veylo/{storage.target}" if storage.provider_name == "cos" else "veylo"
        return f"{prefix}/{uid}/{asset}/{version}"

    async def _put(self, db, uid, asset, version, data):
        key = self._key(self.storage, uid, asset, version)
        if self.cfg and self.cfg.commercial:
            limits, _ = await policy(db, self.cfg)
            await db.scalar(select(User.id).where(User.id == uid).with_for_update())
            used = await db.scalar(select(func.sum(AssetVersion.size_bytes)).where(AssetVersion.user_id == uid))
            if (len(data) > limits.max_upload_mb * 1048576
                    or (used or 0) + len(data) > limits.max_storage_mb * 1048576):
                raise HTTPException(413, "文件超出单次上传或存储空间上限")
        journal = self.storage.provider_name == "cos" and db.get_bind().dialect.name == "postgresql"
        if journal:
            async with AsyncSession(bind=db.bind) as writer:
                writer.add(ObjectIntent(object_key=key))
                await writer.commit()
        await asyncio.to_thread(self.storage.put_bytes, key, data)
        if journal:
            await db.execute(delete(ObjectIntent).where(ObjectIntent.object_key == key))
        return key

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
        object_key = await self._put(db, user_id, asset_id, version_id, data)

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
        asset = await db.scalar(select(Asset).where(
            Asset.id == asset_id, Asset.user_id == user_id).with_for_update().execution_options(populate_existing=True))
        if not asset:
            raise AssetAccessDeniedError("资产不存在或无权访问")
        existing_res = await db.execute(
            select(AssetVersion)
            .where(AssetVersion.asset_id == asset_id, AssetVersion.user_id == user_id)
            .order_by(AssetVersion.version_number.desc())
        )
        existing = existing_res.scalars().all()
        next_num = (existing[0].version_number + 1) if existing else 1
        version_id = uuid4().hex
        object_key = await self._put(db, user_id, asset_id, version_id, data)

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
        storage = self.stores.get(ver.storage_provider)
        if not storage or ver.object_key != self._key(storage, user_id, asset.id, ver.id):
            raise AssetAccessDeniedError("存储来源或对象归属不匹配")
        data = await asyncio.to_thread(storage.get_bytes, ver.object_key)
        return asset, ver, data
