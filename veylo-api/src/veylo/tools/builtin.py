import asyncio
import base64
import html
from io import BytesIO
import json
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
import httpx
from openpyxl import Workbook, load_workbook
from pptx import Presentation
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from veylo.core.config import Settings
from veylo.domain.media_validation import validate_image_bytes
from veylo.tools.base import ToolAnnotations, ToolContext, ToolHandler, ToolResult

_CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "C:/Windows/Fonts/msyh.ttc",
]

_REGISTERED_CJK_FONT: str | None = None


def _ensure_cjk_font() -> str:
    """Register a real Unicode CJK font for ReportLab; never downgrade Chinese to '?'."""
    global _REGISTERED_CJK_FONT
    if _REGISTERED_CJK_FONT is not None:
        return _REGISTERED_CJK_FONT

    for candidate in _CJK_FONT_CANDIDATES:
        p = Path(candidate)
        if not p.is_file():
            continue
        try:
            font_name = "VeyloCJK"
            if p.suffix.lower() == ".ttc":
                pdfmetrics.registerFont(TTFont(font_name, str(p), subfontIndex=0))
            else:
                pdfmetrics.registerFont(TTFont(font_name, str(p)))
            _REGISTERED_CJK_FONT = font_name
            return font_name
        except Exception:  # noqa: BLE001
            continue

    raise RuntimeError(
        "未在系统中找到可用的中文字体（支持 NotoSansCJK / WQY / DroidSansFallback），无法生成中文 PDF。"
    )


class SpreadsheetAnalyzeTool(ToolHandler):
    name = "spreadsheet_analyze"
    description = "解析用户资料空间中的 Excel (.xlsx) 工作簿，对指定数值列执行真实统计与分组汇总。"
    annotations = ToolAnnotations(
        read_only=True,
        destructive=False,
        open_world=False,
        is_external_context=False,
        supports_parallel=True,
        estimated_credits=0,
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "version_id": {"type": "string", "description": "用户已上传的 xlsx 资产版本 ID"},
            "sheet_name": {"type": "string", "description": "可选工作表名称，默认第一个工作表"},
            "group_by_column": {"type": "string", "description": "可选分组列名"},
            "value_column": {"type": "string", "description": "需要汇总统计的数值列名"},
        },
        "required": ["version_id"],
    }

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        version_id = str(arguments["version_id"])
        asset, _ver, raw = await ctx.asset_service.get_version_bytes(
            ctx.db, user_id=ctx.user_id, version_id=version_id
        )
        wb = load_workbook(BytesIO(raw), data_only=True)
        sheet_name = arguments.get("sheet_name") or wb.sheetnames[0]
        if sheet_name not in wb.sheetnames:
            return ToolResult(ok=False, output=f"工作表 '{sheet_name}' 不存在，可用工作表: {wb.sheetnames}")

        ws = wb[sheet_name]
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return ToolResult(ok=False, output="工作表为空")

        headers = [str(h).strip() if h is not None else f"col_{i}" for i, h in enumerate(rows[0])]
        data_rows = rows[1:]

        summary: dict[str, Any] = {
            "asset_name": asset.name,
            "sheet_name": sheet_name,
            "headers": headers,
            "row_count": len(data_rows),
        }

        value_col = arguments.get("value_column")
        group_col = arguments.get("group_by_column")
        if value_col and value_col in headers:
            v_idx = headers.index(value_col)
            nums: list[float] = []
            groups: dict[str, float] = {}
            g_idx = headers.index(group_col) if (group_col and group_col in headers) else None

            for r in data_rows:
                val = r[v_idx] if v_idx < len(r) else None
                if isinstance(val, (int, float)):
                    fval = float(val)
                    nums.append(fval)
                    if g_idx is not None:
                        g_key = str(r[g_idx] if g_idx < len(r) else "未分组")
                        groups[g_key] = round(groups.get(g_key, 0.0) + fval, 4)

            summary["value_column"] = value_col
            summary["sum"] = round(sum(nums), 4)
            summary["avg"] = round(sum(nums) / len(nums), 4) if nums else 0.0
            summary["min"] = min(nums) if nums else None
            summary["max"] = max(nums) if nums else None
            if groups:
                summary["grouped_sum"] = groups

        return ToolResult(
            ok=True,
            output=json.dumps(summary, ensure_ascii=False),
            data=summary,
        )


