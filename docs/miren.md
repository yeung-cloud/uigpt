# UIGPT 多集群部署 · Miren v0.18.0

所有命令在仓库根目录运行。发布机使用 Python 3.11+ 和 Miren CLI v0.18.0，并已配置名为 `local` 和 `tencent-cloud` 的集群。数据库初始化还需 MySQL 8 命令行客户端，首次创建用户需 Python `bcrypt`。腾讯云的写操作留给明确批准的发布窗口。

## 拓扑与环境差异

| 组件 | local 与 tencent-cloud 共用配置 |
| --- | --- |
| 浏览器入口 | Miren HTTPS → `uigpt-frontend/web:8080`。Nginx 提供 Vite 静态文件，SPA 深链回退到 `index.html` |
| 同源 API 与 SSE | Nginx → 单节点集群的 HTTPS ingress → `uigpt-backend/web:8088`。两条具名 Route 均设 10 分钟超时，Nginx 使用 HTTP/1.1、600 秒读取超时，关闭代理缓冲、代理缓存和 gzip |
| 应用 | 每个 App 复用自己的 Dockerfile，固定一个 web 实例。前端用 Node 22 构建，后端使用 Java 17。RAG 默认关闭 |
| 数据 | 后端声明 `miren-mysql` 的 `shared`、版本 `"8"` 和 `miren-valkey` 的 `small`、版本 `"8"`。Spring 与 Redisson 使用 Addon 分配的连接信息 |

Miren 的 `<service>.app.miren` 在单个 App 内解析。这里的两个单节点目标通过各自沙箱的 IPv4 默认网关访问本机 ingress，同一份前端镜像可以使用不同的 Host、SNI 和 CA。网络前提是网关的 443 可达并终止该集群路由的 TLS。若未来使用外置 TLS 终端或独立 runner，须重新核对这一点。[官方路由文档](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/traffic-routing.md)

| 前端环境变量 | 来源 | local | tencent-cloud |
| --- | --- | --- | --- |
| `BACKEND_HOST` | 应用清单 | `@gateway`，启动时解析 | 同左 |
| `BACKEND_PORT` | 应用清单 | `443` | `443` |
| `BACKEND_SCHEME` | 应用清单 | `https` | `https` |
| `BACKEND_VHOST` | `uigpt/backend-vhost` | `uigpt-api.localhost` | `ui-api.yeung.cloud` |
| `BACKEND_TLS_NAME` | `uigpt/backend-tls-name` | 现有开发证书的 `localhost` | `ui-api.yeung.cloud`，须受证书 SAN 覆盖 |
| `BACKEND_CA_PEM` | `uigpt/backend-ca` | 经核实的本机公有证书 PEM | 公有 CA 使用字面值 `system`；私有 CA 注入受信公有证书链 |

两个 App 的 `.miren/deploy.toml` 都登记了两个原生 target。发布时必须显式指定一个集群。三个前端环境差异通过 `app.toml` 的 `[[env]]`、`backend = "cluster"`、`ref` 解析到目标集群的 Secret。数据库密码、应用密钥均在运行时注入。原 Compose 继续使用 `http://uigpt-backend:8088` 和原开发配置。[部署文档](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/deployment.md) · [Secret 文档](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/secrets.md)

## 远程发布前置检查

下列查询均为只读。发布脚本同样仅向 Miren CLI 传递 `HOME` 和 `PATH`。先核对客户端别名、目标集群身份和路由归属，同一集群一次安排一个发布任务，包括其他操作者和 CI。

```bash
C=tencent-cloud
m() { env -i HOME="$HOME" PATH="$PATH" miren "$@"; }
m cluster list
m target list -d frontend
m target list -d backend
m version -C "$C" --server
m app list -C "$C"
m route list -C "$C"
m secret list -C "$C"
m addon variants -C "$C" miren-mysql
m addon variants -C "$C" miren-valkey
m sandbox top -C "$C" --system
```

