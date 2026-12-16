<div align="center">

# Veylo

**An AI agent workspace for everyday work and creative projects**

Turn a spreadsheet into a report or a set of images into a short video. Research, edit, and reuse the exact version of a file you need across projects.

[简体中文](README.md) · **English**

![Status](https://img.shields.io/badge/status-in_development-5865F2)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19-20232A?logo=react)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)

[Preview](#preview) · [Features](#features) · [Quick start](#quick-start) · [Configuration](#configuration) · [FAQ](#faq) · [Contributing](#contributing)

</div>

## Preview

![Veylo chat workspace](docs/veylo-preview/workspace-chat.png)

| Image studio | Video studio |
| :---: | :---: |
| [![Image canvas and assets](docs/veylo-preview/workspace-image.png)](docs/veylo-preview/workspace-image.png) | [![Project storyboard editor](docs/veylo-preview/workspace-video.png)](docs/veylo-preview/workspace-video.png) |

<details>
<summary>View chat and storyboard editing on mobile</summary>

<p align="center">
  <img src="docs/veylo-preview/workspace-sm-chat.png" width="36%" alt="Mobile chat">
  <img src="docs/veylo-preview/workspace-sm-video.png" width="36%" alt="Mobile storyboard editor">
</p>

</details>

These screenshots show a local browser session with mock API responses and sample content. The interface is currently in Chinese.

## Features

| Workspace | What you can do | Requirements |
| --- | --- | --- |
| Chat | Research the web, analyze Excel files, create SVG charts, and export Word, Excel, PowerPoint, or PDF files. Add instructions, approve actions, or stop a run. | Configure a model for chat and a search provider for web research. |
| Images | Upload references, organize a canvas, generate images from prompts, and send a specific version to an existing storyboard. | Generation requires an image provider. Sculta can turn parametric scripts into GLB models. |
| Video | Write a script, choose or upload media, adjust shot order and duration, save revisions, and export an MP4. | Local composition uses FFmpeg. Image-only storyboards can also use HyperFrames. |
| Library | Keep uploads, generated assets, and reports together. Reuse specific versions across projects. | Files are stored on the API host by default. |
| Schedules | Run recurring instructions in a chosen time zone and save reports to the library. | Keep the API running. Scheduled model calls may incur charges. |
| Extensions | Connect MCP tools, inspect their capabilities, and manage permissions. | The current transport starts local stdio processes. Use trusted commands only. |

### Two workflows to try

**Turn sales data into a weekly report.** Configure a model and upload an `.xlsx` workbook with `Region` and `Sales` headers in the first row. Try this prompt in chat.

> Group sales by region and list the totals in descending order in chat. Create a separate SVG bar chart. Write a short Word report covering the top three regions, their sales totals, and the calculation method.

The tool reads the first worksheet unless you specify a sheet name. Use numeric values in the sales column. Recalculate and save formulas before uploading so the workbook contains their cached results.

**Make a product clip from three images.** In Video (视频), create a storyboard with an opening shot, a detail shot, and a closing shot. Set their durations to 2, 4, and 2 seconds. Upload images or select them from the library, save the project, and choose 合成导出视频 to export. To change the opening image, send another version from Images (图片) to the project. This workflow works with your own media.

## Quick start

Install Git, Python **3.12+** with `venv`, Node.js **22**, and npm. The app has run locally on Linux. The macOS and Windows commands are provided for reference and have not been tested on those platforms.

```bash
git clone https://github.com/yeung-cloud/veylo.git
cd veylo
```

> [!IMPORTANT]
> Start in a clean directory with an isolated, empty database. Check that your shell has no inherited `VEYLO_DATABASE_URL` or provider credentials from other projects. **Skip copying `.env.example`** for this quick start. The example points to PostgreSQL. With the defaults, the API creates `veylo_dev.db` and stores files in `local_storage/` under `veylo-api/`. Startup creates tables, marks interrupted runs as failed, and starts the scheduler.

### 1. Start the API

Open a terminal at the repository root. On Linux and macOS, check that `python3` meets the version requirement.

```bash
cd veylo-api
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m uvicorn veylo.api.app:app --host 127.0.0.1 --port 8090
```

<details>
<summary>Windows PowerShell commands</summary>

```powershell
cd veylo-api
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]" tzdata
.\.venv\Scripts\python.exe -m uvicorn veylo.api.app:app --host 127.0.0.1 --port 8090
```

</details>

Open the [health endpoint](http://127.0.0.1:8090/api/v1/health) and check that `status` is `ok`. Explore requests and responses in the [API documentation](http://127.0.0.1:8090/docs).

### 2. Start the web app

Leave the API running and open a second terminal at the repository root.

```bash
cd veylo-web
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

### 3. Create your first account

Open **[http://127.0.0.1:5175](http://127.0.0.1:5175)**, choose 创建新账号 (Create account), and enter a username, email, and password. There are no default credentials. Usernames require at least 2 characters. Passwords require at least 6 characters and must fit in 72 UTF-8 bytes. Sign in with your username and password next time.

Without a model key you can upload files, arrange images on a canvas, and edit storyboards. Configure the services below to use AI chat, web research, or image generation.

## Configuration

Set only the variables you need in `veylo-api/.env` and restart the API. See the [example file](veylo-api/.env.example) for variable names and the [settings module](veylo-api/src/veylo/core/config.py) for defaults.

For example, to use Alibaba Cloud DashScope with Bocha search, fill in your own keys below. Omit the last two lines for chat alone.

```dotenv
DASHSCOPE_API_KEY=
VEYLO_SEARCH_PROVIDER=bocha
BOCHA_API_KEY=
```

| Capability | Settings | Behavior |
| --- | --- | --- |
| Chat | `DASHSCOPE_API_KEY`, `OPENAI_API_KEY`, or `APIYI_API_KEY` | Auto checks OpenAI, DashScope, then APIYi and selects the first configured provider. DashScope uses `qwen-max` by default. The others use `VEYLO_DEFAULT_MODEL`. Failed requests do not switch providers automatically. |
| Web research | `VEYLO_SEARCH_PROVIDER` | Defaults to `none`. Pair `bocha` with `BOCHA_API_KEY` or `tavily` with `TAVILY_API_KEY`. |
| Image generation | `OPENAI_API_KEY` or `APIYI_API_KEY` | OpenAI takes priority. The account needs access to the image model. A DashScope key alone supports chat only. |
| Local media | `ffmpeg`, optionally `ffprobe`, `hyperframes`, and `sculta` | Put the commands on the API host's PATH. If Sculta is missing, the adapter may download and run `sculta-3d` via `npx`. |
| Storage | `VEYLO_DATABASE_URL`, `VEYLO_STORAGE_LOCAL_DIR` | Defaults to SQLite and a local directory. For PostgreSQL use a separate empty database with the `postgresql+asyncpg://` URL prefix. |
| Web client | `VITE_VEYLO_API_BASE` | Set in `veylo-web/.env.local`. Defaults to `http://127.0.0.1:8090`. Restart the web dev server after changes. |

Check `available` in the [model catalog](http://127.0.0.1:8090/api/v1/models) and `search_provider` in the health response. These fields reflect local configuration. A real request is needed to confirm credentials, connectivity, and model access.

### Schedules and MCP extensions

- **Weekly briefing.** With a model and search configured, open Schedules (定时) and choose Monday at 9 AM. Try “Find three changes in the solar industry from the past seven days. Group them by topic and link each source.” Schedules created in the web app use Shanghai time. Reports appear in the library.
- **Local tools.** In Extensions (扩展), choose 添加扩展工具 and enter a name and a launch command in the form `stdio:<executable> [arguments]`. Paths refer to the API host. Adding a server starts its process for tool discovery. Verify its source first and keep secrets out of arguments.

### Data and costs

- Keep API keys on the server and keep `.env` out of Git. Review what will be sent before approving access to files or retrieved content. Revoking access affects future requests only.
- New accounts receive 1,000 in-app credits by default. Model, image, and search providers bill separately. If a request times out with an unresolved charge, check the provider's records before retrying.
- Run one API worker for local use. Before sharing an instance, replace the development `VEYLO_JWT_SECRET` and review allowed origins, backups, process isolation, and recovery. Production deployment has not been validated.

## Architecture

```mermaid
flowchart LR
    UI["React workspace"] -->|REST / SSE| API["FastAPI"]
    API --> Agent["Agent loop"]
    API --> Jobs["Scheduler"]
    Jobs --> Agent
    Agent --> Model["Models"]
    Agent --> Tools["Tool router"]
    Tools --> Files["Search and files"]
    Tools --> MCP["MCP tools"]
    API --> Studio["Image and video projects"]
    Studio --> Media["Sculta / HyperFrames / FFmpeg"]
```

| Directory | Responsibility |
| --- | --- |
| [veylo-web/src/features](veylo-web/src/features) | React views, canvas, storyboard editor, and settings |
| [veylo-web/src/lib](veylo-web/src/lib) | HTTP client and SSE events |
| [veylo-api/src/veylo/api](veylo-api/src/veylo/api) | FastAPI entry point, authentication, and workspace routes |
| [agent](veylo-api/src/veylo/agent) · [providers](veylo-api/src/veylo/providers) | Model selection, multi-step execution, steering, and approval handling |
| [tools](veylo-api/src/veylo/tools) · [mcp](veylo-api/src/veylo/mcp) | File processing, search, external tools, and media engines |
| [domain](veylo-api/src/veylo/domain) | Asset versions, projects, schedules, credits, and persistence |

The [agent loop](veylo-api/src/veylo/agent/loop.py) draws on [OpenAI Codex](https://github.com/openai/codex). A model can call tools and use their results in the next step. You can add instructions between model calls or decide whether to approve a paused action.

## FAQ

**Can I convert a product photo into a 3D model or generate video from a prompt?**

Sculta currently accepts parametric modeling scripts. The video studio composes existing media. Direct image-to-3D, text-to-video, and single-shot generation are planned.

**The page loads, but sign-in cannot reach the API. What should I check?**

Open the health endpoint and check the web client's API address. The development API allows `localhost` and `127.0.0.1` on ports `5175` and `4175`. Free up the expected port to avoid cross-origin errors.

**Why did a Chinese PDF or video export fail?**

Check that the API host has a [supported Chinese font](veylo-api/src/veylo/tools/builtin.py) such as WenQuanYi Micro Hei. For video, check each shot's media and make sure the API can run FFmpeg and FFprobe.

**Why did a scheduled task miss its run?**

Check that the schedule is enabled, the time zone is correct, and the API stayed online. The default time zone is `Asia/Shanghai`. Inspect the run history before manually retrying a missed task.

## Contributing

Open an [issue](https://github.com/yeung-cloud/veylo/issues) with reproduction steps, expected and actual behavior, and your environment. Remove secrets, account details, and private media first. For pull requests, describe the scope and include relevant test results and screenshots.

Use separate terminals at the repository root with an isolated test environment.

```bash
cd veylo-web
npm run typecheck
npm test
```

```bash
cd veylo-api
.venv/bin/python -m pytest -q -k "not test_ac07 and not test_r08 and not test_r11 and not test_r12"
```

The backend command excludes four integration tests involving local media tools and MCP subprocesses. Other tests may still need FFmpeg and Chinese fonts. Review external tools, downloads, and data isolation before running the [full suite](veylo-api/tests).

## License

This repository does not include a license yet. Contact the maintainer before reusing or distributing the project.