class MathComputeTool(ToolHandler):
    """Safe, deterministic arithmetic & expression evaluator for office/automation calculations."""

    name = "math_compute"
    description = "安全计算精确算术表达式（加减乘除、幂运算、汇总），用于需要零误差数值核验的场景。"
    annotations = ToolAnnotations(
        read_only=True,
        destructive=False,
        open_world=False,
        is_external_context=False,
        supports_parallel=True,
        estimated_credits=0,
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "expression": {"type": "string", "description": "纯算术表达式，例如 '241 + 135' 或 '(1420 + 1080) / 2'"},
        },
        "required": ["expression"],
    }

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        import ast
        import operator

        expr = str(arguments["expression"]).strip()
        ops = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.Pow: operator.pow,
            ast.USub: operator.neg,
            ast.UAdd: operator.pos,
        }

        def _eval(node: ast.AST) -> float:
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.BinOp) and type(node.op) in ops:
                return ops[type(node.op)](_eval(node.left), _eval(node.right))
            if isinstance(node, ast.UnaryOp) and type(node.op) in ops:
                return ops[type(node.op)](_eval(node.operand))
            raise ValueError("仅支持基础数字与四则算术表达式")

        try:
            tree = ast.parse(expr, mode="eval")
            val = _eval(tree.body)
            clean_val = int(val) if val.is_integer() else round(val, 6)
            return ToolResult(
                ok=True,
                output=json.dumps({"expression": expr, "result": clean_val}, ensure_ascii=False),
                data={"expression": expr, "result": clean_val},
            )
        except Exception as exc:  # noqa: BLE001
            return ToolResult(ok=False, output=f"算术表达式无效: {exc}")


class ChartGenerateTool(ToolHandler):
    name = "chart_generate"
    description = "根据真实数值序列生成高清 SVG 柱状图并保存至用户资料空间。"
    annotations = ToolAnnotations(
        read_only=False,
        destructive=False,
        open_world=False,
        supports_parallel=False,
        estimated_credits=0,
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "labels": {"type": "array", "items": {"type": "string"}},
            "values": {"type": "array", "items": {"type": "number"}},
        },
        "required": ["title", "labels", "values"],
    }

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        title = str(arguments["title"])
        labels = [str(x) for x in arguments["labels"]]
        values = [float(x) for x in arguments["values"]]
        if not labels or len(labels) != len(values):
            return ToolResult(ok=False, output="labels 与 values 数量必须非空且一致")

        max_val = max(values) if max(values) > 0 else 1.0
        width = max(420, 90 * len(labels) + 80)
        height = 260
        bars = []
        safe_title = html.escape(title, quote=True)
        for idx, (lbl, val) in enumerate(zip(labels, values)):
            bar_h = int((val / max_val) * 140)
            x = 50 + idx * 84
            y = 195 - bar_h
            safe_lbl = html.escape(lbl, quote=True)
            bars.append(
                f'<rect x="{x}" y="{y}" width="46" height="{bar_h}" rx="5" fill="#2563EB" />'
                f'<text x="{x + 23}" y="{y - 6}" text-anchor="middle" font-size="11" fill="#141413">{val:g}</text>'
                f'<text x="{x + 23}" y="216" text-anchor="middle" font-size="11" fill="#5C5B57">{safe_lbl}</text>'
            )

        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="#FAF9F7" />'
            f'<text x="24" y="30" font-size="14" font-weight="600" fill="#141413">{safe_title}</text>'
            f'<line x1="24" y1="195" x2="{width - 24}" y2="195" stroke="#D1CEC7" stroke-width="1" />'
            + "".join(bars)
            + "</svg>"
        )

        asset, ver = await ctx.asset_service.create_asset(
            ctx.db,
            user_id=ctx.user_id,
            name=f"{title}.svg",
            kind="image",
            mime_type="image/svg+xml",
            data=svg.encode("utf-8"),
            source="tool:chart_generate",
            summary=f"基于 {len(labels)} 组真实指标生成的 SVG 图表",
        )
        return ToolResult(
            ok=True,
            output=json.dumps({"asset_id": asset.id, "version_id": ver.id, "name": asset.name}, ensure_ascii=False),
            data={"asset_id": asset.id, "version_id": ver.id},
            created_asset_version_id=ver.id,
        )


