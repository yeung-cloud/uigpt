# 全屋格子涂色画布与楼层删除实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将全屋户型编辑从画墙线改为格子涂色，支持框选/右键删除、可删楼层，以及项目列表 ↔ 工作台两级导航。

**Architecture:** 楼层 `layout_json` 扩展稀疏 `cells[{x,y,roomId}]`；前端 SVG 网格涂色与选择；房间 `polygon` 由格子连通域在保存时同步。后端新增删楼层 API（至少保留一层）。不新增 npm/Maven 依赖。

**Tech Stack:** Java 17、Spring Boot 3.3、JPA、Vue 3、原生 SVG Pointer Events、Vite。

## 全局约束

- 后端测试：`JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn …`
- 不触碰已有未提交的 `frontend/package-lock.json`
- 每任务更新 `docs/setup.md` 中文变更记录并单独提交
- 不引入第三方画布库；旧 `walls` 不自动迁移，UI 不再绘制 walls
- 规格：`docs/superpowers/specs/2026-07-12-home-design-grid-canvas-design.md`

---

## 文件结构与职责

| 路径 | 职责 |
|---|---|
| `HomeDesignProjectService.java` | `deleteFloor`；默认 layout 含 `cells:[]` |
| `HomeDesignController.java` | `DELETE .../floors/{floorId}` |
| `HomeDesignProjectServiceTest.java` | 删层成功/仅剩一层失败 |
| `frontend/src/api/homeDesign.js` | `deleteHomeFloor` |
| `frontend/src/utils/homeDesignCells.js` | 格子 upsert/擦除、连通域 polygon、房间色 |
| `frontend/src/components/home-design/HomeFloorPlanCanvas.vue` | 格子涂色、橡皮、框选、右键删除 |
| `frontend/src/views/HomeDesignView.vue` | 列表↔工作台、删层 UI、选中房间驱动涂色 |
| `frontend/src/components/home-design/HomeDesignInspector.vue` | 暴露「当前涂色房间」选择反馈 |
| `docs/setup.md` | 变更记录 |

---

### Task 1: 后端删除楼层 API + 默认 layout 含 cells

**Files:**
- Modify: `backend/src/main/java/top/uigpt/service/HomeDesignProjectService.java`
- Modify: `backend/src/main/java/top/uigpt/controller/HomeDesignController.java`
- Modify: `backend/src/test/java/top/uigpt/service/HomeDesignProjectServiceTest.java`
- Modify: `docs/setup.md`

**Interfaces:**
- Produces: `HomeDesignProjectDetail deleteFloor(String username, long projectId, long floorId)`
- Produces: HTTP `DELETE /api/home-design/projects/{projectId}/floors/{floorId}` → `HomeDesignProjectDetail`
- Consumes: `HomeDesignFloorRepository.findByIdAndProjectId`、`HomeDesignRoomRepository.findAllByFloorIdOrderByIdAsc`

- [ ] **Step 1: 写失败测试**

在 `HomeDesignProjectServiceTest` 增加：

```java
@Test
void deleteFloorRemovesRoomsAndKeepsAtLeastOneFloor() {
    // mock: 两层 floor 10 / 11，层 11 有房间；deleteFloor("alice", 100L, 11L)
    // verify roomRepository.delete(...) 被调用；floorRepository.delete(...) 被调用
}

@Test
void deleteFloorRejectsWhenOnlyOneFloorRemains() {
    // mock: 仅一层；期望 ResponseStatusException 400「至少保留一层」
}
```

- [ ] **Step 2: 运行确认失败**

Run: `cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignProjectServiceTest#deleteFloorRemovesRoomsAndKeepsAtLeastOneFloor,HomeDesignProjectServiceTest#deleteFloorRejectsWhenOnlyOneFloorRemains test`

Expected: FAIL（方法不存在）

- [ ] **Step 3: 实现 deleteFloor 并改默认 layout**

```java
private static final String DEFAULT_LAYOUT_JSON =
    "{\"gridSize\":0.5,\"origin\":{\"x\":0,\"y\":0},\"cells\":[],\"walls\":[],\"doors\":[],\"windows\":[],\"stairs\":[],\"furniture\":[]}";

@Transactional
public HomeDesignProjectDetail deleteFloor(String username, long projectId, long floorId) {
    requireProject(username, projectId);
    List<HomeDesignFloor> floors = floorRepository.findAllByProjectIdOrderBySortOrderAsc(projectId);
    if (floors.size() <= 1) {
        throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "至少保留一层");
    }
    HomeDesignFloor floor =
        floorRepository.findByIdAndProjectId(floorId, projectId).orElseThrow(this::notFound);
    for (HomeDesignRoom room : roomRepository.findAllByFloorIdOrderByIdAsc(floorId)) {
        roomRepository.delete(room);
    }
    floorRepository.delete(floor);
    touchProject(projectId);
    return toDetail(requireProject(username, projectId));
}
```

Controller:

