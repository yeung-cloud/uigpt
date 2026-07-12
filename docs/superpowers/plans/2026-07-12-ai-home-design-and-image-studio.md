# AI 全屋设计与图片工作台改造实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将图片工作台升级为“四图首轮候选 + 选图后的单图严格保真编辑”，并新增 AI 全屋设计、用户私有知识库和深色专业创作界面。

**Architecture:** 保持 Spring MVC + JPA + MySQL + Qdrant + COS 的既有技术路线。全屋户型以项目、楼层、房间和 JSON 画布图元持久化；生成任务及其单项持久化，后台逐项调用现有 Nano Banana。前端使用原生 SVG 实现二维网格和交互，不引入画布/3D/UI 依赖。

**Tech Stack:** Java 17、Spring Boot 3.3、Spring Data JPA、MySQL、Qdrant、腾讯云 COS、Vue 3、Pinia、Vue Router、Vite。

## 全局约束

- 后端编译和测试必须通过 `backend/start-dev.sh` 指定的 JDK 17；不得改动用户的全局 Java 环境。
- 不新增前端或后端依赖；二维户型编辑使用 SVG 和浏览器原生 Pointer Events。
- 生成图片只能在积分预扣成功后调用上游；按图片项退款，不允许先出图后扣费。
- 保留聊天上传图片与视觉理解能力；全屋 Agent 不发送画布截图，也不调用视觉识图模型。
- 普通用户只可访问自己的私有知识库；不得暴露或接受任意 Qdrant collection 名称。
- 图片编辑必须基于用户明确选中的一张原图，并在 Prompt 中约束“只改明确部分”。
- 每个代码任务同步更新中文项目文档的变更记录；不触碰已有的 `frontend/package-lock.json` 改动。

---

## 文件结构与职责

| 路径 | 职责 |
|---|---|
| `backend/src/main/java/top/uigpt/controller/ImageStudioController.java` | 四图首轮、单图编辑、积分预扣与退款的 HTTP 编排。 |
| `backend/src/main/java/top/uigpt/service/PointsService.java` | 复用现有带悲观锁的扣分/退款方法。 |
| `backend/src/main/java/top/uigpt/service/ApiYiImageService.java` | Nano Banana 图像调用、严格保真 Prompt 约束、真实 MIME 解析。 |
| `backend/src/main/java/top/uigpt/service/RagService.java` | 公共库开关与当前用户全部私有库的受控检索。 |
| `backend/src/main/java/top/uigpt/entity/HomeDesign*.java` | 全屋项目、楼层、房间、生成任务和结果的持久化模型。 |
| `backend/src/main/java/top/uigpt/service/HomeDesign*.java` | 全屋项目、纯文本 Agent、后台生成、下载和权限校验。 |
| `backend/src/main/java/top/uigpt/controller/HomeDesignController.java` | `/api/home-design/*` 的认证 API。 |
| `backend/src/main/java/top/uigpt/entity/KnowledgeBase.java` | 公共/私有知识库一级实体。 |
| `backend/src/main/java/top/uigpt/controller/KnowledgeBaseController.java` | 普通用户的私有知识库与文档 API。 |
| `frontend/src/views/ImageGenView.vue` | 四图候选选择、当前编辑基图和单图严格保真编辑。 |
| `frontend/src/views/HomeDesignView.vue` | 全屋工作台步骤流、项目状态和三栏布局。 |
| `frontend/src/components/home-design/HomeFloorPlanCanvas.vue` | SVG 网格、楼层、墙体、房间、家具图元和选中交互。 |
| `frontend/src/views/KnowledgeBaseView.vue` | 知识库列表、进入单库、文档与异步导入状态。 |
| `frontend/src/router/index.js`、`frontend/src/layouts/ModuleLayout.vue` | 新菜单与受登录保护的路由。 |
| `docs/schema-mysql.sql`、`docs/migrate-incremental-columns.sql` | 新表、索引和旧公共库迁移。 |

## Task 1: 固化图片生成的预扣积分与四图结果契约

**Files:**

- Modify: `backend/src/main/java/top/uigpt/controller/ImageStudioController.java:67-205`
- Modify: `backend/src/main/java/top/uigpt/imagestudio/orchestration/ImageStudioNanoBananaOrchestrator.java:83-129`
- Modify: `backend/src/main/java/top/uigpt/dto/ImageStudioTextRequest.java`
- Modify: `backend/src/main/java/top/uigpt/dto/ImageStudioEditRequest.java`
- Create: `backend/src/test/java/top/uigpt/imagestudio/orchestration/ImageStudioNanoBananaOrchestratorTest.java`
- Modify: `docs/setup.md`

**Interfaces:**

