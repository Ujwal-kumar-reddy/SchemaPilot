from uuid import uuid4

import pytest

from app.intelligence.extract import InputFile, extract_schema
from app.migration import sandbox
from app.migration.planner import generate, seed
from app.migration.sql import Unsupported, compile_sql
from app.migration.validation import generate_checks, validate
from app.settings import Settings

BASE = """
CREATE TABLE parent (id integer CONSTRAINT parent_pk PRIMARY KEY, legacy text);
CREATE TABLE child (id integer, CONSTRAINT child_fk FOREIGN KEY (id) REFERENCES parent(id));
CREATE INDEX child_old ON child(id);
CREATE TABLE retained_cache (name text);
"""
TARGET = """
CREATE TABLE parent (id bigint CONSTRAINT parent_pk PRIMARY KEY, extra text);
CREATE TABLE child (id bigint, CONSTRAINT child_fk FOREIGN KEY (id) REFERENCES parent(id));
CREATE UNIQUE INDEX child_new ON child(id);
CREATE TABLE change_log (name text DEFAULT 'new');
"""


def doc(sql):
    return extract_schema([InputFile(uuid4(), "schema.sql", "sql", sql.encode())])


def test_generates_ordered_forward_and_structural_rollback():
    before, after = doc(BASE), doc(TARGET)
    script = generate(before, after)
    assert script.sql == generate(before, after).sql
    assert script.sql.index('DROP CONSTRAINT "child_fk"') < script.sql.index('ALTER COLUMN "id" TYPE bigint')
    assert script.sql.index('CREATE UNIQUE INDEX') < script.sql.index('ADD CONSTRAINT "child_fk"')
    assert script.sql == ";\n".join(op.sql for op in compile_sql(script.sql)) + ";\n"
    inverse = generate(after, before)
    report = validate(before, after, script.sql, inverse.sql)
    assert report.status == "passed", report
    assert report.compiled_rollback and report.compiled_sql
    assert all(check.result == "not_run" for check in report.tests)
    assert sum(item.rule_id == "POTENTIAL_DATA_LOSS" for item in report.findings) >= 3
    assert "CASCADE" not in script.sql


@pytest.mark.parametrize("statement", [
    "CREATE TABLE x AS SELECT 1", "COPY public.x TO PROGRAM 'fixture'", "SET search_path = pg_catalog",
    "CREATE TABLE x(id public.customtype)", "ALTER TABLE public.x DROP COLUMN y CASCADE",
    "CREATE TABLE pg_catalog.x(id int)", "CREATE TABLE x(id int DEFAULT current_user)",
    "DO $$ BEGIN NULL; END $$", "CREATE INDEX t ON x (lower(col))",
    "ALTER TABLE x ALTER COLUMN id TYPE text USING pg_read_file('fixture')",
    "CREATE TABLE x (id int); SELECT 1", "CREATE TABLE x (", "/* nested /* comment */ */ CREATE TABLE x(id int)",
])
def test_rejects_unsupported_or_incomplete_sql_before_connection(monkeypatch, statement):
    monkeypatch.setattr(sandbox, "connect_control", lambda _: pytest.fail("Unexpected connection"))
    with pytest.raises(Unsupported):
        sandbox.sandbox_validation(object(), doc(BASE), doc(TARGET), statement, None, [])


def test_lit_quoting_and_static_schema_errors():
    compiled = compile_sql("CREATE TABLE sample (item text DEFAULT 'a'';b');")
    assert len(compiled) == 1 and "'a'';b'" in compiled[0].sql
    before = doc("CREATE TABLE t (id int PRIMARY KEY);")
    after = doc("CREATE TABLE t (id int PRIMARY KEY, next text);")
    assert validate(before, after, "ALTER TABLE t ADD COLUMN other text;").status == "failed"
    broken = doc("CREATE TABLE t (id int PRIMARY KEY, n int REFERENCES missing(id));")
    report = validate(before, broken, "ALTER TABLE t ADD COLUMN n int; ALTER TABLE t ADD FOREIGN KEY(n) REFERENCES missing(id);")
    assert report.status == "failed" and any(item.rule_id == "SCHEMA_DEPENDENCY" for item in report.findings)
    unsupported = doc("CREATE TABLE t (id serial PRIMARY KEY);")
    with pytest.raises(Unsupported):
        seed(unsupported)
    with pytest.raises(Unsupported, match="human-authored cast"):
        generate(before, doc("CREATE TABLE t (id text PRIMARY KEY);"))


@pytest.fixture
def dedicated():
    config = sandbox.configuration(Settings())
    if config is None:
        pytest.skip("Configure the dedicated PostgreSQL sandbox DSNs")
    return config


def owned_disposables(config):
    with sandbox.connect_control(config) as control:
        return control.execute("SELECT datname FROM pg_database WHERE datname ~ '^sp_migration_[0-9a-f]{32}$'").fetchall()


def test_real_sandbox_matches_catalog_rolls_back_and_cleans(dedicated):
    before, after = doc(BASE), doc(TARGET)
    existing = owned_disposables(dedicated)
    successful = sandbox.sandbox_validation(dedicated, before, after, generate(before, after).sql,
                                            generate(after, before).sql, generate_checks(before, after))
    assert successful.status == "passed", successful
    assert successful.executed and successful.target_matches and successful.rollback == "passed" and successful.cleaned_up
    assert {row.result for row in successful.tests if row.kind != "compatibility"} == {"passed"}
    assert next(row for row in successful.tests if row.kind == "compatibility").result == "not_run"
    failed = sandbox.sandbox_validation(dedicated, before, after, "", None, generate_checks(before, after))
    assert failed.status == "failed" and failed.target_matches is False and failed.cleaned_up
    assert owned_disposables(dedicated) == existing


def test_real_postgresql_timeout_is_reported_and_disposables_removed(dedicated, monkeypatch):
    before, after = doc(BASE), doc(TARGET)
    existing = owned_disposables(dedicated)
    original = sandbox.execute_statements
    calls = 0

    def delay_one_stage(db, operations, deadline):
        nonlocal calls
        calls += 1
        if calls == 3:
            # Fixed harness probe for server-side settings, never part of a migration input.
            db.execute("SELECT pg_sleep(3)")
        original(db, operations, deadline)

    monkeypatch.setattr(sandbox, "execute_statements", delay_one_stage)
    result = sandbox.sandbox_validation(dedicated, before, after, generate(before, after).sql, None, [])
    assert result.status == "failed" and result.cleaned_up, result
    assert any(item.rule_id == "SANDBOX_TIMEOUT" for item in result.findings)
    assert owned_disposables(dedicated) == existing


def test_rejects_application_database_address_and_privileged_execution_account():
    from psycopg.conninfo import make_conninfo

    params = {"host": "localhost", "port": "5432", "dbname": sandbox.CONTROL}
    provision = make_conninfo(**params, user=sandbox.PROVISIONER, password="private-one")
    executor = make_conninfo(**params, user=sandbox.EXECUTOR, password="private-two")
    assert sandbox.configuration(Settings(postgres_host="127.0.0.1", postgres_port=5432,
                                          sandbox_provision_dsn=provision, sandbox_execution_dsn=executor)) is None
    assert sandbox.configuration(Settings(sandbox_provision_dsn=provision, sandbox_execution_dsn=provision)) is None
