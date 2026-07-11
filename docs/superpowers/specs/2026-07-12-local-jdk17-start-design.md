# 本地 JDK 17 启动脚本设计

## 目标

让 `backend/start-dev.sh` 在 Java 25 为系统默认版本时，仍以本机 JDK 17 启动 UIGPT；不修改终端、系统或其他项目的 Java 环境。

## 方案

- 仅修改 `backend/start-dev.sh`，不新增第二个启动脚本。
- 固定使用 Ubuntu 的 JDK 17 路径 `/usr/lib/jvm/java-17-openjdk-amd64`。
- 脚本先检查该路径下的 `bin/java` 是否可执行；缺失时输出安装命令并以非零状态退出。
- 校验通过后，仅在当前脚本进程中设置 `JAVA_HOME` 和前置 `PATH`，再执行既有的 `mvn spring-boot:run`。
- 保留现有 `.env` 加载逻辑与 Maven 参数透传。

## 验证

1. 缺少 JDK 17 时，脚本应在启动 Maven 前失败并提示 `sudo apt install -y openjdk-17-jdk`。
2. 提供可执行的 JDK 17 路径时，脚本传给 Maven 的 `java -version` 应为 17，而调用脚本的 shell 仍保持 JDK 25。

## 范围外

- 不修改系统默认 Java、`~/.bashrc`、`update-alternatives` 或其它启动脚本。
- 不为 JDK 25 升级 Lombok 或 Maven 编译配置。