- Produces: `List<byte[]> generateFourTextCandidates(String prompt, String aspectRatio, String imageSize)`。
- Produces: `List<byte[]> generateFourEditCandidates(String prompt, List<NanoBananaInlineImage> images, String aspectRatio, String imageSize)`。
- Consumes: `PointsService.assertAndDeduct(long userId, int amount, String reason)` 和 `PointsService.refund(long userId, int amount, String reason)`。

- [ ] **Step 1: 写失败测试，固定候选数为四且保留部分成功项**

```java
@Test
void generateFourTextCandidatesKeepsFourSlotsWhenOneCallFails() {
    // mock 四次执行：成功、失败、成功、成功
    List<byte[]> result = orchestrator.generateFourTextCandidates("p", "1:1", "2K");
    assertThat(result).hasSize(4);
    assertThat(result.get(1)).isNull();
}
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=ImageStudioNanoBananaOrchestratorTest test`

Expected: FAIL，方法尚不存在。

- [ ] **Step 3: 最小实现固定四项并删除客户端候选数语义**

```java
public static final int INITIAL_CANDIDATE_COUNT = 4;

public List<byte[]> generateFourTextCandidates(String prompt, String aspect, String size) {
    return parallelTextToImage(prompt, aspect, size, INITIAL_CANDIDATE_COUNT);
}
```

将 DTO 的 `candidateCount` 标记为移除字段，Controller 不再读取它；`text-to-image-pair` 和 `edit-pair` 成为首轮四图端点，单图端点只用于严格保真编辑。

- [ ] **Step 4: 在所有上游调用之前预扣积分并按失败槽退款**

```java
int total = cost * INITIAL_CANDIDATE_COUNT;
pointsService.assertAndDeduct(user.getId(), total, "image_studio_initial_four");
List<byte[]> raw = orchestrator.generateFourTextCandidates(...);
int failed = (int) raw.stream().filter(bytes -> bytes == null || bytes.length == 0).count();
if (failed > 0) pointsService.refund(user.getId(), cost * failed, "image_studio_initial_four_failed");
```

持久化失败的成功槽也必须追加对应退款；全部失败返回 502 前退款四张。单图严格保真路径只预扣/退款一张。

- [ ] **Step 5: 运行测试与编译**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn test`

Expected: PASS。

- [ ] **Step 6: 更新中文文档并提交**

更新 `docs/setup.md` 的图片积分说明和变更记录，随后：

```bash
git add backend/src/main/java/top/uigpt/controller/ImageStudioController.java \
  backend/src/main/java/top/uigpt/imagestudio/orchestration/ImageStudioNanoBananaOrchestrator.java \
  backend/src/main/java/top/uigpt/dto/ImageStudioTextRequest.java \
  backend/src/main/java/top/uigpt/dto/ImageStudioEditRequest.java \
  backend/src/test/java/top/uigpt/imagestudio/orchestration/ImageStudioNanoBananaOrchestratorTest.java docs/setup.md
git commit -m "feat: make initial image generation four candidates"
```

## Task 2: 实施严格保真单图编辑与真实图片 MIME

**Files:**

- Modify: `backend/src/main/java/top/uigpt/service/ApiYiImageService.java:985-1157`
- Modify: `backend/src/main/java/top/uigpt/controller/ImageStudioController.java:271-347`
- Modify: `backend/src/main/java/top/uigpt/dto/ImageStudioGenerateResponse.java`
- Create: `backend/src/test/java/top/uigpt/service/ApiYiImageServiceTest.java`
- Modify: `docs/setup.md`

**Interfaces:**

- Produces: `record GeneratedImage(byte[] bytes, String mimeType) {}`。
- Produces: `String strictFidelityPrompt(String userInstruction)`，其中固定约束不允许模型修改未提及内容。

- [ ] **Step 1: 写失败测试，校验响应 MIME 不会被硬编码成 PNG**

```java
@Test
void parsesInlineDataMimeTypeFromGeminiResponse() {
    GeneratedImage image = service.parseGeminiImage("{...inlineData mimeType image/jpeg...}");
    assertThat(image.mimeType()).isEqualTo("image/jpeg");
}
```

- [ ] **Step 2: 将 Gemini 解析结果升级为字节加 MIME**

```java
private GeneratedImage parseGeminiImage(String rawJson) {
    JsonNode inline = ...;
    return new GeneratedImage(
        decodeDataUrlOrBase64(inline.path("data").asText()),
        normalizeImageMime(inline.path("mimeType").asText("image/png")));
}
```

Controller 与 COS 持久化使用该 MIME 推导扩展名和响应字段，不再传入常量 `"image/png"`。

- [ ] **Step 3: 在单图编辑请求统一附加严格保真约束**

```java
private static final String STRICT_FIDELITY = """
Use the supplied image as the sole reference. Change only the explicitly requested detail.
Keep the composition, camera angle, room structure, object placement, style, lighting,
identity, and every unmentioned region unchanged. Do not add, remove, or redesign anything else.
""";
```

仅在 `strictFidelity=true` 的单图编辑请求附加该规则；首轮候选不附加。后端仍只接收一张基图，拒绝严格保真请求中的多参考图。

- [ ] **Step 4: 运行目标测试**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=ApiYiImageServiceTest test`

