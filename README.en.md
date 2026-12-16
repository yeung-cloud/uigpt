# Veylo

[中文](README.md) | **English**

Veylo brings chat, research, document analysis and visual projects into a shared workspace. Start with a question or a file, then reuse a saved result in an image canvas or storyboard.

Development is in progress. The new application lives in `veylo-web/` and `veylo-api/`. Legacy UIGPT data and deployment files remain separate.

## Preview

These local browser captures use simulated responses and an example storyboard. The images show the interface only.

![Start a chat](docs/veylo-preview/workspace-chat.png)

[Image canvas](docs/veylo-preview/workspace-image.png) · [Storyboard editor](docs/veylo-preview/workspace-video.png) · [Mobile chat](docs/veylo-preview/workspace-sm-chat.png) · [Mobile editor](docs/veylo-preview/workspace-sm-video.png)

## What you can do

| Workspace | Workflow | Requirements and limits |
| --- | --- | --- |
| Chat | Ask follow-up questions, approve private file sharing, stop a run or resume a pending request. | Configure a compatible model. Revocation affects future requests only. |
| Research and files | Search the web, aggregate spreadsheet rows, create charts and export Office documents or a PDF. | Search needs a configured Bocha or Tavily provider. Chinese PDF export needs a supported CJK font. |
| Images | Use a reference image, request a generation through chat, then reuse the selected version in a video project. | Generation needs a supported image provider. Sculta uses a modeling script. Automatic reconstruction from a photo is pending. |
| Video | Choose assets, arrange shots and export a composition. | Local composition uses HyperFrames or FFmpeg. A text-to-video provider and single-shot generation remain pending. |
| Library and tools | Keep files and versions together, connect MCP tools and review permissions. | Storage is local by default. Remote MCP transports need separate verification. |
| Automations | Run a scheduled instruction in its time zone and save a report. | Scheduling runs in the API process. Production failover and distributed scheduling remain pending. |

## Architecture

```mermaid
flowchart TB
    Web["veylo-web (React 19 + TS + Vite 6 + Tailwind v4)"] -->|REST + SSE after_seq| Api["veylo-api (FastAPI + Python 3.12+)"]
    Api --> Loop["Agent Loop (Turn / Steer / Compaction / Approval Gate)"]
    Loop --> GW["Multi-Model Gateway (OpenAI GPT / DashScope / APIYi)"]
    Loop --> Router["Tool Router + Async RWLock Dispatcher"]
    Router --> Builtin["Real Tools: Excel Analysis / SVG Charts / DOCX·PPTX·PDF / Web Search"]
    Router --> Studio["Studio & MCP: Canvas / Video State Machine / Sculta 3D / HyperFrames / Custom MCP"]
    Api --> DB[("SQLite / PostgreSQL")]
    Api --> Storage[("Local file storage")]
```

---

## Codex-Inspired Agent Loop

`veylo-api/src/veylo/agent/loop.py` and `veylo-api/src/veylo/tools/base.py` adapt core execution patterns from [openai/codex](https://github.com/openai/codex) (pinned commit `58c431d`):

1. The loop checks for additional instructions between model calls.
2. The router coordinates reads and writes. Calls within one database session run in sequence.
3. Private attachments and costly tools can pause for approval. Revocation limits future use of private context.
4. Credits are reserved before execution. A failed media check releases the reservation. A provider timeout with an unknown outcome may require reconciliation.
5. External content is flagged so the corresponding run can be excluded from memory extraction.

---

## Platform Verification Matrix

| Platform | Verification Status | Tested Environment |
| --- | --- | --- |
| **Linux (x86_64)** | Previous local test environment, current UI pending verification | Python `3.14.4`, Node.js `v22.23.1`, npm `11.18.0`, FFmpeg `8.0.1` |
| **macOS** | Not verified in this cycle | Expected compatible with Python 3.12+ / Node 22+ |
| **Windows** | Not verified in this cycle | WSL2 recommended |
| **Docker** | Not verified in this cycle | Veylo containers planned prior to production cutover |

---

## Quick Start

Use Python 3.12+, Node.js 22 and a separate local database. Media validation requires FFmpeg and FFprobe. The studio integrations use Sculta and HyperFrames. Some integration tests invoke local tools and may fetch packages. Check the environment before running them.

### Backend (`veylo-api`)

```bash
cd veylo-api
test -e .env || cp .env.example .env
# Add OPENAI_API_KEY in .env (never commit real secrets)
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
.venv/bin/uvicorn veylo.api.app:app --reload --port 8090
```

### Frontend (`veylo-web`)

```bash
cd veylo-web
npm install
npm run typecheck
npm run test
npm run dev
```

Open `http://localhost:5175`.

---

## Deployment and verification

Use an isolated, empty database. Startup creates tables and reconciles running jobs. An enabled schedule can call an external model and consume credits. Never point tests at a live database. Use a single API worker until recovery across workers has been verified. The legacy Compose file targets UIGPT.

## Roadmap

- Verify live image and video providers and direct photo-to-3D workflows.
- Validate distributed processing, storage and recovery before switching deployments.

## Contributing

Include the user workflow, a regression test, and the exact checks you ran. Keep credentials, private documents and generated media out of patches.