```java
@DeleteMapping("/projects/{projectId}/floors/{floorId}")
public HomeDesignProjectDetail deleteFloor(
    @PathVariable long projectId, @PathVariable long floorId) {
  return projectService.deleteFloor(requireUser(), projectId, floorId);
}
```

- [ ] **Step 4: 跑测试通过**

Run: 同 Step 2（可扩到整类 `HomeDesignProjectServiceTest`）

Expected: PASS

- [ ] **Step 5: 更新 docs/setup.md 并提交**

```bash
git add backend/src/main/java/top/uigpt/service/HomeDesignProjectService.java \
  backend/src/main/java/top/uigpt/controller/HomeDesignController.java \
  backend/src/test/java/top/uigpt/service/HomeDesignProjectServiceTest.java docs/setup.md
git commit -m "feat: allow deleting home design floors"
```

---

### Task 2: 前端项目列表 ↔ 工作台导航

**Files:**
- Modify: `frontend/src/views/HomeDesignView.vue`
- Modify: `docs/setup.md`

**Interfaces:**
- Produces: `viewMode: 'list' | 'workspace'`；`backToList()` 将 `project=null` 并 `viewMode='list'`
- Consumes: 既有 `listHomeProjects` / `getHomeProject` / `createHomeProject`

- [ ] **Step 1: 去掉自动打开首个项目**

`onMounted` 仅 `refreshProjectList()`，**不要** `loadProject(projects[0])`。

- [ ] **Step 2: 列表 UI**

当 `!project` 且非 loading：展示项目卡片/行（`name`、`updatedAt`）+「打开」点击 `loadProject(id)`；顶栏保留「新建项目」。空列表保持现有空态。

- [ ] **Step 3: 工作台返回**

`project` 存在时顶栏增加按钮「← 项目列表」，点击：

```js
function backToList() {
  stopPolling()
  project.value = null
  generationJob.value = null
  historyItems.value = []
  proposal.value = null
  selectedItemId.value = null
  void refreshProjectList()
}
```

去掉（或降级）仅依赖下拉才能离开工作台的体验；下拉可保留为工作台内切换项目。

- [ ] **Step 4: 构建验证**

Run: `cd frontend && npm run build`

Expected: PASS

- [ ] **Step 5: 更新文档并提交**

```bash
git add frontend/src/views/HomeDesignView.vue docs/setup.md
git commit -m "feat: add home design project list navigation"
```

---

### Task 3: 格子工具函数 + SVG 涂色/橡皮/框选/右键删除

**Files:**
- Create: `frontend/src/utils/homeDesignCells.js`
- Create: `frontend/src/utils/homeDesignCells.test.js`（若仓库无 vitest，则改为纯函数导出 + 在计划中用 node 断言脚本；**优先**：无测试框架时在 `docs` 不强制测前端，改为手动验收 + 构建。本仓库前端若无 vitest，跳过前端单测，用 `npm run build`。）
- Modify: `frontend/src/components/home-design/HomeFloorPlanCanvas.vue`
- Modify: `frontend/src/views/HomeDesignView.vue`
- Modify: `frontend/src/components/home-design/HomeDesignInspector.vue`
- Modify: `docs/setup.md`

**Interfaces:**

```js
// homeDesignCells.js
export function upsertCell(cells, x, y, roomId) // 同坐标覆盖
export function eraseCell(cells, x, y)
export function cellsToRoomPolygons(cells, gridSize) // Map<roomId, {points:[{x,y}]}>
export function roomColor(roomId) // hsl 字符串
export function cellsInRect(cells, x0,y0,x1,y1) // 框选
```

`HomeFloorPlanCanvas` props:
- `layout`, `rooms`, `tool: 'paint'|'erase'|'select'|'pan'`, `activeRoomId: number|null`
Emits: `update:layout`, `select-cells`, `request-paint-room`（无 activeRoomId 时）

- [ ] **Step 1: 实现 `homeDesignCells.js`**

```js
export function upsertCell(cells, x, y, roomId) {
  const next = (cells || []).filter((c) => !(c.x === x && c.y === y))
  next.push({ x, y, roomId })
  return next
}

export function eraseCell(cells, x, y) {
  return (cells || []).filter((c) => !(c.x === x && c.y === y))
}

export function roomColor(roomId) {
  const h = (Number(roomId) * 47) % 360
  return `hsla(${h}, 55%, 45%, 0.45)`
}

/** 简易外轮廓：每个格子四个角，去掉内部边后得到点列（矩形并集周界；连通块用包围盒四点亦可首版） */
export function cellsToRoomPolygons(cells, gridSize = 0.5) {
  const byRoom = new Map()
  for (const c of cells || []) {
    if (!byRoom.has(c.roomId)) byRoom.set(c.roomId, [])
    byRoom.get(c.roomId).push(c)
  }
  const out = new Map()
  for (const [roomId, list] of byRoom) {
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity
    for (const c of list) {
      minX = Math.min(minX, c.x); minY = Math.min(minY, c.y)
      maxX = Math.max(maxX, c.x); maxY = Math.max(maxY, c.y)
    }
    const g = gridSize
    out.set(roomId, {
      points: [
        { x: minX * g, y: minY * g },
        { x: (maxX + 1) * g, y: minY * g },
        { x: (maxX + 1) * g, y: (maxY + 1) * g },
        { x: minX * g, y: (maxY + 1) * g },
      ],
    })
  }
  return out
}
```