class DocumentGenerateTool(ToolHandler):
    name = "document_generate"
    description = "生成真实可打开的 Word (.docx)、Excel (.xlsx)、PPT (.pptx) 或支持完整中文混排与分页的 PDF (.pdf) 文档并归档至资料空间。"
    annotations = ToolAnnotations(
        read_only=False,
        destructive=False,
        open_world=False,
        supports_parallel=False,
        estimated_credits=0,
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "format": {"type": "string", "enum": ["docx", "xlsx", "pptx", "pdf"]},
            "title": {"type": "string"},
            "sections": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "heading": {"type": "string"},
                        "body": {"type": "string"},
                        "table": {
                            "type": "array",
                            "items": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "required": ["heading", "body"],
                },
            },
        },
        "required": ["format", "title", "sections"],
    }

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        fmt = str(arguments["format"]).lower()
        title = str(arguments["title"])
        sections = arguments.get("sections") or []
        buf = BytesIO()

        if fmt == "docx":
            doc = DocxDocument()
            doc.add_heading(title, level=1)
            for sec in sections:
                doc.add_heading(str(sec.get("heading", "")), level=2)
                doc.add_paragraph(str(sec.get("body", "")))
            doc.save(buf)
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            kind = "document"
        elif fmt == "pptx":
            prs = Presentation()
            title_slide = prs.slides.add_slide(prs.slide_layouts[0])
            title_slide.shapes.title.text = title
            for sec in sections:
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                slide.shapes.title.text = str(sec.get("heading", ""))
                slide.placeholders[1].text = str(sec.get("body", ""))
            prs.save(buf)
            mime = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
            kind = "presentation"
        elif fmt == "xlsx":
            wb = Workbook()
            ws = wb.active
            assert ws is not None
            ws.title = "Summary"
            ws.append(["章节", "内容"])
            for sec in sections:
                ws.append([str(sec.get("heading", "")), str(sec.get("body", ""))])
            wb.save(buf)
            mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            kind = "spreadsheet"
        elif fmt == "pdf":
            font_name = _ensure_cjk_font()
            doc = SimpleDocTemplate(
                buf,
                pagesize=A4,
                leftMargin=48,
                rightMargin=48,
                topMargin=52,
                bottomMargin=52,
                title=title,
            )
            base_styles = getSampleStyleSheet()
            title_style = ParagraphStyle(
                "VeyloTitle",
                parent=base_styles["Title"],
                fontName=font_name,
                fontSize=18,
                leading=24,
                spaceAfter=14,
                wordWrap="CJK",
            )
            heading_style = ParagraphStyle(
                "VeyloHeading",
                parent=base_styles["Heading2"],
                fontName=font_name,
                fontSize=13,
                leading=19,
                spaceBefore=10,
                spaceAfter=6,
                wordWrap="CJK",
            )
            body_style = ParagraphStyle(
                "VeyloBody",
                parent=base_styles["Normal"],
                fontName=font_name,
                fontSize=10.5,
                leading=17,
                spaceAfter=8,
                wordWrap="CJK",
            )

            story: list[Any] = [Paragraph(html.escape(title), title_style), Spacer(1, 6)]
            for sec in sections:
                heading = str(sec.get("heading", "")).strip()
                body = str(sec.get("body", "")).strip()
                if heading:
                    story.append(Paragraph(html.escape(heading), heading_style))
                if body:
                    for para in body.split("\n"):
                        if para.strip():
                            story.append(Paragraph(html.escape(para.strip()), body_style))
                tbl_data = sec.get("table")
                if isinstance(tbl_data, list) and tbl_data:
                    formatted_rows = [
                        [Paragraph(html.escape(str(cell)), body_style) for cell in row]
                        for row in tbl_data
                    ]
                    table = Table(formatted_rows, hAlign="LEFT")
                    table.setStyle(
                        TableStyle(
                            [
                                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F1EC")),
                                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1CEC7")),
                                ("FONTNAME", (0, 0), (-1, -1), font_name),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("TOPPADDING", (0, 0), (-1, -1), 5),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                            ]
                        )
                    )
                    story.append(Spacer(1, 4))
                    story.append(table)
                    story.append(Spacer(1, 8))

            doc.build(story)
            mime = "application/pdf"
            kind = "pdf"
        else:
            return ToolResult(ok=False, output=f"不支持的文档格式: {fmt}")

        raw_bytes = buf.getvalue()
        asset, ver = await ctx.asset_service.create_asset(
            ctx.db,
            user_id=ctx.user_id,
            name=f"{title}.{fmt}",
            kind=kind,
            mime_type=mime,
            data=raw_bytes,
            source="tool:document_generate",
            summary=f"真实生成的 {fmt.upper()} 文档（{len(raw_bytes)} bytes）",
        )
        return ToolResult(
            ok=True,
            output=json.dumps(
                {
                    "asset_id": asset.id,
                    "version_id": ver.id,
                    "name": asset.name,
                    "size_bytes": len(raw_bytes),
                },
                ensure_ascii=False,
            ),
            data={"asset_id": asset.id, "version_id": ver.id, "size_bytes": len(raw_bytes)},
            created_asset_version_id=ver.id,
        )


