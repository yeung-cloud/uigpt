"""Initialize UIGPT on the explicitly selected Miren cluster or standalone MySQL 8 database."""

import argparse
from contextlib import contextmanager, ExitStack
import getpass
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import warnings


SCHEMA = Path(__file__).resolve().parents[1] / "docs/schema-mysql.sql"
BACKEND_APP = "uigpt-backend"
MYSQL_FIELDS = ("MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD")
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_PASSWORD = "admin123"


def parse_target(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("-C", "--cluster", choices=("local", "tencent-cloud"), action="append",
                      help="目标 Miren 集群，每次必须显式指定一个")
    mode.add_argument("--standalone", action="store_true", help="手动指定独立 MySQL")
    parser.add_argument("--host", help="MySQL 主机")
    parser.add_argument("--port", type=int, help="MySQL TCP 端口")
    parser.add_argument("--database", help="已创建的 UIGPT 数据库")
    parser.add_argument("--user", help="MySQL 用户")
    args = parser.parse_args(argv)
    connection = (args.host, args.port, args.database, args.user)
    if args.cluster:
        if len(args.cluster) != 1:
            parser.error("一次只能指定一个目标集群")
        args.cluster = args.cluster[0]
        if any(value is not None for value in connection):
            parser.error("指定 MySQL 连接参数时须使用 --standalone")
    elif not all(connection) or not 1 <= args.port <= 65535:
        parser.error("--standalone 需要 --host、--port (1–65535)、--database 和 --user")
    return args


def standalone_password(args):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(f"MySQL 密码 ({args.user}@{args.host}:{args.port}/{args.database}): ")
        except (EOFError, getpass.GetPassWarning) as error:
            raise ValueError("请在可隐藏密码输入的终端中执行 --standalone") from error


def stop_relay(relay):
    if relay.poll() is None:
        relay.terminate()
    try:
        relay.wait(timeout=5)
    except subprocess.TimeoutExpired:
        relay.kill()
        relay.wait()


def mysql_addon_metadata(cluster, cli_env):
    target = ["-C", cluster, "--app", BACKEND_APP, "--json"]
    addons = json.loads(subprocess.check_output(["miren", "addon", "list", *target], env=cli_env))
    associations = [row for row in addons if row.get("name") == "miren-mysql"]
    if len(associations) != 1 or any(associations[0].get(k) != v for k, v in
                                     {"status": "active", "variant": "shared", "version": "8"}.items()):
        raise ValueError("目标应用需要一个 active 的 miren-mysql shared 8 Addon")

    config = json.loads(subprocess.check_output(["miren", "env", "list", *target], env=cli_env))
    values = {}
    for field in MYSQL_FIELDS:
        rows = [row for row in config if row.get("name") == field and row.get("service", "") in ("", "web")]
        if len(rows) != 1 or rows[0].get("source") != "addon" or not rows[0].get("value"):
            raise ValueError(f"目标应用的 {field} 缺少唯一的 Addon 来源，请检查环境变量覆盖")
        if field != "MYSQL_PASSWORD":  # The CLI masks the generated password.
            values[field] = rows[0]["value"]
    # The v0.18.0 shared provider derives the database name from the app name.
    if values["MYSQL_DATABASE"] != BACKEND_APP.replace("-", "_"):
        raise ValueError("MySQL Addon 库名与 UIGPT 后端应用不匹配")
    return values


@contextmanager
def mysql_session(target):
    with ExitStack() as resources:
        if target.cluster:
            miren_exec = ["miren", "sandbox", "exec", "-C", target.cluster,
                          "--app", BACKEND_APP, "--service", "web", "--", "sh", "-c"]
            cli_env = {k: os.environ[k] for k in ("HOME", "PATH")}
            metadata = mysql_addon_metadata(target.cluster, cli_env)
            field_args = " ".join(f'"${field}"' for field in MYSQL_FIELDS)
            raw = subprocess.check_output(
                miren_exec + [r"printf '%s\0' " + field_args],
                env=cli_env, stdin=subprocess.DEVNULL,
            )
            fields = raw.decode().split("\0")
            if len(fields) != len(MYSQL_FIELDS) + 1 or fields[-1] or not all(fields[:-1]):
                raise ValueError("后端缺少 MySQL Addon 凭据")
            runtime = dict(zip(MYSQL_FIELDS, fields[:-1]))
            if any(runtime[key] != value for key, value in metadata.items()):
                raise ValueError("运行实例的 MySQL 连接信息与当前 Addon 配置不一致，请检查部署状态")
            database, user, password = runtime["MYSQL_DATABASE"], runtime["MYSQL_USER"], runtime["MYSQL_PASSWORD"]
            # Miren clusters can use identical service IP ranges. Resolve the
            # destination inside the selected web sandbox, never on this host.
            directory = resources.enter_context(tempfile.TemporaryDirectory(prefix="uigpt-mysql-"))
            path = os.path.join(directory, "mysql.sock")
            listener = resources.enter_context(socket.socket(socket.AF_UNIX))
            listener.bind(path)
            listener.listen(1)
            listener.settimeout(10)
            endpoint = ["--protocol=SOCKET", "--socket", path]
        else:
            database, user, password = target.database, target.user, standalone_password(target)
            endpoint = ["--protocol=TCP", "--host", target.host, "--port", str(target.port)]

        cmd = ["mysql", "--no-defaults", "--no-login-paths", *endpoint, "--connect-timeout=10", "--skip-reconnect",
               "--batch", "--raw", "--unbuffered", "--skip-column-names", "--default-character-set=utf8mb4",
               "--user", user, "--database", database]
        client = resources.enter_context(subprocess.Popen(
            cmd, text=True, encoding="utf-8", stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env={"PATH": os.environ["PATH"], "MYSQL_PWD": password},
        ))
        try:
            if target.cluster:
                # With non-TTY file descriptors Miren exec streams raw bytes.
                # The single MySQL session retains the advisory lock across DDL.
                with listener.accept()[0] as peer:
                    relay = subprocess.Popen(miren_exec + ['exec nc "$1" "$2"', "uigpt-init",
                                                           metadata["MYSQL_HOST"], metadata["MYSQL_PORT"]],
                                             env=cli_env, stdin=peer, stdout=peer, stderr=subprocess.DEVNULL)
                resources.callback(stop_relay, relay)
                listener.close()
            yield client, database
        finally:
            client.stdin.close()
            if client.wait() != 0:
                raise RuntimeError("MySQL 初始化失败；保留已执行的 DDL 供核对")


def baseline():
    # The original script creates and selects the standalone Compose database.
    # Accept only its baseline DDL and seeds after that preamble.
    sql = SCHEMA.read_text(encoding="utf-8")
    _, marker, body = sql.partition("\nUSE uigpt;\n")
    if not marker:
        raise ValueError("建表脚本的选库语句已变更，请核对")
    body = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("--"))
    tables = []
    for statement in filter(None, (s.strip() for s in body.split(";"))):
        table = re.match(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)\s*\(", statement)
        if table:
            tables.append(table[1])
        elif not re.match(r"INSERT (?:IGNORE INTO chat_models|INTO knowledge_bases)\s*\(", statement):
            raise ValueError("建表脚本包含未经核对的 SQL，请人工审查")
    if not tables:
        raise ValueError("建表脚本为空")
    return body, tables


def query(client, sql):
    client.stdin.write(sql + ";\n")
    client.stdin.flush()
    line = client.stdout.readline()
    if not line:
        raise RuntimeError("MySQL 会话中止，请检查错误及现有表结构")
    return line.rstrip("\n")


def create_first_admin(client):
    if query(client, "SELECT EXISTS (SELECT 1 FROM users)") == "1":
        print("用户表已有账号，保留现有账号、密码及权限")
        return

    try:
        import bcrypt
    except ImportError as error:
        raise RuntimeError("首次创建管理员需要 Python bcrypt，请安装 python3-bcrypt 后重试") from error

    password_hash = bcrypt.hashpw(DEFAULT_ADMIN_PASSWORD.encode(), bcrypt.gensalt(rounds=10))
    # Hex literals keep the password hash and username independent of the MySQL SQL mode.
    # Recheck the empty table in the INSERT in case registration ran after the first read.
    client.stdin.write(
        "INSERT INTO users (username, password_hash, privilege) "
        f"SELECT X'{DEFAULT_ADMIN_USERNAME.encode().hex()}', X'{password_hash.hex()}', 2 "
        "WHERE NOT EXISTS (SELECT 1 FROM users);\n"
    )
    if query(client, "SELECT ROW_COUNT()") == "1":
        print(f"已创建默认超级管理员 {DEFAULT_ADMIN_USERNAME}")
    else:
        print("用户表已有账号，保留现有账号、密码及权限")


def main(argv=None):
    target = parse_target(argv)
    body, tables = baseline()
    with mysql_session(target) as (client, database):
        if query(client, "SELECT DATABASE()") != database or query(client, "SELECT VERSION()").split(".")[0] != "8":
            raise ValueError("当前连接与选定的 MySQL 8 数据库不符")
        if query(client, "SELECT GET_LOCK(SHA2(CONCAT('uigpt-schema:', DATABASE()), 256), 30)") != "1":
            raise RuntimeError("未获得初始化锁")
        count = "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema = DATABASE()"
        expected = ", ".join("'" + table + "'" for table in tables)
        matching = count + " AND table_type = 'BASE TABLE' AND table_name IN (" + expected + ")"
        if query(client, count) != "0":
            if int(query(client, matching)) != len(tables):
                raise ValueError("库中已有表且基线不完整，已停止；请检查现有结构和迁移记录")
            print(f"已有 {len(tables)} 张业务表，跳过建表和种子数据")
        else:
            client.stdin.write(body + "\n")
            if int(query(client, matching)) != len(tables):
                raise RuntimeError("初始化后业务表数量不符")
            print(f"MySQL 8 空库初始化成功，已核对 {len(tables)} 张业务表")
        create_first_admin(client)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(str(error))
