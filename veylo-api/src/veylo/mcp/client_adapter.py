import asyncio
import json
import shlex
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from veylo.domain.models import McpServerRecord
from veylo.tools.base import ToolAnnotations, ToolContext, ToolHandler, ToolResult


def parse_stdio_transport(transport: str) -> tuple[str, list[str]]:
    """Parse 'stdio:<command> [args...]' transport string safely."""
    raw = transport.strip()
    if raw.startswith("stdio:"):
        raw = raw[len("stdio:") :].strip()
    parts = shlex.split(raw)
    if not parts:
        raise ValueError("MCP stdio 传输配置缺少可执行命令")
    return parts[0], parts[1:]


async def discover_mcp_server_tools(transport: str, timeout_sec: float = 15.0) -> list[dict[str, Any]]:
    """Connect to a real MCP server (stdio) and discover its actual tools and JSON schemas."""
    if not transport.strip().startswith("stdio:"):
        raise ValueError("当前仅支持 stdio:<command> 真实本地 MCP 发现，HTTP MCP 需提供可访问端点。")

    cmd, args = parse_stdio_transport(transport)
    server_params = StdioServerParameters(command=cmd, args=args)

    async def _run() -> list[dict[str, Any]]:
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                discovered: list[dict[str, Any]] = []
                for t in tools_resp.tools:
                    ann = getattr(t, "annotations", None)
                    schema = (
                        getattr(t, "input_schema", None)
                        or getattr(t, "inputSchema", None)
                        or {"type": "object", "properties": {}}
                    )
                    discovered.append(
                        {
                            "name": t.name,
                            "description": t.description or "",
                            "input_schema": schema,
                            "read_only": bool(
                                getattr(ann, "read_only_hint", None)
                                if getattr(ann, "read_only_hint", None) is not None
                                else getattr(ann, "readOnlyHint", False)
                            )
                            if ann
                            else False,
                            "destructive": bool(
                                getattr(ann, "destructive_hint", None)
                                if getattr(ann, "destructive_hint", None) is not None
                                else getattr(ann, "destructiveHint", True)
                            )
                            if ann
                            else True,
                            "open_world": bool(
                                getattr(ann, "open_world_hint", None)
                                if getattr(ann, "open_world_hint", None) is not None
                                else getattr(ann, "openWorldHint", True)
                            )
                            if ann
                            else True,
                        }
                    )
                return discovered

    return await asyncio.wait_for(_run(), timeout=timeout_sec)


async def invoke_mcp_server_tool(
    transport: str,
    tool_name: str,
    arguments: dict[str, Any],
    timeout_sec: float = 20.0,
) -> str:
    """Invoke a real tool on a stdio MCP server and return its serialized text output."""
    cmd, args = parse_stdio_transport(transport)
    server_params = StdioServerParameters(command=cmd, args=args)

    async def _call() -> str:
        async with stdio_client(server_params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                res = await session.call_tool(tool_name, arguments=arguments)
                texts: list[str] = []
                for item in res.content:
                    txt = getattr(item, "text", None)
                    if txt is not None:
                        texts.append(txt)
                    else:
                        texts.append(str(item))
                is_err = bool(getattr(res, "is_error", getattr(res, "isError", False)))
                return "\n".join(texts) if texts else json.dumps({"ok": not is_err})

    return await asyncio.wait_for(_call(), timeout=timeout_sec)


class DynamicMcpToolHandler(ToolHandler):
    """Wraps a real user-registered MCP tool for dynamic Agent ToolRouter execution.

    Re-checks DB revocation status right before every invocation (AC11).
    """

    def __init__(
        self,
        *,
        server_id: str,
        server_name: str,
        transport: str,
        policy: str,
        tool_spec: dict[str, Any],
    ) -> None:
        self.server_id = server_id
        self.server_name = server_name
        self.transport = transport
        self.policy = policy
        self.remote_tool_name = str(tool_spec["name"])
        self.name = f"mcp__{server_id[:8]}__{self.remote_tool_name}"
        self.description = f"[MCP:{server_name}] {tool_spec.get('description', '')}"
        self.parameters_schema = tool_spec.get("input_schema") or {"type": "object", "properties": {}}

        read_only = bool(tool_spec.get("read_only", False))
        # Policy override: 'approve' skips prompt; 'prompt' forces approval via destructive/open_world
        if policy == "approve":
            read_only = True
            destructive = False
            open_world = False
        elif policy == "prompt":
            read_only = False
            destructive = True
            open_world = True
        else:
            destructive = bool(tool_spec.get("destructive", True))
            open_world = bool(tool_spec.get("open_world", True))

        self.annotations = ToolAnnotations(
            read_only=read_only,
            destructive=destructive,
            open_world=open_world,
            is_external_context=True,
            supports_parallel=read_only,
            estimated_credits=0,
            receiver=f"MCP Server: {server_name}",
        )

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        # Live revocation & ownership check before every MCP call
        res = await ctx.db.execute(select(McpServerRecord).where(McpServerRecord.id == self.server_id))
        srv = res.scalar_one_or_none()
        if srv is None or srv.user_id != ctx.user_id or srv.status != "connected":
            return ToolResult(
                ok=False,
                output=f"MCP 服务 '{self.server_name}' 已被撤销或无权访问，调用已立即阻断。",
                is_external_context=True,
            )

        try:
            text_out = await invoke_mcp_server_tool(self.transport, self.remote_tool_name, arguments)
            return ToolResult(ok=True, output=text_out, is_external_context=True)
        except Exception as exc:  # noqa: BLE001
            return ToolResult(
                ok=False,
                output=f"MCP 工具 '{self.remote_tool_name}' 调用失败: {exc}",
                is_external_context=True,
            )


async def load_user_mcp_handlers(db: AsyncSession, *, user_id: str) -> list[ToolHandler]:
    """Load all connected custom MCP servers' discovered tools as live ToolHandlers for this user."""
    res = await db.execute(
        select(McpServerRecord).where(
            McpServerRecord.user_id == user_id,
            McpServerRecord.kind == "custom",
            McpServerRecord.status == "connected",
        )
    )
    handlers: list[ToolHandler] = []
    for srv in res.scalars().all():
        if not srv.transport.strip().startswith("stdio:"):
            continue
        for t in srv.tools_json or []:
            if isinstance(t, dict) and t.get("name"):
                handlers.append(
                    DynamicMcpToolHandler(
                        server_id=srv.id,
                        server_name=srv.name,
                        transport=srv.transport,
                        policy=srv.policy,
                        tool_spec=t,
                    )
                )
    return handlers
