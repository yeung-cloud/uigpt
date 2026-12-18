"""Generate SQL for offline review with python -m veylo.domain.schema. No DB connection."""
from sqlalchemy import select
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from veylo.domain.database import Base
from veylo.domain.models import Operation

VERSION = 20261218


def offline_sql():
    dialect = postgresql.dialect()
    statements = ["BEGIN"]
    for table in Base.metadata.sorted_tables:
        statements.append(str(CreateTable(table, if_not_exists=True).compile(dialect=dialect)).strip())
        for idx in sorted(table.indexes, key=lambda i: i.name):
            statements.append(str(CreateIndex(idx, if_not_exists=True).compile(dialect=dialect)))
    additions = {
        "users": ["verified BOOLEAN NOT NULL DEFAULT FALSE", "token_version INTEGER NOT NULL DEFAULT 0"],
        "agent_runs": ["tariff JSON NOT NULL DEFAULT '{}'"],
        "automation_schedules": [],
    }
    for table, columns in additions.items():
        for column in [*columns, "source VARCHAR(12) NOT NULL DEFAULT 'platform'"]:
            statements.append(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column}")
    for table, column in [("credit_accounts", "balance"), ("credit_accounts", "held"),
                          ("credit_ledger", "amount"), ("tool_calls", "credit_cost"),
                          ("approval_requests", "estimated_credits")]:
        statements.append(f"ALTER TABLE {table} ALTER COLUMN {column} TYPE NUMERIC(22, 6)")
    statements.extend([
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_normal_email ON users (lower(trim(email)))",
        f"""INSERT INTO operations (id, value, version) VALUES ('schema', '{{}}', {VERSION})
ON CONFLICT (id) DO UPDATE SET version = EXCLUDED.version WHERE operations.version < EXCLUDED.version""",
        "COMMIT",
    ])
    return ";\n".join(statements) + ";\n"


async def check_version(engine):
    async with engine.connect() as conn:
        version = await conn.scalar(select(Operation.version).where(Operation.id == "schema"))
        if version != VERSION:
            raise RuntimeError("数据库版本不匹配，拒绝启动")


if __name__ == "__main__":
    print(offline_sql())