Expected: PASS。

- [ ] **Step 5: 更新中文文档并提交**

```bash
git add backend/src/main/java/top/uigpt/service/ApiYiImageService.java \
  backend/src/main/java/top/uigpt/controller/ImageStudioController.java \
  backend/src/main/java/top/uigpt/dto/ImageStudioGenerateResponse.java \
  backend/src/test/java/top/uigpt/service/ApiYiImageServiceTest.java docs/setup.md
git commit -m "feat: add strict fidelity image editing"
```

## Task 3: 改造普通图片工作台为候选选择流

**Files:**

- Modify: `frontend/src/api/imageStudio.js`
- Modify: `frontend/src/views/ImageGenView.vue:1220-1435`
- Modify: `frontend/src/components/image-studio/ImageSessionSidebar.vue`
- Create: `frontend/src/components/image-studio/ImageCandidateGrid.vue`
- Modify: `docs/setup.md`

**Interfaces:**

- `ImageCandidateGrid` props: `items`, `selectedId`, `loading`; emits `select(id)`、`regenerate()`。
- API: `nanoBananaInitialText(payload)`、`nanoBananaInitialEdit(payload)` 返回四槽结果；`nanoBananaStrictEdit(payload)` 返回单图。

- [ ] **Step 1: 先将 API 客户端改为显式三类调用**

```js
export const nanoBananaInitialText = (payload, config = {}) =>
  http.post('/image-studio/nano-banana/text-to-image-pair', payload, config)
export const nanoBananaInitialEdit = (payload, config = {}) =>
  http.post('/image-studio/nano-banana/edit-pair', payload, config)
export const nanoBananaStrictEdit = (payload, config = {}) =>
  http.post('/image-studio/nano-banana/edit', { ...payload, strictFidelity: true }, config)
```

- [ ] **Step 2: 实现候选四宫格和编辑基图状态**

```js
const selectedCandidate = ref(null)
function chooseCandidate(candidate) {
  selectedCandidate.value = candidate
  resultUrl.value = candidate.url
  serverImageId.value = candidate.serverImageId
}
```

首轮显示四张结果和每张状态；再次首轮生成替换当前候选组但不删除会话历史。选中后在输入框上方显示“正在严格保真编辑此图”。

- [ ] **Step 3: 让后续提交只走单图严格保真接口**

在 `runGeneration()` 中：有 `selectedCandidate` 时调用 `nanoBananaStrictEdit` 并只传入它的 inline data；没有选中图时调用首轮四图接口。移除“以最后图片自动作为基图”的隐式行为，避免用户误改错误图片。

- [ ] **Step 4: 前端构建验证**

Run: `cd frontend && npm run build`

Expected: Vite build 成功。

- [ ] **Step 5: 更新中文文档并提交**

```bash
git add frontend/src/api/imageStudio.js frontend/src/views/ImageGenView.vue \
  frontend/src/components/image-studio/ImageSessionSidebar.vue \
  frontend/src/components/image-studio/ImageCandidateGrid.vue docs/setup.md
git commit -m "feat: add image candidate selection workflow"
```

## Task 4: 为公共与私有知识库建立一级库和权限边界

**Files:**

- Create: `backend/src/main/java/top/uigpt/entity/KnowledgeBase.java`
- Create: `backend/src/main/java/top/uigpt/repository/KnowledgeBaseRepository.java`
- Modify: `backend/src/main/java/top/uigpt/entity/KnowledgeDocument.java`
- Modify: `backend/src/main/java/top/uigpt/repository/KnowledgeDocumentRepository.java`
- Modify: `backend/src/main/java/top/uigpt/service/KnowledgeDocumentService.java`
- Create: `backend/src/main/java/top/uigpt/service/KnowledgeBaseService.java`
- Modify: `docs/schema-mysql.sql`
- Modify: `docs/migrate-incremental-columns.sql`
- Create: `backend/src/test/java/top/uigpt/service/KnowledgeBaseServiceTest.java`

**Interfaces:**

```java
public record KnowledgeBaseCreateRequest(@NotBlank @Size(max = 128) String name,
                                         @Size(max = 1000) String description) {}
public record KnowledgeBaseSummary(Long id, String name, String description, boolean publicBase) {}
```

- [ ] **Step 1: 写失败测试，确认用户不能读取其他用户的私有库**

