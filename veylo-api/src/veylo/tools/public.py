"""Run-local outbound tools. Recheck policy and key inside the dispatch lock."""
import asyncio
from dataclasses import replace
from hashlib import sha256

import httpx

from veylo.domain.commerce import snapshot
from veylo.domain.metering import price, reserve, finish, prepare
from veylo.providers.llm import ModelUnavailableError
from veylo.tools.base import ToolHandler, ToolResult
from veylo.tools.builtin import RealImageGenerateTool, WebSearchTool


class MeteredTool(ToolHandler):
    def __init__(self, cfg, run, service, implementation, candidates, guard):
        self.guard = guard
        self.cfg, self.run, self.service = cfg, run, service
        self.implementation, self.candidates = implementation, candidates
        self.name = implementation.name
        self.description = implementation.description
        self.parameters_schema = implementation.parameters_schema
        self.cost = price(run.tariff, service, run.source)
        self.annotations = replace(implementation.annotations, estimated_credits=float(self.cost))

    async def execute(self, ctx, arguments):
        db, run = ctx.db, self.run
        current = await snapshot(db, self.cfg)
        price(current, self.service, run.source)
        identifier = "tool_" + sha256(f"{run.id}/{ctx.call_id}".encode()).hexdigest()
        usage = await reserve(db, run.user_id, run.id, self.service, run.source,
                              dict(maximum=str(self.cost), version=run.tariff["version"]),
                              current["max_parallel"], identifier=identifier)
        scoped = await prepare(db, self.cfg, run, usage, self.candidates, self.guard, service=self.service)
        try:
            async with asyncio.timeout(145):
                result = await self.implementation(scoped).execute(ctx, arguments)
        except (asyncio.TimeoutError, httpx.TransportError, asyncio.CancelledError) as exc:
            await finish(db, usage, unknown=True)
            await db.commit()
            if isinstance(exc, asyncio.CancelledError):
                raise
            return ToolResult(ok=False, output="结果未知，已暂停核对", data={"reconcile_required":True})
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code in (400, 401, 403, 404, 422, 429):
                result = ToolResult(ok=False, output="供应商拒绝请求，已释放预占")
            else:
                result = ToolResult(ok=False, output="网关结果未知，已暂停核对",
                                    data={"reconcile_required": True})
        except Exception:
            result = ToolResult(ok=False, output="工具执行失败，请检查服务配置")
        unknown = bool(result.data.get("reconcile_required"))
        await finish(db, usage, fixed=self.cost, release=not result.ok, unknown=unknown)
        await db.commit()
        return result


def outbound(cfg, run, guard):
    for name, tool, providers in (("search", WebSearchTool, ["bocha", "tavily"]),
                                   ("image", RealImageGenerateTool, ["openai", "apiyi"])):
        try:
            yield MeteredTool(cfg, run, name, tool, providers, guard)
        except ModelUnavailableError:
            continue
