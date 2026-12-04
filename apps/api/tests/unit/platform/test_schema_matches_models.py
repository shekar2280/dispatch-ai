import re
from pathlib import Path

import app.models  # noqa: F401
from app.core.database import Base

MIGRATIONS = Path(__file__).resolve().parents[5] / "supabase" / "migrations"
NON_COLUMN_PREFIXES = ("primary", "foreign", "check", "unique", "constraint")


def _schema_columns() -> dict[str, set[str]]:
    sql = "\n".join(path.read_text(encoding="utf-8") for path in sorted(MIGRATIONS.glob("*.sql"))).replace("\r", "")
    tables = {}
    for match in re.finditer(r"create table (\w+) \((.*?)\n\);", sql, re.S | re.I):
        columns = set()
        for line in match.group(2).split("\n"):
            line = re.sub(r"--.*$", "", line).strip()
            column = re.match(r"^([a-z_][a-z0-9_]*)\s+\S", line, re.I)
            if column and column.group(1).lower() not in NON_COLUMN_PREFIXES:
                columns.add(column.group(1).lower())
        tables[match.group(1).lower()] = columns
    for match in re.finditer(r"alter table (\w+) add column (?:if not exists )?(\w+)", sql, re.I):
        tables.setdefault(match.group(1).lower(), set()).add(match.group(2).lower())
    return tables


def test_migrations_exist():
    assert list(MIGRATIONS.glob("*.sql"))


def test_every_model_table_and_column_exists_in_migrations():
    schema = _schema_columns()
    models = {name: {column.name for column in table.columns} for name, table in Base.metadata.tables.items()}
    assert set(models) == set(schema)
    for table in models:
        assert models[table] == schema[table], table
