<div align="center">

# Veylo

**面向日常办公与内容创作的 AI 智能体工作台**

从一份表格到一份报告，从一张图片到一段视频。在同一个工作区里查资料、处理文件、制作内容，随时回到选定的素材版本继续工作。

**简体中文** · [English](README.en.md)

![Status](https://img.shields.io/badge/status-in_development-5865F2)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-20232A?logo=react)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)

[界面预览](#界面预览) · [功能](#功能) · [快速开始](#快速开始) · [接入服务](#接入服务) · [常见问题](#常见问题) · [参与贡献](#参与贡献)

</div>

## 界面预览

![Veylo 主对话工作区](docs/veylo-preview/workspace-chat.png)

| 图片工作台 | 视频工作台 |
| :---: | :---: |
| [![图片画布和素材](docs/veylo-preview/workspace-image.png)](docs/veylo-preview/workspace-image.png) | [![视频项目与分镜编辑器](docs/veylo-preview/workspace-video.png)](docs/veylo-preview/workspace-video.png) |

<details>
<summary>查看手机端的对话和分镜编辑器</summary>

<p align="center">
  <img src="docs/veylo-preview/workspace-sm-chat.png" width="36%" alt="手机端对话">
  <img src="docs/veylo-preview/workspace-sm-video.png" width="36%" alt="手机端分镜编辑">
</p>

</details>

截图来自使用模拟接口的本地浏览器，展示的是示例任务和素材。

## 功能

| 入口 | 可以做什么 | 使用条件 |
| --- | --- | --- |
| 对话 | 联网研究、分析 Excel、生成 SVG 图表，导出 Word、Excel、PowerPoint 或 PDF。执行中可补充要求、审批或停止任务。 | 对话需接入模型，联网检索另需搜索服务。 |
| 图片 | 上传参考图、整理画布、按描述生图，把选定版本送入已有的视频分镜。 | 生图需图片服务。Sculta 可以用参数化脚本生成 GLB 模型。 |
| 视频 | 编写脚本，上传或选择素材，编排镜头顺序和时长，另存新版本，合成 MP4。 | 本地合成使用 FFmpeg，纯图片分镜也可用 HyperFrames。 |
| 资料 | 集中保存上传文件、生成结果和报告，按版本取用素材。 | 默认保存到 API 所在机器的本地目录。 |
| 定时 | 按时区和计划执行指令，将报告存入资料空间。 | API 进程需保持运行，涉及模型的任务可能产生费用。 |
| 扩展 | 连接 MCP 工具，查看可用能力，管理授权。 | 当前使用本地 stdio 进程，只接入可信命令。 |

### 试试这两个工作流

**从销售明细到周报** · 接入模型后，上传一份首行含「区域」「销售额」的 `.xlsx` 文件，在对话中输入以下要求。

> 按区域汇总销售额，在对话里按总额降序列出结果，单独生成一张 SVG 柱状图。把前三名、各自的销售额和统计口径写进一份简短的 Word 周报。

默认读取第一个工作表，也可以指定表名。销售额列应为数值。公式单元格读取文件内已保存的结果，上传前请先重算并保存。

**从三张图片到产品短片** · 在「视频」中新建分镜项目，为开场、细节和收尾各加一个镜头，分别设为 2、4、2 秒。上传三张图片或从资料中选取，保存项目后点「合成导出视频」。要替换封面，可在「图片」里选中另一个版本送入该项目。使用已有素材即可走完这条流程。

## 快速开始

准备 Git、Python **3.12+**（含 `venv`）、Node.js **22** 和 npm。Linux 有本地运行记录，macOS 和 Windows 命令供参考，尚未在这两个平台实测。

```bash
git clone https://github.com/yeung-cloud/veylo.git
cd veylo
```

> [!IMPORTANT]
> 第一次体验请使用全新目录和独立空库。确认当前终端没有继承其他项目的 `VEYLO_DATABASE_URL` 或服务密钥。**无需复制 `.env.example`**，该示例指向 PostgreSQL。默认配置会在 `veylo-api/` 创建 SQLite 文件 `veylo_dev.db`，素材放在 `local_storage/`。启动时会建表、把遗留的运行中任务标为失败，并启动调度器。

### 1. 启动 API

在仓库根目录打开第一个终端。Linux 和 macOS 请先确认 `python3` 版本符合要求。

```bash
cd veylo-api
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m uvicorn veylo.api.app:app --host 127.0.0.1 --port 8090
```

<details>
<summary>Windows PowerShell 命令</summary>

```powershell
cd veylo-api
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" tzdata
.\.venv\Scripts\python.exe -m uvicorn veylo.api.app:app --host 127.0.0.1 --port 8090
```

</details>

打开 [健康检查](http://127.0.0.1:8090/api/v1/health)，确认 `status` 为 `ok`。接口参数和响应示例见 [API 文档](http://127.0.0.1:8090/docs)。

### 2. 启动网页

保持 API 运行，在仓库根目录打开第二个终端。

```bash
cd veylo-web
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

### 3. 创建第一个账号

访问 **[http://127.0.0.1:5175](http://127.0.0.1:5175)**，点击「创建新账号」，输入用户名、邮箱和密码。没有预设账号或初始密码。用户名至少 2 个字符，密码至少 6 个字符且 UTF-8 编码不超过 72 字节。之后使用用户名和密码登录。

未配置模型时，可以上传文件、整理图片画布和编辑分镜。要使用 AI 对话、联网研究或生成图片，请按下节配置服务。

## 接入服务

在 `veylo-api/.env` 中只填写需要的配置，保存后重启 API。完整变量名见 [环境变量示例](veylo-api/.env.example)，默认值见 [配置源码](veylo-api/src/veylo/core/config.py)。

例如，使用阿里云百炼（DashScope）对话、博查搜索时，填入自己的密钥。只需对话可省略后两行。

```dotenv
DASHSCOPE_API_KEY=
VEYLO_SEARCH_PROVIDER=bocha
BOCHA_API_KEY=
```

| 能力 | 配置 | 说明 |
| --- | --- | --- |
| 对话 | `DASHSCOPE_API_KEY`、`OPENAI_API_KEY` 或 `APIYI_API_KEY` | Auto 按 OpenAI → DashScope → APIYi 的顺序选择首个已配置服务。DashScope 默认使用 `qwen-max`，其余使用 `VEYLO_DEFAULT_MODEL`。请求失败时不会自动切换服务。 |
| 联网研究 | `VEYLO_SEARCH_PROVIDER` | 默认 `none`。选 `bocha` 时填写 `BOCHA_API_KEY`，选 `tavily` 时填写 `TAVILY_API_KEY`。 |
| 图片生成 | `OPENAI_API_KEY` 或 `APIYI_API_KEY` | 优先使用 OpenAI，需有对应图片模型的调用权限。仅配置 DashScope 可用于对话。 |
| 本地媒体 | `ffmpeg`，可选 `ffprobe`、`hyperframes`、`sculta` | 确保 API 进程可找到这些命令。缺少 Sculta 时可能通过 `npx` 下载并执行 `sculta-3d`。 |
| 数据与文件 | `VEYLO_DATABASE_URL`、`VEYLO_STORAGE_LOCAL_DIR` | 默认 SQLite 和本地目录。使用 PostgreSQL 时另备空库，连接前缀为 `postgresql+asyncpg://`。 |
| 前端地址 | `VITE_VEYLO_API_BASE` | 在 `veylo-web/.env.local` 设置，默认 `http://127.0.0.1:8090`。修改后重启网页开发服务。 |

通过 [模型列表](http://127.0.0.1:8090/api/v1/models) 的 `available` 和健康检查的 `search_provider` 查看配置是否被读取。密钥有效性、网络连通性和模型权限需要通过实际请求验证。

### 定时任务和 MCP 扩展

- **每周简报**　接入模型和搜索后，在「定时」中选择「每周一上午 9:00」，填写「检索过去七天的行业新闻，按主题列出三条变化，每条附来源链接」，将“行业”换成具体领域。网页创建的计划使用上海时区，报告保存在「资料」中。
- **连接本地工具**　在「扩展」中点击「添加扩展工具」，填写名称和启动命令，格式为 `stdio:<可执行文件> [参数]`。路径以 API 所在机器为准。添加时就会启动进程来发现工具，请先核实程序来源，避免在参数中写入密钥。

### 数据与费用

- 密钥只放在服务端，切勿提交 `.env`。附件和检索内容可能发送给所选服务。审批前先检查发送范围，撤销授权只影响后续请求。
- 新账号默认获得 1,000 点应用内积分。模型、图片和搜索服务由供应商单独计费。若任务超时且扣费状态待核对，请先确认上游结果再重试。
- 本地体验使用一个 API 工作进程。共享部署前应替换开发用 `VEYLO_JWT_SECRET`，检查访问来源、数据备份、进程隔离和任务恢复。当前没有经过验证的生产部署方案。

## 项目结构

```mermaid
flowchart LR
    UI["React 工作台"] -->|REST / SSE| API["FastAPI"]
    API --> Agent["智能体循环"]
    API --> Jobs["定时任务"]
    Jobs --> Agent
    Agent --> Model["模型服务"]
    Agent --> Tools["工具路由"]
    Tools --> Files["搜索与文件处理"]
    Tools --> MCP["MCP 工具"]
    API --> Studio["图片与视频项目"]
    Studio --> Media["Sculta / HyperFrames / FFmpeg"]
```

| 目录 | 职责 |
| --- | --- |
| [veylo-web/src/features](veylo-web/src/features) | React 页面、图片画布、分镜编辑和设置 |
| [veylo-web/src/lib](veylo-web/src/lib) | HTTP 请求与 SSE 事件接收 |
| [veylo-api/src/veylo/api](veylo-api/src/veylo/api) | FastAPI 入口、认证和工作台接口 |
| [agent](veylo-api/src/veylo/agent) · [providers](veylo-api/src/veylo/providers) | 模型选择、多轮执行、补充指令、审批暂停与恢复 |
| [tools](veylo-api/src/veylo/tools) · [mcp](veylo-api/src/veylo/mcp) | 文件工具、搜索、外部扩展与媒体引擎 |
| [domain](veylo-api/src/veylo/domain) | 资料版本、项目、定时任务、积分和持久化 |

[智能体循环](veylo-api/src/veylo/agent/loop.py) 的设计参考了 [OpenAI Codex](https://github.com/openai/codex)。模型可以发起工具调用，工具结果会回到当前任务。用户可以在两次模型调用之间补充要求，也可以在任务暂停时决定是否授权。

## 常见问题

**能直接把产品图变成三维模型，或者用一句话生成视频吗？**

目前 Sculta 接受参数化建模脚本，视频工作台合成已有素材。原型图直接转三维、文生视频和单镜生成仍在规划中。

**网页打开了，为什么登录时连不上 API？**

先访问健康检查，再核对前端的 API 地址。开发环境允许 `localhost` 和 `127.0.0.1` 的 `5175`、`4175` 端口。请先释放被占用的开发端口，避免浏览器跨域请求失败。

**中文 PDF 导出失败，或者视频无法导出怎么办？**

检查 API 所在机器是否存在[导出工具支持的中文字体](veylo-api/src/veylo/tools/builtin.py)，如文泉驿微米黑。视频导出请检查每个分镜的素材，以及 API 进程能否找到 FFmpeg 和 FFprobe。

**定时任务没有按预期运行怎么办？**

检查任务是否启用、时区是否正确、API 是否持续在线。默认时区为 `Asia/Shanghai`。停机期间的任务请检查运行记录，避免重复手动触发。

## 参与贡献

欢迎通过 [Issues](https://github.com/yeung-cloud/veylo/issues) 提交复现步骤、预期结果、实际结果和运行环境。请先移除密钥、账号信息和私人素材。提交 Pull Request 时说明变更范围，附上相关测试结果和界面截图。

在仓库根目录分别打开终端，使用独立测试环境检查改动。

```bash
cd veylo-web
npm run typecheck
npm test
```

```bash
cd veylo-api
.venv/bin/python -m pytest -q -k "not test_ac07 and not test_r08 and not test_r11 and not test_r12"
```

以上后端命令排除了四项涉及本地媒体工具和 MCP 子进程的集成测试。其余用例也可能需要 FFmpeg 和中文字体。运行[完整测试](veylo-api/tests)前请核对外部工具、下载行为和数据隔离。

## 许可证

本仓库尚未提供许可证。如需复用或分发，请先联系维护者。
