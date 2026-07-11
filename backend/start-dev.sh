#!/usr/bin/env bash
# 从本目录加载 .env 后启动 Spring Boot（.env 勿提交仓库）
cd "$(dirname "$0")"
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
  echo "[start-dev] 已加载 $(pwd)/.env"
else
  echo "[start-dev] 未找到 .env：请在 $(pwd)/.env 填写密钥（可选仍继续启动）" >&2
fi
JDK17_HOME="${UIGPT_JDK17_HOME:-/usr/lib/jvm/java-17-openjdk-amd64}"
if [[ ! -x "$JDK17_HOME/bin/java" ]]; then
  echo "[start-dev] 未找到 JDK 17：$JDK17_HOME。请执行 sudo apt install -y openjdk-17-jdk" >&2
  exit 1
fi
export JAVA_HOME="$JDK17_HOME"
export PATH="$JAVA_HOME/bin:$PATH"
echo "[start-dev] 使用 $(java -version 2>&1 | head -n 1)"
exec mvn spring-boot:run "$@"
