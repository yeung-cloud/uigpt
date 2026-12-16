# UIGPT

UIGPT 是一个面向设计与内容创作的 AI 工作台。浏览器中可以进行流式对话、生成或编辑图像、绘制全屋户型并生成效果图，也可以从文字或起始帧生成视频。登录后可管理历史记录、作品和知识库。

## Miren 部署入口

已配置的本机集群入口为 **https://localhost**，登录页为 **https://localhost/login**。全新安装的默认超级管理员为 **`admin` / `admin123`**。该密码按项目约定写在数据库初始化代码中。初始化器仅在用户表为空时创建账号，以随机加盐的 BCrypt 哈希保存密码。已有任何用户时跳过创建，改过的密码和已有权限会保留。对外开放服务前，请在个人中心更改初始密码。

Miren v0.18.0 在 `local` 和 `tencent-cloud` 共用两份 App 清单，分别用原有 Dockerfile 发布固定单实例前端和后端。Nginx 提供 SPA 和同源 `/api`，用当前集群的 Host、TLS 校验名和信任链访问后端。后端绑定 MySQL 8 shared 和 Valkey 8 small，首次部署关闭 RAG。[多集群部署手册与回滚命令](docs/miren.md) · [首次本地验收记录](docs/local-verification.md)

腾讯云前端域名为 `ui.yeung.cloud`，API 域名为 `ui-api.yeung.cloud`。在 `yeung.cloud` 托管区将泛域名 A 记录 `*` 指向服务器公网 IPv4，再将两个名字分别绑定到 `uigpt-frontend` 和 `uigpt-backend`。域名正在审核，远端发布和公网 HTTPS 验收待授权后执行。[DNS 与 Route](docs/miren.md#dns-与-route) · [首次发布与数据库初始化](docs/miren.md#首次发布与数据库初始化)

首次部署前，可用 `python3 docker/miren-release.py -C tencent-cloud secret-status` 只读检查 10 个 Secret。获准初始化后，新库用 `secrets --database-mode new`，恢复已有模型密文用 `secrets --database-mode restore` 并在终端隐藏输入原模型主密钥。复用 local 的 APIYi 和 COS 时，从原始凭据来源输入相同值。中断后可重跑原命令，已创建的路径会跳过。[Secret 初始化、补单项和预检](docs/miren.md#首次初始化-secret)

完成首次安装后，在仓库根目录显式选择集群。以下命令核对版本、Secret 和 Addon，然后依次发布前后端。只更新一端时可在 `deploy` 后追加 `--only frontend` 或 `--only backend`。

```bash
C=local
python3 docker/miren-release.py -C "$C" check
python3 docker/miren-release.py -C "$C" deploy
```

![本地部署的新版聊天首页](docs/多模态对话.png)

## 功能与入口

| 页面 | 使用方法 | 主要实现 |
| --- | --- | --- |
| 对话 `/chat` | 访客可输入问题并接收 SSE 回复。登录后可使用参考图、恢复历史会话和查看积分 | `ChatView.vue`、`ChatController`、`ChatService` |
| 图片创作 `/image-gen` | 选择文生图、图生图、局部编辑等工具，填写描述或上传参考图。生成结果可收藏并在作品库查看 | `ImageGenView.vue`、`ImageStudioController` |
| 全屋设计 `/home-design` | 新建项目，按楼层绘制房间、门窗和楼梯，再申请布局提案、生成或编辑效果图 | `HomeDesignView.vue`、`HomeDesignController` |
| 视频创作 `/video-gen` | 输入描述或上传起始帧，选择画幅、时长，提交后查看任务进度和视频 | `VideoGenView.vue`、`VideoStudioController` |
| 知识库 `/knowledge` | 登录后管理私有知识库。超级管理员可维护公共库。启用 RAG 并配置 Embedding、Qdrant 后可使用向量检索 | `KnowledgeBaseView.vue`、`KnowledgeBaseController` |
| 提示词与技能 `/prompts`、`/skill-plaza` | 使用共享提示词模板，超级管理员可维护模板。作图技能保存在当前浏览器，可在图片工作台选用 | `PromptsView.vue`、`SkillPlaza.vue`、`skillStore.js` |
| 对话与作品归档 | `/history` 查看会话，`/works` 和 `/studio-works` 查看图片及工作台归档 | `HistoryView.vue`、`MyWorksView.vue`、`StudioWorksLibraryView.vue` |
| 账号与管理 | 注册、登录、找回密码、个人中心和站内信。管理员可进入 `/admin/users`、`/admin/site-mail`，具体操作按服务端权限执行 | `AuthController`、`AdminUserController`、`SiteMailAdminController` |

图片工作台会合并本轮描述与图片会话上下文，经提示词规划和可选的知识检索，再由 APIYi 调用 Gemini 的 `generateContent`。图片与视频持久化依赖对象存储和对应的上游服务。普通文字聊天可以独立于 Qdrant 运行。

## 项目结构与运行依赖

```mermaid
flowchart LR
    UI[Vue SPA / Nginx] -->|/api 与 SSE| API[Spring Boot · 8088]
    API --> SQL[(MySQL 8)]
    API --> Cache[(Redis 或 Valkey)]
    API --> Models[对话、图像与视频 API]
    API --> COS[腾讯云 COS]
    API -. 启用向量检索 .-> Q[Qdrant 与 Embedding API]
```

| 路径 | 内容 |
| --- | --- |
| `frontend/` | Vue 3、Vue Router、Pinia、Axios、Vite 8。路由在 `src/router/`，页面在 `src/views/`，组件在 `src/components/` |
| `frontend/nginx/` | SPA 路由回退、API 反向代理、SSE 无缓冲转发和 Miren 上游 TLS 配置 |
| `backend/` | Java 17、Spring Boot 3.3.5、Maven、Spring MVC / WebClient、Spring Data JPA、Redisson |
| `backend/src/main/resources/` | 公共配置 `application.yml`、Miren profile、提示词资源 |
| `backend/.miren/`、`frontend/.miren/` | 两个 Miren App 的构建、服务、实例和运行环境声明 |
| `docker/`、`docker-compose.server.yml` | Compose 清单与环境示例、MySQL 初始化器 |
| `docs/` | MySQL 建表基线、部署手册、全屋设计说明及历史变更记录 |

## 源码开发

准备 **Node.js 22.12+ 的 22.x、JDK 17、Maven、MySQL 8、Redis 或 Valkey**。先为开发环境分配独立数据库和账号。初始化器需要 MySQL 8 命令行客户端和 Python 3，首次创建用户还需要 Python 的 `bcrypt` 包。已创建的空开发库可用以下命令初始化，按提示输入数据库密码。

```bash
python3 docker/miren-init-db.py --standalone --host 127.0.0.1 --port 3306 --database uigpt --user uigpt
```

在后端运行环境中设置数据库、Redis、JWT 及所需上游密钥。也可在本机的 `backend/.env` 配置这些值。后端默认监听 8088，前端开发服务器在 5173，通过 Vite 把 `/api` 转发至后端。

```bash
# 终端一，仓库根目录
./backend/start-dev.sh

# 终端二
cd frontend
npm ci
npm run dev
```

| 用途 | 主要配置 |
| --- | --- |
| 开发数据库 | `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USERNAME`、`DB_PASSWORD`，也可使用 `DB_URL` |
| 开发 Redis | `REDIS_HOST`、`REDIS_PORT`，启用认证时设置 `SPRING_DATA_REDIS_PASSWORD` |
| JWT 与模型池密钥 | `UIGPT_JWT_SECRET`、`UIGPT_MODEL_KEY_MASTER`。已有加密模型凭据时，部署需沿用原模型主密钥 |
| 模型与媒体 | 按使用的服务配置 `APIYI_API_KEY`、`DASHSCOPE_API_KEY` 等；COS 使用 `COS_SECRET_ID`、`COS_SECRET_KEY`、`COS_BUCKET`、`COS_REGION` |
| 可选检索 | `UIGPT_RAG_ENABLED`、`UIGPT_RAG_QDRANT_URL`、`UIGPT_RAG_EMBEDDING_API_KEY` |
| Miren | `application-miren.yml` 使用 Addon 注入的 `MYSQL_*` 和 `REDIS_*`，其他服务凭据由 Miren Secret 引用。前端构建只使用公开配置 |

## Docker Compose

Compose 使用已有前后端镜像、外部 MySQL、同一网络内的 Redis 和带命名卷的 Qdrant。前端为宿主机 80 → Nginx 8080，后端为 8088 → Spring 8088。首次部署从示例创建本地配置并填写所需凭据，已有环境继续使用自己的 `server.env`。如从当前源码构建，可使用以下命令。

```bash
# 仅在首次缺少配置时复制，然后编辑 server.env
test -f server.env || cp docker/server.env.example server.env
docker build -t uigpt-backend:local backend
docker build -t uigpt-frontend:local frontend
BACKEND_IMAGE=uigpt-backend:local FRONTEND_IMAGE=uigpt-frontend:local docker compose -f docker-compose.server.yml up -d
```

数据库初始化与升级分开处理。Miren 与显式指定的独立 MySQL 可通过同一初始化器建表。它检查目标库、获取命名锁、仅对空库应用基线，遇到不完整的结构会中止。Hibernate 使用 `ddl-auto=none`。已有库升级须核对实际结构及每条迁移，历史增量脚本包含数据清理语句。[Compose 运行说明](docker/README.md) · [配置与数据说明](docs/setup.md)

## 构建与验证

```bash
(cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 mvn -B -ntp package)
(cd frontend && npm ci && npm run build)
docker compose -f docker-compose.server.yml config --no-env-resolution -q
```

Maven 的 `package` 会运行仓库的 JUnit 测试。前端产物在 `frontend/dist/`。验证流式传输时，通过前端入口请求 `POST /api/chat/stream`，检查多次到达的 `delta` 和结束事件。登录验证可在浏览器输入默认账号，再打开用户管理页核对权限。