```java
@Test
void getPrivateBaseRejectsAnotherOwner() {
    assertThatThrownBy(() -> service.requireOwnedBase("alice", bobBaseId))
        .isInstanceOf(ResponseStatusException.class);
}
```

- [ ] **Step 2: 增加最小数据库模型与可重复迁移**

创建 `knowledge_bases(id,user_id,name,description,is_public,created_at,updated_at)`；为 `knowledge_documents` 增加非空 `knowledge_base_id`。迁移创建一条 `is_public=1` 的公共库，并将旧文档归属到它。为 `(user_id, name)` 和 `knowledge_documents(knowledge_base_id, created_at)` 建索引。

- [ ] **Step 3: 以库所有者为中心改造文档服务**

```java
KnowledgeBase requireReadableBase(String username, long baseId);
KnowledgeBase requireWritableBase(String username, long baseId);
Page<RagDocumentListItemResponse> listDocuments(String username, long baseId, Pageable pageable);
```

管理员只能管理公共库；普通用户只能创建、查看和删除自己的私有库及文档。删除库前先删除其 Qdrant points，再删除 MySQL 文档和库。

- [ ] **Step 4: 验证测试与迁移 SQL**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=KnowledgeBaseServiceTest test`

Expected: PASS。

- [ ] **Step 5: 更新中文数据库文档并提交**

```bash
git add backend/src/main/java/top/uigpt/entity backend/src/main/java/top/uigpt/repository \
  backend/src/main/java/top/uigpt/service/KnowledgeBaseService.java \
  backend/src/main/java/top/uigpt/service/KnowledgeDocumentService.java \
  backend/src/test/java/top/uigpt/service/KnowledgeBaseServiceTest.java \
  docs/schema-mysql.sql docs/migrate-incremental-columns.sql docs/setup.md
git commit -m "feat: add private knowledge bases"
```

## Task 5: 将异步文档导入和 RAG 检索绑定到用户知识库

**Files:**

- Modify: `backend/src/main/java/top/uigpt/controller/RagAdminController.java`
- Create: `backend/src/main/java/top/uigpt/controller/KnowledgeBaseController.java`
- Modify: `backend/src/main/java/top/uigpt/service/KnowledgeImportJobService.java`
- Modify: `backend/src/main/java/top/uigpt/service/KnowledgeImportAsyncRunner.java`
- Modify: `backend/src/main/java/top/uigpt/service/RagService.java`
- Create: `backend/src/test/java/top/uigpt/service/RagServiceKnowledgeScopeTest.java`

**Interfaces:**

```java
@RequestMapping("/api/knowledge-bases")
POST /api/knowledge-bases
GET  /api/knowledge-bases
POST /api/knowledge-bases/{baseId}/documents/import
GET  /api/knowledge-bases/{baseId}/import-tasks/{taskId}
```

- [ ] **Step 1: 写失败测试，确认检索不会接收客户端 collection 名称**

```java
@Test
void privateSearchUsesOnlyOwnedBaseCollections() {
    List<String> collections = ragService.collectionsForImage("alice", true);
    assertThat(collections).containsExactly("uigpt_kb_private_12", "uigpt_kb_public");
}
```

- [ ] **Step 2: 将导入任务携带 owner 和 baseId**

```java
public RagImportTaskAcceptedResponse submit(String username, long baseId, MultipartFile[] files);
@Async
public CompletableFuture<Integer> importFilesAsync(long baseId, MultipartFile[] files);
```

任务查询必须验证任务归属。复用现有文件提取器，只允许 PDF、DOC/DOCX、TXT、MD、CSV 文本路径；不接收图片资料。

- [ ] **Step 3: 用受控 collection 计算私有库检索范围**

```java
public String retrieveKnowledgeBlockForImage(String username, boolean usePublic, String query) {
    List<String> collections = ownedPrivateCollections(username);
    if (usePublic) collections.add(publicCollection());
    return searchAndBuildContext(collections, query);
}
```

删除 `ragCollectionOverride` 在普通用户图片请求中的输入路径；全屋设计自动传入当前用户，公共库由布尔开关决定。

- [ ] **Step 4: 运行目标测试**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$JAVA_HOME/bin:$PATH mvn -Dtest=RagServiceKnowledgeScopeTest test`

Expected: PASS。

- [ ] **Step 5: 更新接口文档并提交**

```bash
git add backend/src/main/java/top/uigpt/controller backend/src/main/java/top/uigpt/service \
  backend/src/test/java/top/uigpt/service/RagServiceKnowledgeScopeTest.java docs/setup.md
git commit -m "feat: scope RAG to public and private knowledge bases"
```

## Task 6: 改造知识库菜单为库列表和文档管理

**Files:**

- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/layouts/ModuleLayout.vue`
- Modify: `frontend/src/views/KnowledgeBaseView.vue`
- Create: `frontend/src/api/knowledgeBases.js`
- Modify: `frontend/src/stores/knowledgeImport.js`

**Interfaces:**

```js
export const listKnowledgeBases = () => http.get('/knowledge-bases')
export const createKnowledgeBase = (body) => http.post('/knowledge-bases', body)
export const importKnowledgeDocuments = (baseId, files) => http.post(`/knowledge-bases/${baseId}/documents/import`, files)
```

- [ ] **Step 1: 解除知识库路由的超级管理员限制**

将 `/knowledge` 改为 `requiresAuth: true`，让所有已登录用户看到菜单。管理员视图额外显示公共库管理入口；普通用户只显示自己的库。

- [ ] **Step 2: 将现有单文档列表改为两级状态**

```js
const activeBaseId = ref(null)
const bases = ref([])
const importTaskByBase = reactive({})
```

未选库时渲染知识库卡片和创建按钮；选库后渲染文档列表、上传、轮询任务状态、返回库列表和删除私有库。保持现有删除确认的键盘可访问性。

- [ ] **Step 3: 前端构建验证**

Run: `cd frontend && npm run build`

Expected: PASS。

- [ ] **Step 4: 更新中文文档并提交**

```bash
git add frontend/src/router/index.js frontend/src/layouts/ModuleLayout.vue \
  frontend/src/views/KnowledgeBaseView.vue frontend/src/api/knowledgeBases.js \
  frontend/src/stores/knowledgeImport.js docs/setup.md