（注：首版用房间格子的轴对齐包围盒 polygon，满足 AI/生成所需结构化边界；后续可升级精确外轮廓。）

- [ ] **Step 2: 重写画布交互（替换墙体工具）**

- 绘制：对 `layout.cells` 每个格子画 `rect`（宽高 = `gridSize * SCALE`），填 `roomColor(roomId)`；选中格描边强调。
- `paint`：pointerdown/move 将世界坐标 `floor(x/gridSize)` 转为格坐标，`upsertCell`；无 `activeRoomId` 则 `emit('request-paint-room')`。
- `erase`：拖动 `eraseCell`。
- `select`：左键拖矩形（屏幕/世界坐标）松手后收集框内格子 + 家具 id；单击空白清空；右键 `preventDefault` 弹出菜单「删除」→ 从 cells/furniture 移除选中并发 `update:layout`。
- Delete/Backspace：同右键删除。
- **不再**提供墙体绘制工具；工具栏文案改为 涂房间 / 橡皮擦 / 选择 / 平移。

- [ ] **Step 3: 父页接线**

- `tool` 默认 `paint`；`activeRoomId` 来自 Inspector 当前选中房间。
- layout 防抖保存后：用 `cellsToRoomPolygons` 对变更涉及的 `roomId` 调用 `patchHomeRoom(..., { polygon })`。
- Inspector：选中房间 chips 即设置涂色目标；显示「正在涂：{name}」。

- [ ] **Step 4: 构建**

Run: `cd frontend && npm run build`

Expected: PASS

- [ ] **Step 5: 文档与提交**

```bash
git add frontend/src/utils/homeDesignCells.js \
  frontend/src/components/home-design/HomeFloorPlanCanvas.vue \
  frontend/src/views/HomeDesignView.vue \
  frontend/src/components/home-design/HomeDesignInspector.vue docs/setup.md
git commit -m "feat: paint home design rooms on grid cells"
```

---

### Task 4: 楼层删除 UI + API 客户端 + 规格已实施

**Files:**
- Modify: `frontend/src/api/homeDesign.js`
- Modify: `frontend/src/views/HomeDesignView.vue`
- Modify: `docs/superpowers/specs/2026-07-12-home-design-grid-canvas-design.md`（状态改为已实施）
- Modify: `docs/setup.md`

**Interfaces:**
- Produces: `deleteHomeFloor(projectId, floorId) => http.delete(...)`

- [ ] **Step 1: API 客户端**

```js
export const deleteHomeFloor = (projectId, floorId) =>
  http.delete(
    `/home-design/projects/${encodeURIComponent(projectId)}/floors/${encodeURIComponent(floorId)}`,
  )
```

- [ ] **Step 2: 楼层条删除**

每个楼层按钮旁「×」或右键菜单；`floors.length === 1` 时禁用；确认对话框后调用 API；若删当前层则切到剩余层 `sortOrder` 最小者。

- [ ] **Step 3: 构建 + 后端回归**

Run:
```bash
cd backend && JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64 PATH=$JAVA_HOME/bin:$PATH mvn -Dtest=HomeDesignProjectServiceTest test
cd frontend && npm run build
```

Expected: PASS

- [ ] **Step 4: 规格标已实施并提交**

```bash
git add frontend/src/api/homeDesign.js frontend/src/views/HomeDesignView.vue \
  docs/superpowers/specs/2026-07-12-home-design-grid-canvas-design.md docs/setup.md
git commit -m "feat: delete floors and finish grid canvas rollout"
```

---

## 计划自检

- **规格覆盖：** 列表导航→T2；删楼层→T1+T4；格子涂色/橡皮→T3；框选+右键+Delete→T3；polygon 同步→T3；cells 数据模型→T1 默认 JSON + T3。
- **占位扫描：** 无 TBD；前端无 vitest 时明确用 build + 手工验收。
- **类型一致：** `deleteFloor(username, projectId, floorId)` 与 `deleteHomeFloor(projectId, floorId)` 对齐；`cells[{x,y,roomId}]` 贯穿 T3。

## 文档变更记录

### 2026-07-12 - 格子涂色画布实施计划

- 变更摘要：按已确认规格拆分为删层 API、列表导航、格子画布、删层 UI 四任务。
- 影响文件：`docs/superpowers/plans/2026-07-12-home-design-grid-canvas.md`
- 影响范围：仅计划文档。
- 验证：对照规格全文人工核对；未跑构建。
