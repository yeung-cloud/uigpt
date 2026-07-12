# 环境与部署

1. 安装 JDK 17、Maven、Node.js 18+、MySQL 8+。
2. 执行 `docs/schema-mysql.sql` 创建数据库与**全部业务表**（含知识库、图片工作台会话、站内信等；勿再执行已移除的 `backend/src/main/resources/db/*.mysql.sql` 拆脚本）。
3. 配置后端环境变量：`DB_PORT`、`DB_NAME`、`DB_USERNAME`、`DB_PASSWORD`（及可选 `DB_HOST`）、`UIGPT_JWT_SECRET`、对话密钥（如 `DASHSCOPE_API_KEY`；访客未登录对话可单独配置 `QIANWEN_API_KEY`，见 `application.yml` 的 `uigpt.guest-chat`）等；`backend/config/uigpt-local.yml` 勿写入数据库密码（见根目录 `README.md`）。
4. 启动 `backend` 与 `frontend`；开发时前端通过 Vite 将 `/api` 代理到 `http://localhost:8088`。

## 本地后端启动（系统默认 Java 25）

`backend/start-dev.sh` 会仅在自身及 Maven 子进程内使用 JDK 17，不会修改终端、系统或其它项目的 Java 版本。Ubuntu 首次使用时安装：

```bash
sudo apt install -y openjdk-17-jdk
cd backend && ./start-dev.sh
```

默认 JDK 路径为 `/usr/lib/jvm/java-17-openjdk-amd64`。非标准安装路径可在启动前临时指定 `UIGPT_JDK17_HOME=/你的/jdk17路径 ./start-dev.sh`。

生产构建：`cd frontend && npm run build`，部署 `frontend/dist` 并反向代理 `/api` 到后端。

## MySQL 与数据库连接（运维排查）

前端与接口对连接类问题仅提示「网络异常，请稍后再试」；详细原因请看**后端日志**。部署时请自行确认：

1. **MySQL 已启动**，与后端**网络互通**（防火墙 / 安全组放行数据库端口）。
2. 环境变量 **`DB_URL`**（或 **`DB_HOST`、`DB_PORT`、`DB_NAME`**）及 **`DB_USERNAME`、`DB_PASSWORD`** 与实例一致；密码为空时勿遗漏配置项。
3. 已执行 **`docs/schema-mysql.sql`** 创建库表（含 **`chat_conversations`、`chat_messages`、`knowledge_bases`** 等）。若是**已有库升级**，请再执行 **`docs/migrate-incremental-columns.sql`**（可重复执行），否则会缺列（例如 **`studio_channel`**、**`knowledge_documents.knowledge_base_id`**）导致会话列表或知识库 500。
4. **Docker** 内后端访问宿主机 MySQL 时，主机名常用 **`host.docker.internal`**（Linux 需额外配置）；在 **`server.env`**（或等价挂载配置）中写入正确账号密码并重启容器。

## 全屋设计与图片工作台改造（上线说明）

**升级顺序（已有库）：** 先执行 `docs/schema-mysql.sql`（新库）或 `docs/migrate-incremental-columns.sql`（已有库可重复执行）→ 重启后端 → 部署前端 `dist`。

**新增能力：**

| 能力 | 说明 |
|------|------|
| 导航 | 「AI 全屋设计」`/home-design`（需登录）；「知识库」全员可见，私有库自管 |
| 图片工作台 | 首轮固定四图预扣；选图后单图严格保真（一张预扣）；失败按张退款 |
| 私有知识库 | 文本类导入；检索合并当前用户私有库 + 可选公共库；不接受自定义 Qdrant collection |
| 全屋设计 | 多层 SVG 户型、500ms 自动保存、AI 布局提案确认后应用、后台按房间/鸟瞰生成、历史严格保真编辑、ZIP 下载 |
| 视觉 | 深石墨 + 靛紫 `#6d5dfc` / hover `#a99dff` |