- **资源。** 在服务器上执行 `nproc`、`free -h`、`df -h /var/lib/miren` 和 `df -i /var/lib/miren`。2 核、4 GB、60 GB 接近官方最低 4 GB / 50 GB；推荐值为 8 GB / 100 GB。为已有服务、新旧实例交替、拉取镜像和构建缓存留空间。当前 JVM 堆 96–448 MiB，直接内存上限 128 MiB，Hikari 连接池 1–8。MySQL shared 共用进程和默认 10 GB 的池磁盘，Valkey small 的 1 GB 指磁盘。BuildKit 默认可使用约 10 GB 缓存。本次 local 四个相关沙箱的 1 分钟平均合计约 872 MB；远端整机和冷构建峰值仍需实测。[硬件要求](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/system-requirements.md) · [MySQL shared 配置](https://github.com/mirendev/runtime/blob/v0.18.0/pkg/addon/mysql/plans.go)
- **Addon 与镜像。** 远端已只读核实服务端为 v0.18.0、两种规格均可选。两个提供者的默认主版本是 9，故清单显式声明 8。已有的集群级 shared MySQL 池须使用相同镜像版本。发布入口会检查其他应用的 shared 关联和目标 App 的现有关联，发现版本、规格或移除冲突时停止。服务器还需能访问 Miren OCI 镜像仓库、Dockerfile 基础镜像和构建依赖源。[Addon 文档](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/addons.md) · [共享池版本校验](https://github.com/mirendev/runtime/blob/v0.18.0/pkg/addon/mysql/shared.go)
- **连接和域名。** 核对腾讯云服务器公网 IPv4、`*.yeung.cloud` 的 A 记录、两个具名 Route 的归属，以及 APIYi 和 COS 凭据。使用默认 ACME HTTP-01 时需要公开可达的 80/443。MySQL、Valkey 和 Spring 端口保持集群内部可达。[官方 TLS 文档](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/tls.md)
- **已有数据。** 确认现有备份可用。恢复模型密文需要当初加密的原模型主密钥。首次创建的远程 JWT 密钥独立生成，用户需要在远端重新登录。发布脚本检查已声明环境变量与手工覆盖冲突，保留现有 Addon。首次对外开放前更改默认管理员密码。
- **上传边界。** 发布分别以 `frontend/`、`backend/` 为上传根。两端各自的 `.gitignore` 与 `.dockerignore` 排除真实 dotenv、常见私钥、凭据文件和本地构建产物。本机的信任链文件及备份放在仓库外。无需 source 开发机的 `.env`。

## 首次初始化 Secret

两个集群各自保存同名路径。前端前 3 项是集群部署参数，其余 7 项供后端使用。

| Secret | 注入变量 | 用途 |
| --- | --- | --- |
| `uigpt/backend-vhost` | `BACKEND_VHOST` | Nginx 上游 Host，选择 API Route |
| `uigpt/backend-tls-name` | `BACKEND_TLS_NAME` | 上游 TLS SNI 和证书名称校验 |
| `uigpt/backend-ca` | `BACKEND_CA_PEM` | 系统 CA 或受信公有 PEM。只接受公有证书 |
| `uigpt/jwt` | `UIGPT_JWT_SECRET` | 会话签名密钥 |
| `uigpt/model-key-master` | `UIGPT_MODEL_KEY_MASTER` | 加解密库内模型凭据，恢复数据时须匹配 |
| `uigpt/apiyi` | `APIYI_API_KEY` | APIYi 模型服务访问凭据 |
| `uigpt/cos-id` | `COS_SECRET_ID` | 专用 COS 身份的 SecretId |
| `uigpt/cos-key` | `COS_SECRET_KEY` | 对应的 SecretKey，按所用桶和操作授权 |
| `uigpt/cos-region` | `COS_REGION` | 桶所在地域 |
| `uigpt/cos-bucket` | `COS_BUCKET` | 完整桶名，含 APPID |

先检查两个集群当前清单。`secret-status` 只读取路径和版本状态，逐项报告是否已启用。缺失或当前版本未启用时返回非零退出码，便于 CI 阻止发布。

```bash
python3 docker/miren-release.py -C local secret-status
python3 docker/miren-release.py -C tencent-cloud secret-status
```

本次元数据核查中，local 的 10 项均已启用。腾讯云已有前三项网络配置，后七项业务路径均缺失。Miren v0.18.0 的管理 CLI 提供 `secret list`、`versions` 和 `set`，没有面向操作者的值读取、导出或按路径跨集群复制命令。复用 local 的 APIYi 和 COS 时，从当初配置 local 的密码库、供应商或配置记录取回相同值，在自己的交互终端按提示隐藏输入。初始化器只把值从内存通过标准输入传给目标 CLI。不要将值贴到聊天、命令行或临时文件。[v0.18.0 Secret 文档](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/secrets.md) · [v0.18.0 Secret CLI](https://github.com/mirendev/runtime/blob/v0.18.0/cli/commands/secret.go)

获准写入后，按目标数据库选择一种初始化方式。两种方式均为缺失的 JWT 密钥单独生成密码学安全随机值。已有的网络配置和业务 Secret 全部跳过，local 的 ingress 证书仅在 local 使用。

- **新库选择 `new`。** 确认目标库没有需要解密的既有模型凭据后，独立生成缺失的模型主密钥。旧参数 `--generate-keys` 仍可作为 `--database-mode new` 的别名。
- **恢复已有密文选择 `restore`。** 按提示准确输入加密时的原模型主密钥。目标已有该路径时要事先从备份记录核实其匹配性，元数据无法验证密钥内容。取不到原密钥就暂停恢复，随机新值无法解密旧数据。

```bash
# 全新数据库
python3 docker/miren-release.py -C tencent-cloud secrets --database-mode new
```

```bash
# 恢复已有加密模型凭据，原模型主密钥须已备妥
python3 docker/miren-release.py -C tencent-cloud secrets --database-mode restore
```

仅补指定业务项时，可重复指定 `--only`，路径须从上表七个后端 Secret 中选择。若所选项包含缺失的模型主密钥，必须显式指定数据库模式。以下示例只补 APIYi 与 COS 的五项配置。

```bash
python3 docker/miren-release.py -C tencent-cloud secrets \
  --only uigpt/apiyi --only uigpt/cos-id --only uigpt/cos-key \
  --only uigpt/cos-bucket --only uigpt/cos-region
```

中断或写入失败后，重跑同一命令。脚本从目标集群的元数据恢复进度，每项写入前再查一次，已创建项自动跳过。若所选路径已存在但未启用，初始化器会停止并提示核查。同一发布机同一账户下的初始化器互斥。Miren v0.18.0 的 `secret set` 缺少服务端原子“仅当缺失时创建”条件，操作期间请将该集群的 Secret 写入集中在一个终端，避免其他机器、CI 或直接运行的 Miren CLI 并发写入同一路径。

完成后，分别检查 10 项 Secret 和完整发布前提。这两条命令只做检查。

```bash
python3 docker/miren-release.py -C tencent-cloud secret-status
python3 docker/miren-release.py -C tencent-cloud check
```

本机继续使用 `uigpt.localhost` 和 `uigpt-api.localhost`，以 `localhost` 校验证书。其 Secret 初始化命令如下。

```bash
# LOCAL_CA 是从本机管理员可信渠道取得的公有证书或 CA 链文件路径。
python3 docker/miren-release.py -C local secrets --domain localhost --tls-name localhost --ca-file "$LOCAL_CA" --database-mode new
```

上例的 `new` 适用于本地新库，恢复本地密文时同样选择 `restore`。腾讯云基域固定为 `yeung.cloud`，初次缺少网络项时，Host 和 TLS 名称使用 `ui-api.yeung.cloud`，公有 CA 使用 `system`。已有 Host、TLS 名称和 CA 保留当前版本。更改这些值属于单独的配置轮换，需获准后更新对应的公开路由参数并重新部署前端。

`MYSQL_HOST/PORT/DATABASE/USER/PASSWORD` 及 `REDIS_HOST/PORT/PASSWORD` 由后端 Addon 提供。勿手工设置或跨集群复制这些凭据。

## DNS 与 Route

在腾讯云 DNSPod 的 `yeung.cloud` 区域创建主机记录 `*`、类型 `A`，值为 Miren 服务器公网 IPv4。域名当前正在审核，以下写操作在获准后执行。两个具名 Route 的归属如下。

| 域名 | App / Service |
| --- | --- |
| `ui.yeung.cloud` | `uigpt-frontend/web` |
| `ui-api.yeung.cloud` | `uigpt-backend/web` |

先使用权限限定于该区域的 CLI 身份查询已有记录。显式记录优先于泛解析，需要一并核对 `ui` 和 `ui-api`。

```bash
tccli dnspod DescribeRecordList --Domain yeung.cloud --Subdomain '*'
tccli dnspod DescribeRecordList --Domain yeung.cloud --Subdomain ui
tccli dnspod DescribeRecordList --Domain yeung.cloud --Subdomain ui-api
```

仅对已确认空闲的名称执行创建命令。已有正确的记录时直接用 `dig` 验证。查询失败时先核对权限和托管区。

```bash
read -r -p 'Miren 服务器公网 IPv4: ' PUBLIC_IPV4
tccli dnspod CreateRecord --Domain yeung.cloud --SubDomain '*' \
  --RecordType A --RecordLine 默认 --Value "$PUBLIC_IPV4"
dig +short A ui.yeung.cloud
dig +short A ui-api.yeung.cloud
```

泛解析覆盖 DNS；Miren 只绑定这两个确切主机名。首次 HTTPS 访问触发每个域名的证书签发，无需泛域名证书或在应用中添加域名校验端点。[DNSPod 创建记录](https://cloud.tencent.com/document/api/1427/56180) · [Miren 路由与证书](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/traffic-routing.md)

## 首次发布与数据库初始化

远端在准备好 Secret、获准发布后执行以下命令。每一步成功后才继续，初始化数据库后绑定 `ui.yeung.cloud` 和 `ui-api.yeung.cloud`。

```bash
python3 docker/miren-release.py -C tencent-cloud check &&
python3 docker/miren-release.py -C tencent-cloud deploy &&
env -i HOME="$HOME" PATH="$PATH" miren addon list -C tencent-cloud -a uigpt-backend &&
python3 docker/miren-init-db.py -C tencent-cloud &&
python3 docker/miren-release.py -C tencent-cloud routes &&
env -i HOME="$HOME" PATH="$PATH" miren route list -C tencent-cloud
```

local 的首次发布继续使用原有命令及路由前缀。

```bash
python3 docker/miren-release.py -C local check
python3 docker/miren-release.py -C local deploy
python3 docker/miren-init-db.py -C local
python3 docker/miren-release.py -C local routes --domain localhost
```

`check` 检查服务端就绪和版本、Secret 状态、Addon 规格和现有绑定、环境变量冲突，并分别运行 `miren deploy --analyze`。首次缺少任何 Secret 时会列出路径并退出。`deploy` 自带同一套检查；先发布前端，等就绪后再发布后端。空集群把首个 App 作为默认入口。在已有集群里，脚本保留已有默认路由和其他 App。若第二步失败，可单独重试后端。

`routes` 先检查两个名字的归属，再为缺少的名字调用 `miren route set`，并将对应 `miren route timeout` 设置为 `10m`。出现同名其他 App 或 Service 时停止。已有且正确的路由可重复执行。换域名时可让新旧路由并存。

数据库初始化要求显式选择一个目标，通过所选集群的后端 web 沙箱转接到私有 MySQL。初始化器核对 Addon 来源、规格和状态、运行实例的连接信息、实际库名与版本，在同一 MySQL 连接中持有命名锁。空库执行 `docs/schema-mysql.sql` 中的 17 表基线与种子，已有全部基线表时跳过；部分表或中断的 DDL 会报错并保留现场。已有表名的检查不验证列级迁移。后端 `ddl-auto=none`，历史增量 SQL 需逐条审核。只有用户表为空时才创建项目默认管理员，已有用户、密码和权限都会保留。

独立 MySQL / Compose 继续使用显式连接模式，密码由终端隐藏输入。

```bash
python3 docker/miren-init-db.py --standalone --host 127.0.0.1 --port 3306 --database uigpt --user uigpt
```

## 日常更新、验收、日志和回滚

以下示例以 local 为目标。远程日常操作须显式将 `C` 设置为 `tencent-cloud`。

```bash
C=local
m() { env -i HOME="$HOME" PATH="$PATH" miren "$@"; }
# 选择集群后，更新两端或仅运行其中一条单端命令
python3 docker/miren-release.py -C "$C" deploy
# python3 docker/miren-release.py -C "$C" deploy --only frontend
# python3 docker/miren-release.py -C "$C" deploy --only backend

m app status -C "$C" -a uigpt-frontend
m app status -C "$C" -a uigpt-backend
m logs -C "$C" -a uigpt-frontend --last 10m
m logs -C "$C" -a uigpt-backend --service web --last 10m
m sandbox top -C "$C" --system
```

腾讯云域名审核通过、DNS 生效并完成授权发布后，用公有 CA 校验证书、SPA 和同源 API。

```bash
curl -fsS -o /dev/null -w '%{http_code}\n' https://ui.yeung.cloud/login
curl -fsS https://ui.yeung.cloud/api/register/options
curl -fsS https://ui-api.yeung.cloud/api/register/options
```

在 local 使用开发证书的 SAN `localhost` 建立 TLS 连接，以 Host 选中具名路由。

```bash
curl --noproxy '*' --cacert "$LOCAL_CA" -H 'Host: uigpt.localhost' https://localhost/api/register/options
```

回滚时沿用上面的集群选择，先查看历史，再在交互菜单选择该 App 的已知正常版本。

```bash
APP=uigpt-backend
m app history -C "$C" -a "$APP" --versions
m app rollback -C "$C" -a "$APP"
m app status -C "$C" -a "$APP"
```

应用回滚新增一条部署记录并使用该历史配置绑定的 Secret 版本。数据库、域名和外部供应商凭据的生命周期独立；选择与当前库结构、路由、证书以及外部凭据相容的版本。首次远程验收时还需通过浏览器验证修改管理员初始密码、登录/退出、刷新受保护的 SPA 深链，并在对话页确认 SSE 分帧到达及结束事件。[回滚](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/deployment.md#rollback) · [Secret 版本语义](https://github.com/mirendev/runtime/blob/v0.18.0/docs/docs/secrets.md)

## 验证范围

本次 Secret 初始化适配通过 23 项离线回归，覆盖新库和密文恢复、筛选路径、跳过已存在项、失败续跑及锁竞争。另用合成凭据和真实伪终端验证了关闭回显、通过管道传值和屏蔽子进程输出。本次只从真实集群读取 Secret 元数据。

上次域名调整通过 14 项离线发布测试。对现有 local 执行只读发布预检成功，使用现有受信证书访问登录页、同源 API 和后端具名路由均返回 HTTP 200。

上次 local 完整发布的前端版本为 `mPg`、后端为 `6Av`，前后端各一个运行实例。后端首次发布在访问 MySQL 镜像清单时遇到 EOF，单独重试成功，Miren 复用了原运行沙箱。通过校验证书的 HTTPS 同源入口，管理页深链、登录、退出、旧令牌失效、MySQL 8.4.10 和 Valkey 8.1.12 认证均通过。真实 SSE 收到 51 个增量和结束事件。重复初始化保留了原有 17 张表和管理员。与发布前相比，原有两个 Addon 标识和八个既有 UIGPT Secret 的版本一致。

此前对 tencent-cloud 的只读检查已核实版本和规格。本次 Secret 核查结果见上文的初始化说明。`yeung.cloud` 在审核中，两个公网域名的解析、证书签发和 HTTPS 访问待域名就绪并获准发布后验收。远端首次构建的资源峰值和 Addon 分配也在该发布窗口核实。
