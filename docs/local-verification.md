# UIGPT 本地部署验收

2026-11-24 在 `local` 完成验证。CLI 与服务端均为 Miren v0.18.0，commit 为 `09d02652fefb892afc8cd7954bbac03bfd9bddb8`。发布目标为前端 `hJK`、后端 `3XN`。两个 App 的 web 服务均固定为 1 个运行实例。后端最后一次发布的改动仅涉及上传忽略规则，发布记录为 `3XN`，服务复用了标为 `xQo` 的运行 sandbox。实际 HTTP、数据库和缓存结果如下。[v0.18.0 发布记录](https://github.com/mirendev/runtime/releases/tag/v0.18.0) · [实例池复用实现](https://github.com/mirendev/runtime/blob/v0.18.0/controllers/deployment/launcher.go)

## 实际执行结果

| 检查 | 结果 |
| --- | --- |
| 后端构建 | OpenJDK 17，`mvn -o -B -ntp -f backend/pom.xml package` 成功。JUnit 共 31 项，失败、错误、跳过均为 0 |
| 前端构建 | Node 22.23.1，Vite 8.0.11，`cd frontend && npm run build` 成功。两端 `miren deploy -C local -d <目录> --analyze` 均识别各自原 Dockerfile，随后均在 local 发布成功 |
| 代理与浏览器 | 本机 Chrome 经前端 HTTPS 入口验证 1440、390、320px 的访客与登录态。聊天、图片示例与参数面板、视频模式、管理、知识库、全屋设计项目对话框、提示词、技能筛选、作品与站内信通过。管理页直接打开可回跳登录，认证后整页刷新仍可用。未观察到 JS 异常、失败的静态资源请求或整页横向溢出 |
| 默认账号与权限 | 错误密码 401，`admin` / `admin123` 登录 200，读取个人资料及管理员用户列表 200，数据库 `privilege=2`。显式退出只发出一次请求，响应 200，页面回到登录页。重用刚退出的 JWT 返回 401 |
| MySQL 与持久化 | Miren MySQL shared 8.4.10，17 张业务表，1 条模型种子、1 个公共知识库。重新发布后，初始化脚本确认基线存在并跳过建表和业务种子，保留默认用户。单独在隔离的 MySQL 8.4.11 验证空库建表、重复执行、同名普通用户、已改密或禁用账号、其他已有账号及不完整基线保护 |
| Redis / Redisson | Valkey small 8.1.12。匿名 PING 返回 NOAUTH，使用 Addon 注入凭据返回 PONG。后端 Redisson 日志确认连接池初始化，真实登录限流与注销令牌失效生效 |
| SSE | 经校验证书的 `https://localhost/api/chat/stream` 请求真实上游。最终请求 HTTP 200，先后收到 51 个 delta，第一个约 11.69 秒、最后一个约 12.08 秒，12.14 秒收到 done，0 个错误，无内容压缩。这是一次实测延迟 |
| 前端交互回归 | Chrome 以本地接口响应验证聊天草稿、输入法、附件增删、模型/推理、会话切换、注册表单、协议弹窗、密码找回、视频 JSON 与 multipart 提交、720×1280 起始帧裁切、优化参数、停止等待和重试。9 组认证场景覆盖 401、旧令牌响应和退出断网 |
| 构建上传范围 | 检查两套 App 的忽略规则、Git 上传候选文件、57 个前端构建文件和后端 JAR 的 272 个应用文件。对本机配置中的凭据值和私钥标记扫描均为零匹配。部署使用最小化环境，前端只接收 Nginx 上游配置，Miren Secret 及 Addon 按各自应用绑定 |
| Compose | 仓库根与 `docker/` 下两份 Compose 均通过 `docker compose -f <清单> config --no-env-resolution -q`；Nginx 镜像使用 Compose 默认参数可渲染 `http://uigpt-backend:8088`。现有 Compose 实例未重启 |
| 资源样本 | `miren sandbox top -C local --system` 的一分钟样本合计约 876 MB，包括前端约 14 MB、后端约 472 MB、MySQL 约 386 MB、Valkey 约 4 MB。MySQL 缓冲池 128 MiB，Java 堆上限 448 MiB、直接内存上限 128 MiB。样本仅覆盖四个 sandbox，宿主、控制面和构建峰值另计 |

RAG 在 Miren 部署中关闭。真实付费图像、视频生成、COS 写入、Qdrant 向量检索及腾讯云压测未执行。已验证的真实模型调用为文本 SSE。腾讯云未部署，已有应用、数据库、Addon 和持久化存储均保留。

## 修改文件

以下清单以任务开始时的本地工作区为基准。`frontend/package-lock.json` 已有未提交改动，此次适配保留原状。只移除了 `miren init` 留在仓库根的冗余本地清单，部署入口在两个 App 目录中。

### 新增

- `backend/.miren/app.toml`
- `backend/src/main/resources/META-INF/spring.factories`
- `backend/src/main/resources/application-miren.yml`
- `backend/src/test/java/top/uigpt/config/MirenConfigurationTest.java`
- `docker/miren-init-db.py`
- `docs/local-verification.md`
- `docs/miren.md`
- `frontend/.miren/app.toml`
- `frontend/nginx/15-uigpt-upstream.envsh`
- `frontend/src/assets/paper-study.webp`
- `frontend/src/components/WorkspaceIcon.vue`
- `frontend/src/components/login/AuthLayout.vue`
- `frontend/src/components/login/auth-layout.css`
- `frontend/src/styles/library.css`

### 修改

- `.gitignore`
- `README.md`
- `backend/.dockerignore`
- `backend/.gitignore`
- `backend/Dockerfile`
- `backend/src/main/java/top/uigpt/config/DotEnvEnvironmentPostProcessor.java`
- `backend/src/main/java/top/uigpt/config/RagStartupDiagnostics.java`
- `docs/setup.md`
- `docs/多模态对话.png`
- `docs/登录.png`
- `frontend/.dockerignore`
- `frontend/.gitignore`
- `frontend/Dockerfile`
- `frontend/README.md`
- `frontend/index.html`
- `frontend/nginx/default.conf.template`
- `frontend/public/favicon.svg`
- `frontend/src/api/auth.js`
- `frontend/src/api/chat.js`
- `frontend/src/api/http.js`
- `frontend/src/components/chat/ChatComposerDock.vue`
- `frontend/src/components/chat/ChatDockSwitch.vue`
- `frontend/src/components/chat/ChatEmptyState.vue`
- `frontend/src/components/chat/ChatFastFreeformModelSelect.vue`
- `frontend/src/components/chat/ChatSessionTimeline.vue`
- `frontend/src/components/home-design/HomeDesignInspector.vue`
- `frontend/src/components/home-design/HomeFloorPlanCanvas.vue`
- `frontend/src/components/home-design/HomeGenerationResults.vue`
- `frontend/src/components/image-studio/StudioDockSelect.vue`
- `frontend/src/components/legal/LegalGlassModal.vue`
- `frontend/src/components/site-mail/SiteMailComposeModal.vue`
- `frontend/src/components/skill-plaza/SkillCard.vue`
- `frontend/src/layouts/ModuleLayout.vue`
- `frontend/src/main.js`
- `frontend/src/stores/auth.js`
- `frontend/src/style.css`
- `frontend/src/utils/chatVisionPayload.js`
- `frontend/src/views/AdminSiteMailView.vue`
- `frontend/src/views/ChatView.vue`
- `frontend/src/views/ForgotPasswordView.vue`
- `frontend/src/views/HistoryView.vue`
- `frontend/src/views/HomeDesignView.vue`
- `frontend/src/views/ImageGenView.vue`
- `frontend/src/views/KnowledgeBaseView.vue`
- `frontend/src/views/LoginView.vue`
- `frontend/src/views/MyWorksView.vue`
- `frontend/src/views/PromptsView.vue`
- `frontend/src/views/RegisterView.vue`
- `frontend/src/views/SkillPlaza.vue`
- `frontend/src/views/StudioWorksLibraryView.vue`
- `frontend/src/views/UserAdminView.vue`
- `frontend/src/views/VideoGenView.vue`

### 移除

- `backend/src/main/resources/META-INF/spring/org.springframework.boot.env.EnvironmentPostProcessor.imports`
- `frontend/public/icons.svg`
- `frontend/src/assets/hero.png`
- `frontend/src/assets/vite.svg`
- `frontend/src/assets/vue.svg`
- `frontend/src/components/chat/ChatAspectRatioSelect.vue`
- `frontend/src/components/chat/ChatFreeformParamsPanel.vue`
- `frontend/src/components/chat/ChatMockupParamsPanel.vue`
- `frontend/src/components/chat/ChatPaletteParamsPanel.vue`
- `frontend/src/components/chat/ChatRetouchModeSelect.vue`
- `frontend/src/components/chat/ChatSessionGallery.vue`
- `frontend/src/components/chat/ChatSidebar.vue`
- `frontend/src/components/chat/ChatSkillStrip.vue`
- `frontend/src/components/chat/ChatUniversalParamsBar.vue`
- `frontend/src/components/chat/ChatWireframeParamsPanel.vue`
- `frontend/src/components/chat/GlassSelect.vue`
- `frontend/src/components/chat/SkillSwitchConfirmModal.vue`
- `frontend/src/components/login/AnimatedCharacters.vue`
- `frontend/src/components/login/EyeBall.vue`
- `frontend/src/components/login/Pupil.vue`
- `frontend/src/composables/useTheme.js`
- `frontend/src/constants/chatSkills.js`
- `frontend/src/constants/freeformSkillConfig.js`
- `frontend/src/constants/mockupSkillConfig.js`
- `frontend/src/constants/paletteSkillConfig.js`
- `frontend/src/constants/retouchSkillConfig.js`
- `frontend/src/constants/universalGenParams.js`
- `frontend/src/constants/wireframeSkillConfig.js`
- `frontend/src/styles/skill-params.css`
- `frontend/src/views/ModulePlaceholderView.vue`

移除的前端文件覆盖无入口的占位页、旧聊天侧栏、旧图库、旧参数面板、模板资源及固定深色主题初始化。新版认证页取代原角色动画。视频页中的占位模式、模拟配额以及未接入接口的控件随页面重构移除。