class WebSearchTool(ToolHandler):
    name = "web_search"
    description = "联网检索实时外部信息（返回带来源 URL 的摘要，自动触发外部上下文污染防护）。"
    annotations = ToolAnnotations(
        read_only=True,
        destructive=False,
        open_world=True,
        is_external_context=True,
        supports_parallel=True,
        estimated_credits=0,
        receiver="Configured Web Search Provider",
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "query": {"type": "string", "description": "搜索关键词"},
            "count": {"type": "integer", "default": 5},
        },
        "required": ["query"],
    }

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        query = str(arguments["query"])
        count = min(10, max(1, int(arguments.get("count", 5))))
        provider = self.settings.search_provider.lower()

        if provider == "bocha" and self.settings.bocha_api_key:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.bochaai.com/v1/web-search",
                    headers={"Authorization": f"Bearer {self.settings.bocha_api_key}"},
                    json={"query": query, "count": count, "summary": True},
                )
                resp.raise_for_status()
                payload = resp.json()
                items = payload.get("data", {}).get("webPages", {}).get("value", [])
                results = [
                    {"title": it.get("name"), "url": it.get("url"), "snippet": it.get("snippet")}
                    for it in items[:count]
                ]
                return ToolResult(
                    ok=True,
                    output=json.dumps({"provider": "bocha", "results": results}, ensure_ascii=False),
                    data={"results": results},
                    is_external_context=True,
                )

        if provider == "tavily" and self.settings.tavily_api_key:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(
                    "https://api.tavily.com/search",
                    json={"api_key": self.settings.tavily_api_key, "query": query, "max_results": count},
                )
                resp.raise_for_status()
                payload = resp.json()
                results = [
                    {"title": it.get("title"), "url": it.get("url"), "snippet": it.get("content")}
                    for it in payload.get("results", [])[:count]
                ]
                return ToolResult(
                    ok=True,
                    output=json.dumps({"provider": "tavily", "results": results}, ensure_ascii=False),
                    data={"results": results},
                    is_external_context=True,
                )

        return ToolResult(
            ok=False,
            output="联网搜索未配置（请在 veylo-api/.env 中配置 VEYLO_SEARCH_PROVIDER=bocha|tavily 及对应 API Key）。",
            is_external_context=True,
        )


