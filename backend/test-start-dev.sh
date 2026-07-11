#!/usr/bin/env bash
set -euo pipefail

backend_dir="$(cd "$(dirname "$0")" && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$tmp/jdk17/bin" "$tmp/bin"
cp "$backend_dir/start-dev.sh" "$tmp/start-dev.sh"
printf '%s\n' '#!/usr/bin/env bash' 'exit 0' > "$tmp/jdk17/bin/java"
chmod +x "$tmp/jdk17/bin/java"
printf '%s\n' '#!/usr/bin/env bash' \
  '[ "$JAVA_HOME" = "$EXPECTED_JAVA_HOME" ]' \
  'case ":$PATH:" in *":$EXPECTED_JAVA_HOME/bin:"*) ;; *) exit 1;; esac' \
  'exit 0' > "$tmp/bin/mvn"
chmod +x "$tmp/bin/mvn"

if UIGPT_JDK17_HOME="$tmp/missing" PATH="$tmp/bin:$PATH" "$tmp/start-dev.sh" >"$tmp/missing.out" 2>&1; then
  exit 1
fi
grep -q '未找到 JDK 17' "$tmp/missing.out"

EXPECTED_JAVA_HOME="$tmp/jdk17" \
UIGPT_JDK17_HOME="$tmp/jdk17" \
PATH="$tmp/bin:$PATH" \
"$tmp/start-dev.sh" >/dev/null 2>&1
