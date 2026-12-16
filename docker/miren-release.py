"""Publish UIGPT's two Miren apps serially to an explicit cluster (Python 3.11+)."""

import argparse
from contextlib import contextmanager
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess
import sys
import tomllib
import warnings

ROOT = Path(__file__).resolve().parents[1]
APPS = ("frontend", "backend")  # On an empty cluster the first app gets the default route.
TENCENT_DOMAIN = "yeung.cloud"
JWT = "uigpt/jwt"
MODEL_KEY = "uigpt/model-key-master"
BUSINESS_SECRETS = (JWT, MODEL_KEY, "uigpt/apiyi", "uigpt/cos-id", "uigpt/cos-key", "uigpt/cos-bucket", "uigpt/cos-region")

CLI_ENV = {key: os.environ[key] for key in ("HOME", "PATH")}


def miren(cluster, *command, metadata=False):
    args = ["miren", *command, "-C", cluster]
    if metadata:
        # env list may contain plain values. Only inspect names and sources in memory.
        result = subprocess.run([*args, "--json"], cwd=ROOT, env=CLI_ENV, check=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
        return json.loads(result.stdout)
    subprocess.run(args, cwd=ROOT, env=CLI_ENV, check=True, stdin=subprocess.DEVNULL)


def app_config(directory):
    with (ROOT / directory / ".miren" / "app.toml").open("rb") as source:
        return tomllib.load(source)


def secret_paths(cluster):
    rows = miren(cluster, "secret", "list", metadata=True) or []
    return {s["path"]: any(v["current"] and v["state"] == "enabled" for v in s["versions"]) for s in rows}


def required_secret_paths():
    return list(dict.fromkeys(e["ref"] for directory in APPS for e in app_config(directory)["env"]
                              if e.get("backend") == "cluster"))


def secret_status(cluster):
    stored = secret_paths(cluster)
    paths = required_secret_paths()
    for path in paths:
        state = "缺失" if path not in stored else ("已启用" if stored[path] else "已有但未启用")
        print(f"{path}  {state}")
    enabled = sum(bool(stored.get(path)) for path in paths)
    summary = f"{cluster} 已启用 {enabled}/{len(paths)} 项所需 Secret"
    if enabled < len(paths):
        raise ValueError(summary)
    print(summary)


def preflight(cluster, directories):
    version = miren(cluster, "version", "--server", metadata=True)
    if not version["server"]["ready"] or any(version[k]["version"] != "v0.18.0" for k in ("cli", "server")):
        raise ValueError("本发布入口要求 CLI 和就绪的服务端均为 v0.18.0")
    apps = {a["name"] for a in miren(cluster, "app", "list", metadata=True) or []}
    stored = secret_paths(cluster)
    catalog = {a["name"]: a["variants"] for a in miren(cluster, "addon", "list-available", metadata=True) or []}
    missing = set()
    for directory in directories:
        config = app_config(directory)
        app = config["name"]
        planned = config.get("addons", {})
        for name, spec in planned.items():
            if spec["variant"] not in catalog.get(name, []):
                raise ValueError(f"{cluster} 缺少 {name} 的 {spec['variant']} 规格")
        env = config["env"]
        missing.update(e["ref"] for e in env if e.get("backend") == "cluster" and not stored.get(e["ref"]))
        if app in apps:
            associated = miren(cluster, "addon", "list", "-a", app, metadata=True) or []
            for addon in associated:
                name = addon["name"]
                # v0.18 reconciles removals when the app manifest has an addons section.
                if "addons" in config and (name not in planned or
                        any(addon[k] != planned[name][k] for k in ("variant", "version"))):
                    raise ValueError(f"{app} 的已有 {name} 与清单不符，停止发布以保留数据")
                if name in planned and addon["status"] != "active":
                    raise ValueError(f"{app} 的 {name} 状态为 {addon['status']}，请先核查")
            declared = {e["key"] for e in env}
            for e in miren(cluster, "env", "list", "-a", app, metadata=True) or []:
                name = e["name"]
                if e["source"] == "manual" and (name in declared or
                        (directory == "backend" and name.startswith(("MYSQL_", "REDIS_")))):
                    raise ValueError(f"{app} 的手工环境变量 {name} 会覆盖部署配置，请核对来源")
        if "miren-mysql" in planned and planned["miren-mysql"]["variant"] == "shared":
            required = planned["miren-mysql"]["version"]
            for other in sorted(apps - {app}):
                for addon in miren(cluster, "addon", "list", "-a", other, metadata=True) or []:
                    if (addon["name"], addon["variant"]) == ("miren-mysql", "shared") and addon["version"] != required:
                        raise ValueError(f"集群已有其他版本的共享 MySQL，无法共用 MySQL {required} 池")
        miren(cluster, "deploy", "-d", directory, "--analyze")
    if missing:
        raise ValueError("目标集群缺少已启用的 Secret 路径：" + "、".join(sorted(missing)))
    print(f"{cluster} 发布前检查通过", flush=True)


def route_hosts(cluster, domain):
    prefix = "uigpt"
    if cluster == "tencent-cloud":
        if domain is not None and domain != TENCENT_DOMAIN:
            raise ValueError(f"tencent-cloud 的部署基域为 {TENCENT_DOMAIN}")
        domain = TENCENT_DOMAIN
        prefix = "ui"
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    api_host = f"{prefix}-api.{domain}"
    if not re.fullmatch(rf"{label}(?:\.{label})*", domain) or len(api_host) > 253:
        raise ValueError("--domain 需要小写 DNS 域名，不含协议、端口或星号")
    return {"uigpt-backend": api_host, "uigpt-frontend": f"{prefix}.{domain}"}


def prompt_secret(path):
    hint = "请输入加密已有模型数据时使用的原密钥" if path == MODEL_KEY else "请输入原密码库或供应商提供的值"
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass(f"{path}（{hint}，输入隐藏）: ")
        except (getpass.GetPassWarning, EOFError):
            raise ValueError(f"{path} 需要可关闭回显的交互终端") from None
    if not value.strip() or any(ch in value for ch in "\r\n\0"):
        raise ValueError(f"{path} 需要非空的单行值")
    try:
        return value.encode("utf-8")
    except UnicodeError:
        raise ValueError(f"{path} 输入的字符无法编码") from None


@contextmanager
def secret_init_lock(cluster):
    # This empty file is a stable lock inode across checkouts on one machine.
    # Keep it after unlock so a waiting initializer cannot lock a different inode.
    lock_path = Path("/tmp") / f"uigpt-miren-secrets-{os.getuid()}-{cluster}.lock"
    fd = os.open(lock_path, os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or not stat.S_ISREG(info.st_mode):
            raise ValueError("初始化锁文件属性异常")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(f"{cluster} 已有 Secret 初始化进程运行") from None
        yield
    finally:
        os.close(fd)


def prepare_secrets(args):
    api_host = route_hosts(args.cluster, args.domain)["uigpt-backend"]
    if args.cluster == "tencent-cloud" and args.tls_name not in (None, api_host):
        raise ValueError(f"tencent-cloud 的 TLS 校验名应为 {api_host}")
    tls_name = args.tls_name or api_host
    # TLS uses an exact DNS name, including localhost for the local certificate.
    label = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    if len(tls_name) > 253 or not re.fullmatch(rf"{label}(?:\.{label})*", tls_name):
        raise ValueError("TLS 名称应为证书所覆盖的确切主机名")
    paths = list(dict.fromkeys(args.only)) if args.only else required_secret_paths()
    stored = secret_paths(args.cluster)
    for path in paths:
        if path in stored and not stored[path]:
            raise ValueError(f"{path} 已存在但未启用，请核对该集群 Secret 的版本")
    missing = [path for path in paths if path not in stored]
    if MODEL_KEY in missing and args.database_mode is None:
        raise ValueError(f"缺少 {MODEL_KEY}，请指定 --database-mode new（全新空库）或 restore（使用原主密钥）")

    ca = b"system"
    if "uigpt/backend-ca" in missing and args.ca_file:
        ca = args.ca_file.read_bytes()
        if b"PRIVATE KEY" in ca or not re.fullmatch(rb"(?:\s*-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\s]+-----END CERTIFICATE-----\s*)+", ca):
            raise ValueError("--ca-file 只接受公有 PEM 证书链")
        ssl.create_default_context(cadata=ca.decode("ascii"))
    supplied = {"uigpt/backend-vhost": api_host.encode(), "uigpt/backend-tls-name": tls_name.encode(),
                "uigpt/backend-ca": ca}
    generated = {JWT, MODEL_KEY} if args.database_mode == "new" else {JWT}
    interactive = [p for p in missing if p not in supplied and p not in generated]
    if interactive and not sys.stdin.isatty():
        raise ValueError(f"{'、'.join(interactive)} 需要在交互终端安全输入")
    for path in paths:
        if path in stored:
            print(f"保留 {path}", flush=True)
            continue
        if path in generated:
            value = secrets.token_urlsafe(48).encode()
        elif path in supplied:
            value = supplied[path]
        else:
            value = prompt_secret(path)
        # Recheck after any prompt. v0.18.0 Set has no create-only precondition.
        current = secret_paths(args.cluster)
        if path in current:
            if not current[path]:
                raise ValueError(f"{path} 已存在但未启用，已停止")
            print(f"保留 {path}", flush=True)
            continue
        cmd = ["miren", "secret", "set", "-C", args.cluster, path, "--value", "@/dev/stdin"]
        try:
            subprocess.run(cmd, cwd=ROOT, env=CLI_ENV, input=value, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            raise ValueError(f"{path} 写入未得到成功确认，请检查 secret-status 后重跑同一条初始化命令") from None
        print(f"已创建 {path}", flush=True)


def configure_routes(cluster, domain):
    # Use exact names under wildcard DNS. Never take over an existing route.
    desired = route_hosts(cluster, domain)
    current = {r["host"]: r for r in miren(cluster, "route", "list", metadata=True) or []}
    apps = {a["name"] for a in miren(cluster, "app", "list", metadata=True) or []}
    for app, host in desired.items():
        if app not in apps:
            raise ValueError(f"目标集群缺少 {app}，请先部署")
        route = current.get(host)
        if route and (route["app"] != "app/" + app or route["service"] != "web"):
            raise ValueError(f"{host} 已分配给其他应用或服务，保留原路由")
    for app, host in desired.items():
        if host not in current:
            miren(cluster, "route", "set", "-a", app, host)
        if current.get(host, {}).get("request_timeout") != "10m":
            miren(cluster, "route", "timeout", host, "10m")
        print(f"{cluster} {host} → {app}/web（10m）", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("-C", "--cluster", required=True, action="append", choices=("local", "tencent-cloud"))
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("check", "deploy"):
        cmd = sub.add_parser(name, help="只读核查" if name == "check" else "先核查，再串行发布")
        cmd.add_argument("--only", choices=APPS, help="仅处理一个应用")
    domain_help = f"local 显式指定基域；tencent-cloud 固定为 {TENCENT_DOMAIN}，可省略"
    sub.add_parser("secret-status", help="只读检查清单引用的全部 Secret 路径及启用状态")
    setup = sub.add_parser("secrets", allow_abbrev=False, help="仅初始化目标集群缺失的 Secret，支持中断后重跑")
    setup.add_argument("--domain", help=domain_help)
    setup.add_argument("--tls-name", help="本地可指定证书名称；腾讯云使用 API 域名")
    setup.add_argument("--ca-file", type=Path, help="可信的公有 PEM 证书链，默认使用系统 CA")
    mode = setup.add_mutually_exclusive_group()
    mode.add_argument("--database-mode", choices=("new", "restore"), help="新库独立生成模型主密钥，恢复密文须输入原密钥")
    mode.add_argument("--generate-keys", dest="database_mode", action="store_const", const="new",
                      help="--database-mode new 的兼容写法，仅用于全新数据库")
    setup.add_argument("--only", action="append", choices=BUSINESS_SECRETS, metavar="业务Secret路径",
                       help="只初始化指定的业务 Secret，可重复；默认检查全部清单引用")
    routes = sub.add_parser("routes", help="首次安装或更换域名时设置两条具名路由")
    routes.add_argument("--domain", help=domain_help)
    args = parser.parse_args()
    if len(args.cluster) != 1:
        parser.error("请明确指定一个目标集群")
    args.cluster = args.cluster[0]
    if args.action == "secret-status":
        secret_status(args.cluster)
        return
    if args.action in ("secrets", "routes") and args.cluster == "local" and args.domain is None:
        parser.error("local 需要显式指定 --domain")
    if args.action == "secrets":
        try:
            with secret_init_lock(args.cluster):
                prepare_secrets(args)
        except KeyboardInterrupt:
            sys.exit("Secret 初始化已中断，可用原命令续跑")
        return
    if args.action == "routes":
        configure_routes(args.cluster, args.domain)
        return
    directories = (args.only,) if args.only else APPS
    preflight(args.cluster, directories)
    if args.action == "deploy":
        for directory in directories:
            print(f"发布 {args.cluster} / uigpt-{directory}", flush=True)
            miren(args.cluster, "deploy", "-d", directory, "--yes", "--quiet")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