git commit -m "feat: expose user knowledge base management"
```

## Task 7: 创建全屋项目、楼层、房间与生成任务数据模型

**Files:**

- Create: `backend/src/main/java/top/uigpt/entity/HomeDesignProject.java`
- Create: `backend/src/main/java/top/uigpt/entity/HomeDesignFloor.java`
- Create: `backend/src/main/java/top/uigpt/entity/HomeDesignRoom.java`
- Create: `backend/src/main/java/top/uigpt/entity/HomeDesignGenerationJob.java`
- Create: `backend/src/main/java/top/uigpt/entity/HomeDesignGenerationItem.java`
- Create: `backend/src/main/java/top/uigpt/repository/HomeDesign*Repository.java`
- Create: `backend/src/main/java/top/uigpt/dto/home/*.java`
- Modify: `docs/schema-mysql.sql`
- Modify: `docs/migrate-incremental-columns.sql`
- Create: `backend/src/test/java/top/uigpt/service/HomeDesignProjectServiceTest.java`

**Interfaces:**

```java
record HomeDesignProjectPatch(String projectName, JsonNode houseInfo, JsonNode globalConfig, boolean usePublicKnowledge) {}
record HomeDesignFloorPatch(String name, BigDecimal ceilingHeight, JsonNode layout) {}
record HomeDesignRoomPatch(String name, String roomType, JsonNode config, String specialRequirements) {}
```

- [ ] **Step 1: 写失败测试，确认项目所有权和自动保存更新**

```java
@Test
void patchProjectUpdatesOnlyTheOwnersDraft() {
    service.patchProject("alice", projectId, patch);
    assertThat(projectRepository.findById(projectId).orElseThrow().getUpdatedAt()).isAfter(before);
}
```

- [ ] **Step 2: 建立最小持久化模型**

- `home_design_projects`：`user_id`、`name`、`house_info_json`、`global_config_json`、`use_public_knowledge`、时间戳。
- `home_design_floors`：项目、顺序、名称、层高、`layout_json`。
- `home_design_rooms`：项目、楼层、名称、类型、`polygon_json`、`config_json`、特殊要求、当前图片 ID。
- `home_design_generation_jobs`：项目、用户、状态、取消标记、请求参数、时间戳。
- `home_design_generation_items`：任务、可空房间、`BIRDS_EYE`/`ROOM` 类型、状态、积分、错误、对象键、MIME、当前采用标记。

所有可编辑画布图元放在 `layout_json`，避免为墙、门窗和每个二维图元建立预期之外的表结构；房间仍单独建表，便于选房、历史和权限查询。

- [ ] **Step 3: 编写项目服务的所有权入口**

```java
HomeDesignProject requireProject(String username, long projectId);
HomeDesignProject createProject(String username, String name);
HomeDesignProjectDetail patchProject(String username, long projectId, HomeDesignProjectPatch patch);
```

所有读取、写入、楼层和房间操作首先调用 `requireProject`，不存在或非所有者均返回 404。

- [ ] **Step 4: 运行目标测试**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignProjectServiceTest test`

Expected: PASS。

- [ ] **Step 5: 更新数据库文档并提交**

```bash
git add backend/src/main/java/top/uigpt/entity backend/src/main/java/top/uigpt/repository \
  backend/src/main/java/top/uigpt/dto/home backend/src/test/java/top/uigpt/service/HomeDesignProjectServiceTest.java \
  docs/schema-mysql.sql docs/migrate-incremental-columns.sql docs/setup.md
git commit -m "feat: persist home design projects"
```

## Task 8: 实现无视觉模型的全屋 Agent 与可确认布局补全

**Files:**

- Create: `backend/src/main/java/top/uigpt/service/HomeDesignAgentService.java`
- Create: `backend/src/main/java/top/uigpt/service/HomeDesignPromptBuilder.java`
- Create: `backend/src/main/java/top/uigpt/controller/HomeDesignController.java`
- Create: `backend/src/test/java/top/uigpt/service/HomeDesignPromptBuilderTest.java`
- Modify: `backend/src/main/java/top/uigpt/service/ApiYiImageService.java`

**Interfaces:**

```java
record HomeLayoutProposal(JsonNode explanation, JsonNode layoutPatch) {}
HomeLayoutProposal proposeLayout(String username, long projectId);
HomeDesignProjectDetail applyLayoutProposal(String username, long projectId, JsonNode layoutPatch);
```

- [ ] **Step 1: 写失败测试，禁止 Agent 请求包含图片 URL 或 Base64**

```java
@Test
void layoutPromptContainsOnlyStructuredProjectData() {
    String prompt = builder.buildLayoutPrompt(project);
    assertThat(prompt).doesNotContain("data:image").doesNotContain("https://");
    assertThat(prompt).contains("rooms", "walls", "lockedFurniture");
}
```

- [ ] **Step 2: 构建严格 JSON 的纯文本 Agent Prompt**

Prompt 输入只含房屋信息、楼层 `layout_json`、房间配置、锁定家具、用户要求和受控知识库文本。输出 JSON 只允许 `doors`、`windows`、`stairs`、`furniture`、`roomConfigPatch` 与 `explanation`；明确禁止修改墙体和房间 polygon。

- [ ] **Step 3: 先返回提案，再显式应用**

```java
@PostMapping("/projects/{projectId}/layout-proposals")
HomeLayoutProposal propose(@PathVariable long projectId) { ... }

@PostMapping("/projects/{projectId}/layout-proposals/apply")
HomeDesignProjectDetail apply(@PathVariable long projectId, @RequestBody JsonNode patch) { ... }
```

服务端应用前校验 patch 没有 `walls` 或 `rooms` 写入路径，且所有新增家具都属于已有房间。

- [ ] **Step 4: 运行目标测试**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignPromptBuilderTest test`

Expected: PASS。

- [ ] **Step 5: 更新中文文档并提交**

```bash
git add backend/src/main/java/top/uigpt/service/HomeDesignAgentService.java \
  backend/src/main/java/top/uigpt/service/HomeDesignPromptBuilder.java \
  backend/src/main/java/top/uigpt/controller/HomeDesignController.java \
  backend/src/test/java/top/uigpt/service/HomeDesignPromptBuilderTest.java docs/setup.md
git commit -m "feat: add text-only home design agent"
```

## Task 9: 实现可取消的按房间后台生成与逐项积分结算

**Files:**

- Modify: `backend/src/main/java/top/uigpt/config/AsyncConfig.java`
- Create: `backend/src/main/java/top/uigpt/service/HomeDesignGenerationService.java`
- Create: `backend/src/main/java/top/uigpt/service/HomeDesignGenerationRunner.java`
- Modify: `backend/src/main/java/top/uigpt/controller/HomeDesignController.java`
- Create: `backend/src/test/java/top/uigpt/service/HomeDesignGenerationServiceTest.java`
- Modify: `docs/setup.md`

**Interfaces:**

```java
record HomeGenerationRequest(List<Long> roomIds, boolean includeBirdsEye, String birdsEyeView) {}
HomeDesignGenerationJobDto submitGeneration(String username, long projectId, HomeGenerationRequest request);
HomeDesignGenerationJobDto cancelGeneration(String username, long projectId, long jobId);
```

- [ ] **Step 1: 写失败测试，预扣数量等于任务项数**

```java
@Test
void submitDeductsOneImageCostForEveryRequestedItem() {
    service.submitGeneration("alice", projectId, new HomeGenerationRequest(List.of(1L, 2L), true, "DOLLHOUSE"));
    verify(pointsService).assertAndDeduct(userId, cost * 3, "home_design_generation");
}
```

- [ ] **Step 2: 创建任务和项后立即预扣总积分**

任务项等于去重后的合法房间 ID，外加可选单个鸟瞰项；必须全部属于项目。预扣成功后才提交后台执行器。取消前未开始项立即标记 `CANCELLED` 并按项退款。

- [ ] **Step 3: 后台逐项生成、落 COS、更新当前/历史状态**

```java
if (job.isCancelRequested()) {
    cancelAndRefund(item);
    return;
}
GeneratedImage image = imageToolExecutor.nanoBananaTextToImage(prompt, aspect, size);
persistGeneratedItem(item, image);
```

每项失败只退款该项；已提交上游的项不可强制取消，但若任务取消则不将图片设为当前采用版本。房间 Prompt 必须携带房间 polygon、门窗、家具、项目/房间配置、全屋一致性、特殊要求和 RAG 文本；鸟瞰 Prompt 携带全部楼层的受控结构化摘要。

- [ ] **Step 4: 暴露任务查询、取消、选当前版本和 ZIP 下载端点**

```java
GET  /api/home-design/projects/{projectId}/generation-jobs/{jobId}
POST /api/home-design/projects/{projectId}/generation-jobs/{jobId}/cancel
POST /api/home-design/projects/{projectId}/generation-items/{itemId}/select
GET  /api/home-design/projects/{projectId}/download.zip
```

ZIP 由当前采用的项目图生成流式响应，不把全部图片一次读入内存。

- [ ] **Step 5: 运行目标测试**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignGenerationServiceTest test`

Expected: PASS。

- [ ] **Step 6: 更新中文文档并提交**

```bash
git add backend/src/main/java/top/uigpt/config/AsyncConfig.java \
  backend/src/main/java/top/uigpt/service/HomeDesignGenerationService.java \
  backend/src/main/java/top/uigpt/service/HomeDesignGenerationRunner.java \
  backend/src/main/java/top/uigpt/controller/HomeDesignController.java \
  backend/src/test/java/top/uigpt/service/HomeDesignGenerationServiceTest.java docs/setup.md
git commit -m "feat: generate home design room images in background"
```

## Task 10: 新增全屋设计路由、SVG 户型编辑器与自动保存

**Files:**

- Modify: `frontend/src/router/index.js`
- Modify: `frontend/src/layouts/ModuleLayout.vue`
- Create: `frontend/src/api/homeDesign.js`
- Create: `frontend/src/views/HomeDesignView.vue`
- Create: `frontend/src/components/home-design/HomeFloorPlanCanvas.vue`
- Create: `frontend/src/components/home-design/HomeDesignInspector.vue`
- Create: `frontend/src/components/home-design/HomeGenerationResults.vue`
- Modify: `docs/setup.md`

**Interfaces:**

```js
export const createHomeProject = (body) => http.post('/home-design/projects', body)
export const patchHomeFloor = (projectId, floorId, body) => http.patch(`/home-design/projects/${projectId}/floors/${floorId}`, body)
export const submitHomeGeneration = (projectId, body) => http.post(`/home-design/projects/${projectId}/generation-jobs`, body)
```

- [ ] **Step 1: 添加受登录保护路由和导航菜单**

```js
{ path: 'home-design', name: 'home-design', component: () => import('../views/HomeDesignView.vue'), meta: { requiresAuth: true } }
```

`ModuleLayout.vue` 增加 `{ to: '/home-design', label: 'AI 全屋设计', sub: '户型', icon: '⌂', requiresAuth: true }`；保留现有聊天“多模态推理”菜单及其行为。

- [ ] **Step 2: 用原生 SVG 实现画布最小图元协议**

```js
const layout = reactive({ gridSize: 0.5, walls: [], doors: [], windows: [], stairs: [], furniture: [] })
const snap = (value) => Math.round(value / layout.gridSize) * layout.gridSize
```

`HomeFloorPlanCanvas.vue` 用 `viewBox` 支持缩放和平移；Pointer Events 完成选择、墙体起止、拖动和 Shift 正交约束。房间 polygon 从闭合墙体计算，创建后发出 `room-created`；不引入第三方绘图包。

- [ ] **Step 3: 在父页面保存草稿和显示 AI 提案确认**

每次有效画布/表单改动经过 500ms 防抖调用 PATCH。AI 提案先在右栏显示说明与预览差异，只有点击“应用 AI 布局”才调用 apply API。右栏折叠项包含房间、风格、材质、窗帘、灯光和全局一致性。

- [ ] **Step 4: 前端构建验证**

Run: `cd frontend && npm run build`

Expected: PASS。

- [ ] **Step 5: 更新中文文档并提交**

```bash
git add frontend/src/router/index.js frontend/src/layouts/ModuleLayout.vue \
  frontend/src/api/homeDesign.js frontend/src/views/HomeDesignView.vue \
  frontend/src/components/home-design docs/setup.md
git commit -m "feat: add home design floor plan workspace"
```

## Task 11: 接入全屋任务结果、严格保真房间编辑和深色 B 视觉统一

**Files:**

- Modify: `frontend/src/views/HomeDesignView.vue`
- Modify: `frontend/src/components/home-design/HomeGenerationResults.vue`
- Modify: `frontend/src/views/ImageGenView.vue`
- Modify: `frontend/src/components/image-studio/*.vue`
- Modify: `frontend/src/layouts/ModuleLayout.vue`
- Modify: `docs/setup.md`

**Interfaces:**

- `HomeGenerationResults` props: `job`, `rooms`, `selectedItemId`; emits `cancel`、`select-current`、`strict-edit`、`download`。

- [ ] **Step 1: 实现后台任务轮询与状态卡片**

```js
const POLL_MS = 1500
watch(activeJobId, (id) => {
  if (id) pollJobUntilTerminal(id)
})
```

每项显示排队、生成中、成功、失败、已取消；取消按钮只在仍有未启动项时可用。结果按当前采用图做自适应网格，并提供单图与 ZIP 下载。

- [ ] **Step 2: 将房间历史图片接入单图严格保真编辑**

点击历史图即选中；底部输入框提交时调用一个单图严格保真端点，成功后将新图加入该房间历史，用户再明确点击“设为当前采用版本”。不反写房间配置。

- [ ] **Step 3: 统一深色 B 视觉 token**

在已有局部 CSS 变量上统一：石墨背景、深面板、`#6d5dfc` 靛紫强调、`#a99dff` hover、低对比细边框和 12-14px 圆角。保留足够文字对比度、键盘焦点和 `aria-label`；不创建全新 UI 框架或主题切换器。

- [ ] **Step 4: 前端构建验证**

Run: `cd frontend && npm run build`

Expected: PASS。

- [ ] **Step 5: 更新中文文档并提交**

```bash
git add frontend/src/views/HomeDesignView.vue \
  frontend/src/components/home-design/HomeGenerationResults.vue \
  frontend/src/views/ImageGenView.vue frontend/src/components/image-studio \
  frontend/src/layouts/ModuleLayout.vue docs/setup.md
git commit -m "feat: add home generation results and dark studio UI"
```

## Task 12: 端到端验证、数据库升级说明与收尾

**Files:**

- Modify: `docs/setup.md`
- Modify: `docs/superpowers/specs/2026-07-12-ai-home-design-and-image-studio-design.md`

- [ ] **Step 1: 执行后端回归**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn test`

Expected: PASS。

- [ ] **Step 2: 执行前端生产构建**

Run: `cd frontend && npm run build`

Expected: PASS。

- [ ] **Step 3: 手工验收完整主路径**

1. 注册普通用户，创建私有知识库并上传一份文本 PDF/TXT，等待状态变为可用。
2. 普通图片工作台首轮生成四图，确认积分预扣四张；选图后单图严格保真编辑，确认只扣一张。
3. 新建全屋项目，添加两层、绘制房间、手动输入尺寸、请求并确认 AI 布局。
4. 选择两个房间和鸟瞰，确认后台任务有三项、失败项退款、取消不会写入未开始项。
5. 选一张房间历史图严格保真编辑，设为当前采用版本，下载单图和 ZIP。
6. 使用聊天上传图片并确认多模态对话仍可用。

- [ ] **Step 4: 更新中文运行与迁移文档**

在 `docs/setup.md` 写明：先执行 `docs/schema-mysql.sql` 与 `docs/migrate-incremental-columns.sql`，再重启后端；记录新增菜单、私有知识库、积分语义、全屋后台任务和验证结果。同步在规格文档添加“已实施”状态和提交号。

- [ ] **Step 5: 提交收尾文档**

```bash
git add docs/setup.md docs/superpowers/specs/2026-07-12-ai-home-design-and-image-studio-design.md
git commit -m "docs: document home design rollout"
```

## 计划自检

- 规格覆盖：四图首轮、单图严格保真、预扣退款、私有/公共知识库、无视觉模型全屋 Agent、多层二维户型、后台逐项生成、结果历史、下载、深色 B UI 均有对应任务。
- 占位检查：计划中没有待定项；任务中的接口、表和验证命令均已明确。
- 类型一致性：项目 API 使用 `projectId`，楼层使用 `floorId`，房间使用 `roomId`，生成任务使用 `jobId`，图片结果使用 `itemId`。

## 文档变更记录

### 2026-07-12 - AI 全屋设计实施计划

- 变更摘要：为已确认的图片工作台、私有知识库与全屋设计需求提供按任务执行的实施顺序、接口、数据模型和验证步骤。
- 影响文件：`docs/superpowers/plans/2026-07-12-ai-home-design-and-image-studio.md`
- 影响范围：仅新增实施计划，不修改运行时代码、数据库或前端构建产物。
- 验证：已对照设计规格、现有路由、图片工作台、RAG 与知识库导入实现进行人工核对；未运行构建，因为本次没有代码变更。
