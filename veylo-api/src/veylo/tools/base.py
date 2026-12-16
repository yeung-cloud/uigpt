from abc import ABC, abstractmethod
import asyncio
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from veylo.domain.assets import AssetService

ToolExposure = Literal["direct", "deferred", "hidden"]
ApprovalMode = Literal["auto", "prompt", "writes", "approve"]


@dataclass(frozen=True)
class ToolAnnotations:
    """Mirrors Codex MCP/Tool annotations for fail-closed approval and concurrency control."""

    read_only: bool = True
    destructive: bool = False
    open_world: bool = False
    is_external_context: bool = False
    supports_parallel: bool = True
    estimated_credits: int = 0
    receiver: str = "Veylo Local Runtime"


@dataclass
class ToolContext:
    db: AsyncSession
    asset_service: AssetService
    user_id: str
    run_id: str
    call_id: str
    cancel_event: asyncio.Event


@dataclass
class ToolResult:
    ok: bool
    output: str
    data: dict[str, Any] = field(default_factory=dict)
    created_asset_version_id: str | None = None
    is_external_context: bool = False


class ToolHandler(ABC):
    name: str
    description: str
    parameters_schema: dict[str, Any]
    annotations: ToolAnnotations = ToolAnnotations()
    exposure: ToolExposure = "direct"

    def to_openai_schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters_schema,
            },
        }

    @abstractmethod
    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        """Execute real tool logic and return structured result."""


def requires_tool_approval(
    annotations: ToolAnnotations,
    approval_mode: ApprovalMode = "auto",
    high_cost_threshold: int = 20,
) -> bool:
    """Codex fail-closed approval logic combined with Veylo Decision 1 (tiered approval)."""
    if approval_mode == "approve":
        return False
    if approval_mode == "prompt":
        return True
    if approval_mode == "writes":
        return not annotations.read_only

    # Auto mode (Decision 1):
    # - High-cost media/external calls always require approval
    if annotations.estimated_credits >= high_cost_threshold:
        return True
    # - Read-only tools run automatically
    if annotations.read_only:
        return False
    # - Fail-closed for destructive or open-world writes
    return annotations.destructive or annotations.open_world


class AsyncRWLock:
    """Async reader-writer lock mirroring Codex core/src/tools/parallel.rs."""

    def __init__(self) -> None:
        self._cond = asyncio.Condition()
        self._readers = 0
        self._writer = False

    @asynccontextmanager
    async def read_lock(self):
        async with self._cond:
            while self._writer:
                await self._cond.wait()
            self._readers += 1
        try:
            yield
        finally:
            async with self._cond:
                self._readers -= 1
                if self._readers == 0:
                    self._cond.notify_all()

    @asynccontextmanager
    async def write_lock(self):
        async with self._cond:
            while self._writer or self._readers > 0:
                await self._cond.wait()
            self._writer = True
        try:
            yield
        finally:
            async with self._cond:
                self._writer = False
                self._cond.notify_all()


class ToolRouter:
    """Tool registry + exposure filter + RWLock parallel/exclusive execution dispatcher."""

    def __init__(self) -> None:
        self._handlers: dict[str, ToolHandler] = {}
        self._rwlock = AsyncRWLock()

    def register(self, handler: ToolHandler) -> None:
        self._handlers[handler.name] = handler

    def get(self, name: str) -> ToolHandler | None:
        return self._handlers.get(name)

    def visible_openai_tools(self) -> list[dict[str, Any]]:
        return [
            h.to_openai_schema()
            for h in self._handlers.values()
            if h.exposure == "direct"
        ]

    async def dispatch_one(
        self,
        handler: ToolHandler,
        ctx: ToolContext,
        arguments: dict[str, Any],
        *,
        before_execute: Callable[[], Awaitable[bool]] | None = None,
    ) -> ToolResult:
        if ctx.cancel_event.is_set():
            return ToolResult(ok=False, output="任务已取消，未启动该工具调用。")

        lock_cm = (
            self._rwlock.read_lock()
            if handler.annotations.supports_parallel
            else self._rwlock.write_lock()
        )
        async with lock_cm:
            # Re-check cancellation after acquiring slot (mirrors Codex parallel.rs L365)
            if ctx.cancel_event.is_set():
                return ToolResult(ok=False, output="等待执行槽位期间任务已取消。")
            if before_execute is not None and not await before_execute():
                return ToolResult(
                    ok=False,
                    output="会话私有资料外发授权已撤销或失效，已阻止外部工具调用。",
                    data={"outbound_revoked": True},
                )
            result = await handler.execute(ctx, arguments)
            if handler.annotations.is_external_context:
                result.is_external_context = True
            return result