**手工验收清单（联调）：**

1. 普通用户创建私有知识库并上传 TXT/PDF，待状态可用。
2. 图片工作台首轮四图积分预扣；选图后严格保真只扣一张。
3. 新建全屋项目 → 选中房间后在格子上涂色 → AI 提案确认 → 选房间+鸟瞰提交任务。
4. 确认任务项状态、取消仅退未开始项、失败退款；历史图严格保真后手动「设为当前」；下载单图与 ZIP。
5. 聊天上传图片，确认多模态对话仍可用。

## 变更记录

### 2026-07-13 - 修复全屋出图参数误报与强化户型提示词

- 变更摘要：APIYi 返回的图片尺寸/比例 400 参数错误不再统一伪装为 502 网络异常；当网关明确不支持 `responseFormat.image` 时，Nano Banana 自动去掉可选尺寸/比例并仅重试一次，仍失败则保留真实的 4xx 原因。文生图读超时默认保持 240 秒。
- 户型约束：效果图提示词移除与格子蓝图重复的 `layout.cells` 大 JSON，只将实际涂色的房间、紧凑格子蓝图、门窗等结构发送给模型；未涂房间及其要求不会进入提示词。每个已涂房间的 `config` 和非空 `specialRequirements` 均声明为必须执行，知识库仅可作为材料/色彩参考，不能覆盖结构。
- 前端校验：全屋生成只提交当前画布上实际涂出的房间；没有已涂房间时不提交任务。
- 影响文件：`backend/src/main/java/top/uigpt/service/{ApiYiImageService,HomeDesignPromptBuilder,HomeDesignGenerationRunner}.java`、`backend/src/test/java/top/uigpt/service/{ApiYiImageServiceTest,HomeDesignPromptBuilderTest}.java`、`frontend/src/views/HomeDesignView.vue`、`docs/setup.md`。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignPromptBuilderTest,ApiYiImageServiceTest test` → 4 tests passed；`mvn test` → 29 tests passed；`cd frontend && npm run build` 通过。

### 2026-07-13 - 全屋鸟瞰结构、任务恢复与画布操作优化

- 变更摘要：鸟瞰/房间效果图提示词新增逐行格子蓝图，明确未涂格不可补成房间、格子边界即墙体（门位除外）；新增运行中任务恢复接口，页面刷新后继续显示每张图进度；画布工具增加「涂大门」，画布固定高度并由整页滚动承载生成结果。
- 超时：APIYi 文生图/图像编辑读超时默认从 100 秒调至 240 秒，可用 `APIYI_GENERATION_READ_TIMEOUT_SECONDS` 覆盖；网络/读超时会写入后端日志，4xx、积分、对象存储与空结果仍按各自原因处理。
- 影响文件：`HomeDesignPromptBuilder.java`、`HomeDesignGenerationService.java`、`HomeDesignController.java`、`HomeDesignGenerationJobRepository.java`、`ApiYiImageService.java`、`WebConfig.java`、`application.yml`、`frontend/src/{api,views,components}/home-design/*`、相关单测。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignGenerationServiceTest,HomeDesignPromptBuilderTest test` → 8 tests passed；`cd frontend && npm run build` 通过。

### 2026-07-12 - 更新腾讯云 TCR 镜像地址说明

- 变更摘要：容器构建与发布文档统一使用 `krccr.ccs.tencentyun.com/uigpt/frontend`、`krccr.ccs.tencentyun.com/uigpt/backend`，示例标签为 `v4.2`。
- 影响文件：`docker/README.md`、`docs/setup.md`。
- 验证：前后端 `v4.2` 镜像均已完成本地 Docker 构建；推送需具有该 TCR 命名空间权限的登录凭据。

### 2026-07-12 - 全屋设计生成进度、结构约束与结果区优化

- 变更摘要：生成项新增持久化阶段进度（排队、准备结构提示词、调用上游、保存、完成），前端按项展示百分比与进度条；房间效果图改为绑定该房间所属楼层，鸟瞰图携带每层完整的格子/门窗/楼梯/房间数据，并将户型声明为不可改变的硬约束。
- 结果交互：严格保真编辑记录来源图，展示层在原卡片位置替换为最新编辑版本，其他房间/鸟瞰卡片顺序和图片不变；新增「查看」大图预览；结果图网格独立滚动，画布默认使用「选择」工具。
- 数据库：新库使用更新后的 `schema-mysql.sql`；已有库须再次执行可重复的 `docs/migrate-incremental-columns.sql`，补齐 `home_design_generation_items.source_item_id` 与 `progress_percent`。
- 影响文件：`HomeDesignPromptBuilder.java`、`HomeDesignGenerationRunner.java`、`HomeDesignGenerationService.java`、`HomeDesignGenerationItem*.java`、`HomeGenerationResults.vue`、`HomeDesignView.vue`、`HomeFloorPlanCanvas.vue`、两份 SQL、相关单测。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignGenerationServiceTest,HomeDesignPromptBuilderTest test` → 7 tests passed；`cd frontend && npm run build` 通过。

### 2026-07-12 - 增量迁移补齐 prompt_templates

- 变更摘要：已有库升级时若缺 `prompt_templates`，打开「提示词」会报表不存在；已将该表补入 `migrate-incremental-columns.sql`。
- 影响文件：`docs/migrate-incremental-columns.sql`、`docs/setup.md`
- 影响：执行增量迁移后提示词菜单可用；与全屋生成修复独立。
- 验证：对照 `schema-mysql.sql` 中 `prompt_templates` 定义人工核对。

### 2026-07-12 - 修复全屋生成任务提交后不执行

- 变更摘要：`submitGeneration` 改为在事务 `afterCommit` 后再触发异步 `runJob`，避免异步线程读不到尚未提交的 job/items 而静默跳过；任务缺失时补充告警日志。
- 影响文件：`HomeDesignGenerationService.java`、`HomeDesignGenerationRunner.java`、`HomeDesignGenerationServiceTest.java`、`docs/setup.md`
- 影响：提交生成后后台会实际出图；无活跃事务时仍立即调度（单测路径）。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignGenerationServiceTest test` 通过。

### 2026-07-12 - 全屋设计楼层删除 UI

- 变更摘要：楼层条每项增加「×」删除按钮（仅剩一层时禁用），二次确认后调用 `deleteHomeFloor`；删除当前层时自动切到剩余层中 `sortOrder` 最小者；格子涂色画布规格标记为已实施。
- 影响文件：`frontend/src/api/homeDesign.js`、`frontend/src/views/HomeDesignView.vue`、`docs/superpowers/specs/2026-07-12-home-design-grid-canvas-design.md`、`docs/setup.md`
- 影响：误加楼层可在工作台删除（非最后一层）；删除后房间与格子数据从服务端移除。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignProjectServiceTest test` → 5 tests passed；`cd frontend && npm run build` 通过。

### 2026-07-12 - 全屋设计格子涂色画布

- 变更摘要：户型编辑由画墙改为格子涂色；工具栏提供涂房间/橡皮擦/选择/平移；选中房间后在格子上着色，保存后自动同步房间 polygon；选择工具支持框选、Delete 与右键删除格子/家具。
- 影响文件：`frontend/src/utils/homeDesignCells.js`、`frontend/src/components/home-design/HomeFloorPlanCanvas.vue`、`frontend/src/views/HomeDesignView.vue`、`frontend/src/components/home-design/HomeDesignInspector.vue`、`docs/setup.md`
- 影响：`layout.cells` 为稀疏格坐标列表；旧 `walls` 不再绘制；涂色须先在右栏选中房间。
- 验证：`cd frontend && npm run build` 通过。

### 2026-07-12 - 全屋设计项目列表导航

- 变更摘要：`/home-design` 进入后先展示项目列表（名称、更新时间），点击「打开」进入工作台；工作台顶栏增加「← 项目列表」返回，下拉仍可切换项目。
- 影响文件：`frontend/src/views/HomeDesignView.vue`、`docs/setup.md`
- 影响：不再自动打开首个项目；空列表仍显示新建引导。
- 验证：`cd frontend && npm run build` 通过。

### 2026-07-12 - 全屋设计删除楼层 API

- 变更摘要：新增 `DELETE /api/home-design/projects/{projectId}/floors/{floorId}`，删除楼层时级联删除其房间且至少保留一层；默认 `layout_json` 增加 `origin` 与 `cells` 字段。
- 影响文件：`HomeDesignProjectService.java`、`HomeDesignController.java`、`HomeDesignProjectServiceTest.java`、`docs/setup.md`
- 影响：仅剩一层时返回 400「至少保留一层」；新建/新增楼层默认 layout 含空 `cells` 数组与 `origin`。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignProjectServiceTest test` → 5 tests passed。

### 2026-07-12 - 全屋格子涂色画布实施计划

- 变更摘要：新增格子涂色、框选删除、删楼层与项目列表导航的分任务实施计划。
- 影响文件：`docs/superpowers/plans/2026-07-12-home-design-grid-canvas.md`、`docs/setup.md`
- 影响：待按任务 TDD 实施；未改运行时。
- 验证：对照规格核对任务覆盖；未跑构建。

### 2026-07-12 - 全屋格子涂色画布设计规格

- 变更摘要：新增户型「格子涂色 + 框选/右键删除 + 可删楼层 + 项目列表两级导航」设计规格，待实施。
- 影响文件：`docs/superpowers/specs/2026-07-12-home-design-grid-canvas-design.md`、`docs/setup.md`
- 影响：明确 `layout.cells`、房间 polygon 自动生成、`DELETE .../floors/{id}`、列表↔工作台；未改运行时。
- 验证：规格经产品确认；未跑构建。

### 2026-07-12 - 全屋设计与图片工作台改造收尾

- 变更摘要：汇总上线步骤、新增菜单与积分语义，并将设计规格标记为已实施；记录自动化回归结果。手工主路径（真实上游出图、私有库上传等）需在联调环境按下列清单验收。
- 影响文件：`docs/setup.md`、`docs/superpowers/specs/2026-07-12-ai-home-design-and-image-studio-design.md`
- 影响：运维需先跑全量/增量 SQL；产品侧新增「AI 全屋设计」、知识库列表与深色 B 创作台。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn test` → 22 tests passed；`cd frontend && npm run build` 通过。

### 2026-07-12 - 全屋生成结果与深色 B 视觉统一

- 变更摘要：全屋结果区支持 1.5s 轮询、历史图点选、单图严格保真编辑（新图入历史且不自动采用）；图片工作台与侧栏统一石墨底 + `#6d5dfc` / `#a99dff` 强调色。
- 影响文件：`HomeDesignGenerationService.java`、`HomeDesignController.java`、`HomeStrictEditRequest.java`、`HomeDesignGenerationServiceTest.java`、`frontend/src/api/homeDesign.js`、`HomeDesignView.vue`、`HomeGenerationResults.vue`、`ImageGenView.vue`、`image-studio/*`、`ModuleLayout.vue`、`style.css`、`docs/setup.md`
- 影响：`GET .../generation-items` 列出项目历史；`POST .../generation-items/{id}/strict-edit` 按一张预扣/失败退款；取消仅对仍排队项生效；未改 `package-lock.json`。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignGenerationServiceTest test` 通过；`cd frontend && npm run build` 通过。

### 2026-07-12 - 全屋设计户型工作台前端

- 变更摘要：新增受登录保护的 `/home-design` 路由与导航；原生 SVG 户型画布（网格/墙体/房间/家具）、500ms 防抖自动保存，以及 AI 布局提案确认后再应用的右栏工作台。
- 影响文件：`frontend/src/router/index.js`、`frontend/src/layouts/ModuleLayout.vue`、`frontend/src/api/homeDesign.js`、`frontend/src/views/HomeDesignView.vue`、`frontend/src/components/home-design/*`、`docs/setup.md`
- 影响：登录用户可绘制户型、管理楼层/房间属性、请求并确认 AI 布局提案、提交按房间生成任务；不引入第三方绘图库；未改动 `frontend/package-lock.json`。
- 验证：`cd frontend && npm run build` 通过。

### 2026-07-12 - 全屋后台按房间生成与积分预扣

- 变更摘要：新增全屋生成任务服务与异步执行器；提交时按项数预扣积分，失败/取消未开始项退款；支持查询、取消、设当前采用版本与 ZIP 流式下载。
- 影响文件：`HomeDesignGenerationService.java`、`HomeDesignGenerationRunner.java`、`HomeDesignController.java`、`AsyncConfig.java`、`HomeGenerationRequest.java`、`HomeDesignGeneration*Dto.java`、`HomeDesignGenerationServiceTest.java`、`docs/setup.md`
- 影响：`POST /api/home-design/projects/{id}/generation-jobs` 预扣后后台逐项调用 Nano Banana；已发起项不可强制中断，取消后不自动设为当前采用。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignGenerationServiceTest,HomeDesignPromptBuilderTest,HomeDesignProjectServiceTest test` 通过。

### 2026-07-12 - 纯文本全屋布局 Agent

- 变更摘要：新增 `HomeDesignPromptBuilder` / `HomeDesignAgentService` 与 `/api/home-design` 项目与布局提案接口；Agent 仅消费结构化户型与知识库文本，禁止图片 URL/Base64；提案需用户确认后再应用，且不可改墙体与房间 polygon。
- 影响文件：`HomeDesignPromptBuilder.java`、`HomeDesignAgentService.java`、`HomeDesignController.java`、`HomeLayoutProposal.java`、`ApiYiImageService.java`、`HomeDesignPromptBuilderTest.java`、`docs/setup.md`
- 影响：`POST .../layout-proposals` 返回说明与 patch；`.../apply` 合并门窗楼梯家具并校验家具 `roomId`。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignPromptBuilderTest,HomeDesignProjectServiceTest test` 通过。

### 2026-07-12 - 全屋设计项目持久化模型

- 变更摘要：新增全屋项目、楼层、房间与生成任务/项表及 `HomeDesignProjectService` 所有权入口；创建项目时自动种子一层默认户型 JSON。
- 影响文件：`HomeDesignProject*.java`、`HomeDesignFloor*.java`、`HomeDesignRoom*.java`、`HomeDesignGeneration*.java`、`dto/home/*`、`HomeDesignProjectService.java`、`HomeDesignProjectServiceTest.java`、`docs/schema-mysql.sql`、`docs/migrate-incremental-columns.sql`、`docs/setup.md`
- 影响：非所有者读写返回 404；画布图元存 `layout_json`；生成任务表已就绪供后续后台出图使用。已有库需执行增量迁移。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignProjectServiceTest test` 通过。

### 2026-07-12 - 知识库菜单升级为库列表与文档管理

- 变更摘要：所有已登录用户可进入知识库；页面改为「库列表 → 文档管理」两级；私有库可创建、导入文本、删除；超级管理员仍可见并管理公共库。
- 影响文件：`frontend/src/router/index.js`、`frontend/src/layouts/ModuleLayout.vue`、`frontend/src/views/KnowledgeBaseView.vue`、`frontend/src/api/knowledgeBases.js`、`frontend/src/stores/knowledgeImport.js`、`KnowledgeBaseController.java`、`docs/setup.md`
- 影响：`/knowledge` 不再要求超级管理员；导入轮询走 `/api/knowledge-bases/{baseId}/…`；不触碰 `frontend/package-lock.json`。
- 验证：`cd frontend && npm run build` 通过；`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -DskipTests compile` 通过。

### 2026-07-12 - RAG 绑定公共库与用户私有库

- 变更摘要：新增 `/api/knowledge-bases`；导入任务绑定 `owner + baseId`；私有库写入 `uigpt_kb_private_{id}`；作图检索自动合并当前用户私有库与可选公共库，并忽略客户端自定义 Qdrant collection。
- 影响文件：`KnowledgeBaseController.java`、`RagService.java`、`KnowledgeImportJobService.java`、`KnowledgeImportAsyncRunner.java`、`KnowledgeDocumentService.java`、`NanoBananaPromptPlanner.java`、`RagServiceKnowledgeScopeTest.java`、`docs/setup.md`
- 影响：普通用户只能导入/管理自己的私有库；管理员继续用 `/api/admin/rag` 管理公共库；文本类导入限 PDF/Word/TXT/MD/CSV。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=RagServiceKnowledgeScopeTest,KnowledgeBaseServiceTest test` 通过。

### 2026-07-12 - 公共与私有知识库一级实体

- 变更摘要：新增 `knowledge_bases` 表与 `KnowledgeBaseService` 权限边界；文档归属 `knowledge_base_id`；迁移将旧文档挂到公共库。普通用户只能访问自己的私有库，公共库仍由超级管理员管理。
- 影响文件：`backend/src/main/java/top/uigpt/entity/KnowledgeBase.java`、`KnowledgeDocument.java`、`KnowledgeBaseService.java`、`KnowledgeDocumentService.java`、`KnowledgeBaseRepository.java`、`KnowledgeDocumentRepository.java`、`KnowledgeBaseCreateRequest.java`、`KnowledgeBaseSummary.java`、`backend/src/test/java/top/uigpt/service/KnowledgeBaseServiceTest.java`、`docs/schema-mysql.sql`、`docs/migrate-incremental-columns.sql`、`docs/setup.md`
- 影响：已有 `/api/admin/rag` 文档读写默认落在公共库；删除私有库前会先删 Qdrant points 再删 MySQL。客户端仍不接收自定义 Qdrant collection 名。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=KnowledgeBaseServiceTest test` 通过。

### 2026-07-12 - 图片工作台固定四槽生成基础

- 变更摘要：新增文生图和图片编辑的固定四槽候选生成入口；单路上游失败保留空槽，供后续按成功图片计费、持久化和展示。
- 影响文件：`backend/src/main/java/top/uigpt/imagestudio/orchestration/ImageStudioNanoBananaOrchestrator.java`、`backend/src/test/java/top/uigpt/imagestudio/orchestration/ImageStudioNanoBananaOrchestratorTest.java`、`docs/setup.md`
- 影响：`text-to-image-pair` 与 `edit-pair` 已固定四图，并在 Prompt/模型调用前预扣四张积分；失败槽按张退款。图片工作台首轮已展示四图候选，点击候选后将其设为后续编辑基图。
- 验证：`cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=ImageStudioNanoBananaOrchestratorTest test` 通过。

### 2026-07-12 - 本地后端固定使用 JDK 17

- 变更摘要：`backend/start-dev.sh` 仅在自身进程内选择 JDK 17，避免 Java 25 下 Lombok 编译失败。
- 影响文件：`backend/start-dev.sh`、`backend/test-start-dev.sh`、`docs/setup.md`
- 影响：本地后端启动不再依赖系统默认 Java 版本；可用 `UIGPT_JDK17_HOME` 覆盖标准 Ubuntu 路径。
- 验证：`cd backend && ./test-start-dev.sh && bash -n start-dev.sh` 通过。
