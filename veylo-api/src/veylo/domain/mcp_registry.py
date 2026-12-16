from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.domain.models import McpServerRecord


class McpAccessDeniedError(PermissionError):
    pass


class McpRevokedError(PermissionError):
    pass


BUILTIN_MCP_DEFAULTS = [
    {
        "name": "Sculta 3D Engine",
        "kind": "builtin",
        "transport": "local-stdio (内置自托管)",
        "policy": "auto",
        "description": "本地参数化三维建模引擎，支持水密多面体网格与 glTF 2.0 (.glb) 导出。",
        "tools_json": [
            {"name": "sculta.model", "read_only": False, "destructive": False, "open_world": False},
            {"name": "sculta.inspect", "read_only": True, "destructive": False, "open_world": False},
        ],
    },
    {
        "name": "HyperFrames Studio",
        "kind": "builtin",
        "transport": "local-ffmpeg-worker (内置隔离渲染)",
        "policy": "writes",
        "description": "本地视频编排与 FFmpeg 成片渲染引擎，镜头生成与合成独立验收。",
        "tools_json": [
            {"name": "hyperframes.render", "read_only": False, "destructive": False, "open_world": False},
        ],
    },
]


class McpRegistryService:
    """User-isolated MCP server registration, policy management, and revocation enforcement."""

    @staticmethod
    async def ensure_builtins(db: AsyncSession, *, user_id: str) -> list[McpServerRecord]:
        res = await db.execute(
            select(McpServerRecord).where(
                McpServerRecord.user_id == user_id, McpServerRecord.kind == "builtin"
            )
        )
        existing = list(res.scalars().all())
        existing_names = {r.name for r in existing}
        for spec in BUILTIN_MCP_DEFAULTS:
            if spec["name"] not in existing_names:
                rec = McpServerRecord(user_id=user_id, status="connected", **spec)
                db.add(rec)
                existing.append(rec)
        await db.flush()
        return existing

    @staticmethod
    async def list_servers(db: AsyncSession, *, user_id: str) -> list[McpServerRecord]:
        await McpRegistryService.ensure_builtins(db, user_id=user_id)
        res = await db.execute(
            select(McpServerRecord)
            .where(McpServerRecord.user_id == user_id)
            .order_by(McpServerRecord.created_at.asc())
        )
        return list(res.scalars().all())

    @staticmethod
    async def add_custom_server(
        db: AsyncSession,
        *,
        user_id: str,
        name: str,
        transport: str,
        description: str = "",
        policy: str = "prompt",
    ) -> McpServerRecord:
        rec = McpServerRecord(
            user_id=user_id,
            name=name,
            kind="custom",
            transport=transport,
            status="connected",
            policy=policy,
            description=description,
            tools_json=[
                {"name": "custom.invoke", "read_only": False, "destructive": True, "open_world": True}
            ],
        )
        db.add(rec)
        await db.flush()
        return rec

    @staticmethod
    async def update_policy(
        db: AsyncSession, *, user_id: str, server_id: str, policy: str
    ) -> McpServerRecord:
        res = await db.execute(select(McpServerRecord).where(McpServerRecord.id == server_id))
        srv = res.scalar_one_or_none()
        if srv is None or srv.user_id != user_id:
            raise McpAccessDeniedError("MCP 连接不存在或无权访问")
        srv.policy = policy
        await db.flush()
        return srv

    @staticmethod
    async def revoke_server(db: AsyncSession, *, user_id: str, server_id: str) -> McpServerRecord:
        res = await db.execute(select(McpServerRecord).where(McpServerRecord.id == server_id))
        srv = res.scalar_one_or_none()
        if srv is None or srv.user_id != user_id:
            raise McpAccessDeniedError("MCP 连接不存在或无权访问")
        srv.status = "revoked"
        await db.flush()
        return srv

    @staticmethod
    async def assert_callable(db: AsyncSession, *, user_id: str, server_id: str) -> McpServerRecord:
        res = await db.execute(select(McpServerRecord).where(McpServerRecord.id == server_id))
        srv = res.scalar_one_or_none()
        if srv is None or srv.user_id != user_id:
            raise McpAccessDeniedError("MCP 连接不存在或无权访问")
        if srv.status != "connected":
            raise McpRevokedError(f"MCP 连接 '{srv.name}' 已撤销或停用，禁止后续调用")
        return srv
