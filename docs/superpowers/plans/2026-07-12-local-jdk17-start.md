# Local JDK 17 Start Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `backend/start-dev.sh` launch UIGPT with JDK 17 without changing the caller's global Java environment.

**Architecture:** The script keeps its existing `.env` loading and Maven invocation. After loading `.env`, it resolves a JDK 17 home from `UIGPT_JDK17_HOME` or the Ubuntu default, validates it, and exports `JAVA_HOME` and a process-local `PATH` before `exec mvn`.

**Tech Stack:** Bash, Maven, JDK 17, shell assertions.

## Global Constraints

- Default JDK path is `/usr/lib/jvm/java-17-openjdk-amd64`.
- No changes to global shell profiles, `update-alternatives`, or the system default JDK.
- Preserve `.env` loading and Maven argument forwarding.
- Update Chinese startup documentation and its change log.

---

### Task 1: Scope JDK 17 to the backend start script

**Files:**
- Create: `backend/test-start-dev.sh`
- Modify: `backend/start-dev.sh`
- Modify: `docs/setup.md`

**Interfaces:**
- Consumes: optional `UIGPT_JDK17_HOME`; defaults to `/usr/lib/jvm/java-17-openjdk-amd64`.
- Produces: `JAVA_HOME` and `PATH` only in the `start-dev.sh` process tree; then invokes `mvn spring-boot:run` with untouched positional arguments.

- [ ] **Step 1: Write the failing shell check**

Create `backend/test-start-dev.sh`:

```bash
#!/usr/bin/env bash
set -euo pipefail

backend_dir="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$tmp/jdk17/bin" "$tmp/bin"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' > "$tmp/jdk17/bin/java"
chmod +x "$tmp/jdk17/bin/java"
printf '%s\n' '#!/usr/bin/env bash' \
  '[ "$JAVA_HOME" = "$EXPECTED_JAVA_HOME" ]' \
  'case ":$PATH:" in *":$EXPECTED_JAVA_HOME/bin:"*) ;; *) exit 1;; esac' \
  'exit 0' > "$tmp/bin/mvn"
chmod +x "$tmp/bin/mvn"

EXPECTED_JAVA_HOME="$tmp/jdk17" \
UIGPT_JDK17_HOME="$tmp/jdk17" \
PATH="$tmp/bin:$PATH" \
"$backend_dir/start-dev.sh"
```

- [ ] **Step 2: Run the check and verify it fails before the implementation**

Run:

```bash
cd backend && ./test-start-dev.sh
```

Expected: non-zero exit because the current script ignores `UIGPT_JDK17_HOME` and checks no JDK before invoking Maven.

- [ ] **Step 3: Add the minimal JDK 17 guard and process-local override**

In `backend/start-dev.sh`, retain the existing `.env` block and insert this immediately before `exec mvn spring-boot:run "$@"`:

```bash
JDK17_HOME="${UIGPT_JDK17_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
if [[ ! -x "$JDK17_HOME/bin/java" ]]; then
  echo "[start-dev] 未找到 JDK 17：$JDK17_HOME。请执行 sudo apt install -y openjdk-17-jdk" >&2
  exit 1
fi
export JAVA_HOME="$JDK17_HOME"
export PATH="$JAVA_HOME/bin:$PATH"
echo "[start-dev] 使用 $(java -version 2>&1 | head -n 1)"
```

Keep the final line exactly:

```bash
exec mvn spring-boot:run "$@"
```

- [ ] **Step 4: Run the shell check and syntax validation**

Run:

```bash
cd backend && ./test-start-dev.sh && bash -n start-dev.sh
```

Expected: zero exit; the fake Maven sees the test JDK as `JAVA_HOME` and on `PATH`.

- [ ] **Step 5: Document the command and change log**

In `docs/setup.md`, add a local backend-start note stating that `cd backend && ./start-dev.sh` uses JDK 17 only for that process, retains the user's Java 25 default, and requires `sudo apt install -y openjdk-17-jdk` once on Ubuntu. Add this change-log entry:

```markdown
## 变更记录

### 2026-07-12 - 本地后端固定使用 JDK 17

- 变更摘要：`backend/start-dev.sh` 仅在自身进程内选择 JDK 17，避免 Java 25 下 Lombok 编译失败。
- 影响文件：`backend/start-dev.sh`、`backend/test-start-dev.sh`、`docs/setup.md`
- 影响：本地后端启动不再依赖系统默认 Java 版本；可用 `UIGPT_JDK17_HOME` 覆盖标准 Ubuntu 路径。
- 验证：`cd backend && ./test-start-dev.sh && bash -n start-dev.sh` 通过。
```

- [ ] **Step 6: Run the focused verification and commit**

Run:

```bash
cd backend && ./test-start-dev.sh && bash -n start-dev.sh
cd .. && git diff --check && git status --short
```

Expected: shell checks succeed; the pre-existing `frontend/package-lock.json` modification remains unstaged and untouched.

Commit only the implementation files:

```bash
git add backend/start-dev.sh backend/test-start-dev.sh docs/setup.md docs/superpowers/plans/2026-07-12-local-jdk17-start.md
git commit -m "fix: scope backend startup to JDK 17"
```