class RealImageGenerateTool(ToolHandler):
    """Real image generation via OpenAI / APIYi Images API.

    - Never returns placeholder success or deducts credits without archiving a real image asset.
    - When unconfigured, returns ok=False so held credits are released immediately.
    """

    name = "image_generate"
    description = "调用已配置的真实图像生成模型（OpenAI / APIYi）生成图片并归档至资料空间。"
    annotations = ToolAnnotations(
        read_only=False,
        destructive=False,
        open_world=True,
        is_external_context=False,
        supports_parallel=False,
        estimated_credits=20,
        receiver="Configured Image Provider (/v1/images/generations)",
    )
    parameters_schema = {
        "type": "object",
        "properties": {
            "prompt": {"type": "string", "description": "图像描述提示词"},
            "size": {"type": "string", "default": "1024x1024"},
            "title": {"type": "string", "default": "generated_image"},
        },
        "required": ["prompt"],
    }

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def execute(self, ctx: ToolContext, arguments: dict[str, Any]) -> ToolResult:
        prompt = str(arguments["prompt"]).strip()
        size = str(arguments.get("size", "1024x1024"))
        title = str(arguments.get("title", "veylo_image")).strip() or "veylo_image"

        api_key = self.settings.openai_api_key or self.settings.apiyi_api_key
        base_url = (
            self.settings.openai_base_url
            if self.settings.openai_api_key
            else self.settings.apiyi_base_url
        ).rstrip("/")
        model = "gpt-image-1" if self.settings.openai_api_key else "gpt-image-2-all"

        if not api_key:
            return ToolResult(
                ok=False,
                output="图像生成供应商未配置（请在 veylo-api/.env 配置 OPENAI_API_KEY 或 APIYI_API_KEY）。未扣除积分。",
            )

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    f"{base_url}/images/generations",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": model, "prompt": prompt, "size": size},
                )
                resp.raise_for_status()
                body = resp.json()
                data_list = body.get("data") or []
                if not data_list:
                    return ToolResult(ok=False, output="图像生成上游返回空结果，已释放积分预占。")

                first = data_list[0]
                img_bytes: bytes | None = None
                if first.get("b64_json"):
                    img_bytes = base64.b64decode(first["b64_json"])
                elif first.get("url") and not self.settings.commercial:
                    dl = await client.get(first["url"])
                    dl.raise_for_status()
                    img_bytes = dl.content

                if not img_bytes:
                    return ToolResult(ok=False, output="未能下载有效图像文件，已释放积分预占。")

                try:
                    mime_type, ext = await asyncio.wait_for(
                        asyncio.to_thread(validate_image_bytes, img_bytes),
                        timeout=10.0,
                    )
                except (ValueError, asyncio.TimeoutError) as exc:
                    return ToolResult(
                        ok=False,
                        output=f"上游返回内容未通过真实图像解码校验（{exc}），未归档且已释放积分预占。",
                    )
        except httpx.TransportError:
            return ToolResult(
                ok=False,
                output="图像生成上游请求超时，结果未知（pending_reconcile），请勿盲目重发，已暂停核对。",
                data={"reconcile_required": True},
            )
        except Exception as exc:  # noqa: BLE001
            if self.settings.commercial and isinstance(exc, httpx.HTTPStatusError):
                raise
            if self.settings.commercial:
                return ToolResult(ok=False, output="图像生成请求失败，已释放积分预占。")
            return ToolResult(ok=False, output=f"图像生成调用失败: {exc}，已释放积分预占。")

        asset, ver = await ctx.asset_service.create_asset(
            ctx.db,
            user_id=ctx.user_id,
            name=f"{title}.{ext}",
            kind="image",
            mime_type=mime_type,
            data=img_bytes,
            source=f"tool:image_generate:{model}",
            summary=prompt[:240],
        )
        return ToolResult(
            ok=True,
            output=json.dumps(
                {
                    "asset_id": asset.id,
                    "version_id": ver.id,
                    "name": asset.name,
                    "size_bytes": len(img_bytes),
                },
                ensure_ascii=False,
            ),
            data={"asset_id": asset.id, "version_id": ver.id},
            created_asset_version_id=ver.id,
        )
