# Veylo

**中文** | [English](README.en.md)

Veylo 把问答、资料分析和图片视频创作放在一个工作区。你可以从一张表、一份文件或一句话开始，把结果保存在资料空间，再选用同一个版本继续创作。

项目正在开发中。新版入口位于 `veylo-web/` 和 `veylo-api/`。原 UIGPT 的数据、部署文件和历史文档单独保留。

## 界面预览

以下截图来自本地浏览器。接口使用模拟数据，分镜为操作示例，仅展示界面和交互。

![从主对话开始](docs/veylo-preview/workspace-chat.png)

[图片画布](docs/veylo-preview/workspace-image.png) · [视频分镜编辑](docs/veylo-preview/workspace-video.png) · [手机对话](docs/veylo-preview/workspace-sm-chat.png) · [手机分镜编辑](docs/veylo-preview/workspace-sm-video.png)

## 能做什么

| 工作区 | 使用方式 | 条件与边界 |
| --- | --- | --- |
| 主对话 | 上传资料、连续追问、确认外发、停止任务或继续待审批任务 | 需配置兼容模型。撤销外发授权只影响之后的请求，已发送的数据无法收回。 |
| 研究与文件 | 联网检索、汇总表格、生成图表、导出 Office 文档或 PDF | 搜索需要配置博查或 Tavily 服务。中文 PDF 需要受支持的中文字体。 |
| 图片 | 选取参考图，通过对话发起生图，把选中的版本用于视频 | 生图需要可用的图片服务。Sculta 目前使用建模脚本，照片自动转三维尚未接入。 |
| 视频 | 选择素材、编排分镜并合成导出 | 本地合成使用 HyperFrames 或 FFmpeg。文生视频和单镜重新生成尚待接入上游。 |
| 资料与工具 | 管理文件和版本，连接 MCP 工具并管理授权 | 默认使用本地存储。远程 MCP 连接仍需单独验证。 |
| 自动化 | 按计划时区运行指令，把报告保存到资料空间 | 调度依赖 API 进程在线，生产环境故障恢复和分布式调度待验证。 |

## 系统架构

```mermaid
flowchart TB
    Web["veylo-web (React 19 + TS + Vite 6 + Tailwind v4)"] -->|REST + SSE after_seq| Api["veylo-api (FastAPI + Python 3.12+)"]
    Api --> Loop["Agent Loop (Turn / Steer / Compaction / Approval Gate)"]
    Loop --> GW["多模型统一网关 (OpenAI GPT / DashScope / APIYi)"]
    Loop --> Router["Tool Router + Async RWLock 并发调度"]
    Router --> Builtin["真实工具: Excel复算 / SVG图表 / DOCX·PPTX·PDF / 联网搜索"]
    Router --> Studio["Studio & MCP: 无限画布 / 视频状态机 / Sculta 3D / HyperFrames / 第三方 MCP"]
    Api --> DB[("SQLite / PostgreSQL")]
    Api --> Storage[("本地文件存储")]
```

---

## Agent Loop 工作机制（参考 OpenAI Codex）

`veylo-api/src/veylo/agent/loop.py` 与 `veylo-api/src/veylo/tools/base.py` 参考公开的 [openai/codex](https://github.com/openai/codex)（固定提交 `58c431d`）核心控制流设计：

1. 用户可以在执行期间补充要求。主循环在模型调用之间读取新指令。
2. 工具路由协调读写。同一数据库会话内依次执行工具调用。
3. 涉及私有附件或高成本工具时，任务可暂停等待审批。撤销授权后，后续请求会限制使用该会话的私有上下文。
4. 工具执行前预占积分。媒体验证通过后才能结算，校验失败则释放预占。若上游超时且结果未知，仍需核对。
5. 工具返回外部内容时标记当前任务，供记忆提取时排除。

---

## 快速开始与开发指南

### 环境与平台实测矩阵

| 平台 / 环境 | 当前状态 | 实测版本 / 说明 |
| --- | --- | --- |
| **Linux (x86_64)** | 已有本地测试记录，当前界面待验收 | Python `3.14.4`、Node.js `v22.23.1`、npm `11.18.0`、FFmpeg `8.0.1` |
| **macOS** | 未在本轮实测 | 理论兼容 Python 3.12+ / Node 22+ |
| **Windows** | 未在本轮实测 | 建议使用 WSL2 运行 |
| **Docker** | 未在本轮实测 | 新版 Veylo 容器编排将在上线前统一补齐并实测 |

请准备 Python 3.12+、Node.js 22 和独立本地数据库。视频校验使用 FFmpeg 与 FFprobe。工作台集成使用 Sculta 和 HyperFrames。部分集成测试会调用本地工具并可能下载软件包，执行前请确认运行环境。

### 1. 启动 Veylo 后端 (`veylo-api`)

```bash
cd veylo-api
test -e .env || cp .env.example .env
# 按需在 .env 中填入 OPENAI_API_KEY（切勿提交到 Git）
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

# 运行全量自动化回归测试（使用完全隔离临时库，不触碰真实数据库）
.venv/bin/pytest -v

# 启动本地开发服务（默认端口 8090）
.venv/bin/uvicorn veylo.api.app:app --reload --port 8090
```

### 2. 启动 Veylo 前端 (`veylo-web`)

```bash
cd veylo-web
npm install
npm run typecheck
npm run test
npm run dev
```

浏览器访问 `http://localhost:5175`。

---

## 目录结构

```text
.
├── veylo-web/        # [新版] Veylo React + TypeScript + Vite 前端
├── veylo-api/        # [新版] Veylo Python FastAPI 后端与 Codex 风格 Agent 引擎
├── docs/veylo-preview/ # 工作区预览及早期原型截图
├── backend/          # [只读归档] 原 UIGPT Java 后端（切换审批前保留）
├── frontend/         # [只读归档] 原 UIGPT Vue 前端（切换审批前保留）
└── docs/             # 历史 UIGPT 文档与建表参考
```

---

## 部署与验证

请使用独立空库。应用启动会建表并处理运行中任务。已启用的计划可能调用外部模型并消耗积分。禁止将测试指向真实数据库。多进程恢复尚未验证，当前按单个 API 工作进程使用。旧版 Compose 文件适用于 UIGPT。

## 路线图

- 联调图片、视频生成服务和原型图转三维流程。
- 在切换部署前验证分布式处理、存储和故障恢复。

## 参与贡献

请说明用户操作、补充回归用例并列出实际运行的检查。不要提交密钥、私有文档或生成媒体。
