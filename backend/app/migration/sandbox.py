from dataclasses import dataclass, field
from ipaddress import ip_address
from time import monotonic
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from .planner import seed
from .schema import SandboxReport
from .sql import compile_sql
from .validation import issue

CONTROL = "schemapilot_sandbox_control"
PROVISIONER = "schemapilot_sandbox_provisioner"
EXECUTOR = "schemapilot_sandbox_executor"
SIGNATURE = "schemapilot-phase8-disposable-v1"
GUARD_QUERY = """
SELECT r.rolsuper OR r.rolcreaterole OR r.rolinherit OR r.rolreplication OR r.rolbypassrls
       OR EXISTS (SELECT 1 FROM pg_auth_members m WHERE m.member = r.oid), r.rolcreatedb, r.rolconnlimit
FROM pg_roles r WHERE r.rolname = current_user
"""
CATALOG_QUERIES = {
    "table": """SELECT c.relname, c.relkind, c.relpersistence FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r','p','v','m','f','S')
        ORDER BY c.relname""",
    "column": """SELECT c.relname, a.attname, format_type(a.atttypid,a.atttypmod), a.attnotnull,
        pg_get_expr(d.adbin,d.adrelid), a.attidentity, a.attgenerated
        FROM pg_attribute a JOIN pg_class c ON c.oid=a.attrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        LEFT JOIN pg_attrdef d ON d.adrelid=c.oid AND d.adnum=a.attnum
        WHERE n.nspname='public' AND c.relkind IN ('r','p') AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY c.relname,a.attnum""",
    "constraint": """SELECT c.relname, x.conname, pg_get_constraintdef(x.oid), x.convalidated
        FROM pg_constraint x JOIN pg_class c ON c.oid=x.conrelid JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' ORDER BY c.relname,x.conname""",
    "index": """SELECT c.relname, i.relname, pg_get_indexdef(i.oid), x.indisvalid
        FROM pg_index x JOIN pg_class c ON c.oid=x.indrelid JOIN pg_class i ON i.oid=x.indexrelid
        JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' ORDER BY c.relname,i.relname""",
}


class SandboxUnavailable(Exception):
    pass


@dataclass(frozen=True)
class SandboxConfig:
    provision: dict = field(repr=False)
    execution: dict = field(repr=False)


def host_key(host):
    value = host.casefold().rstrip(".")
    if value == "localhost":
        return "loopback"
    try:
        address = ip_address(value)
    except ValueError:
        return value
    return "loopback" if address.is_loopback else str(address)


def configuration(settings):
    allowed = {"host", "port", "dbname", "user", "password", "sslmode"}
    try:
        provision = conninfo_to_dict(settings.sandbox_provision_dsn.get_secret_value())
        execution = conninfo_to_dict(settings.sandbox_execution_dsn.get_secret_value())
    except (psycopg.Error, ValueError):
        return None
    for items, role in ((provision, PROVISIONER), (execution, EXECUTOR)):
        if (set(items) - allowed or items.get("dbname") != CONTROL or items.get("user") != role
                or not items.get("password") or not items.get("host") or not items.get("port")):
            return None
        if any(mark in items["host"] for mark in "/\\,<>") or not items["port"].isdigit():
            return None
    address = (host_key(provision["host"]), int(provision["port"]))
    application = settings.database_url
    if (address != (host_key(execution["host"]), int(execution["port"]))
            or address == (host_key(application.host or ""), application.port or 5432)
            or provision["password"] == execution["password"]):
        return None
    return SandboxConfig(provision, execution)


def connect(params, database, *, autocommit=False):
    return psycopg.connect(**(params | {"dbname": database}), autocommit=autocommit, connect_timeout=3,
                           options="-c statement_timeout=2000 -c lock_timeout=700 -c search_path=pg_catalog,public "
                                   "-c standard_conforming_strings=on -c idle_in_transaction_session_timeout=3500")


def verify_role(conn, createdb):
    row = conn.execute(GUARD_QUERY).fetchone()
    if not row or row[0] or row[1] != createdb or not 0 < row[2] <= 4:
        raise SandboxUnavailable("The sandbox role has unexpected privileges or resource limits.")


def connect_control(config):
    conn = connect(config.provision, CONTROL, autocommit=True)
    try:
        verify_role(conn, True)
        if conn.execute("SELECT signature FROM sandbox_guard.marker").fetchone() != (SIGNATURE,):
            raise SandboxUnavailable("The dedicated sandbox identity could not be verified.")
        if conn.execute("""SELECT 1 FROM pg_database
            WHERE datname NOT IN ('schemapilot_sandbox_control', 'postgres', 'template0', 'template1')
            AND datname !~ '^sp_migration_[0-9a-f]{32}$' LIMIT 1""").fetchone():
            raise SandboxUnavailable("The sandbox cluster contains a database outside the disposable allowlist.")
        return conn
    except Exception:
        conn.close()
        raise


def authorize_database(config, name):
    with connect(config.provision, name, autocommit=True) as owner:
        owner.execute(sql.SQL("REVOKE CONNECT, TEMP ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
        owner.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(name), sql.Identifier(EXECUTOR)))
        owner.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(EXECUTOR)))


def execute_statements(db, operations, deadline):
    for operation in operations:
        if monotonic() >= deadline:
            raise TimeoutError
        db.execute(operation.sql)


def catalog(db):
    return {kind: db.execute(query).fetchall() for kind, query in CATALOG_QUERIES.items()}


def matching_checks(checks, actual, expected):
    results = []
    for check in checks:
        if check.kind == "compatibility":
            results.append(check)
            continue
        if check.kind == "schema" or (check.kind == "constraint" and check.member is None):
            matches = actual == expected
        else:
            relevant = lambda records: [
                row for row in records[check.kind] if row[0] == check.relation
                and (check.kind == "table" or row[1] == check.member)
            ]
            target_rows = relevant(expected)
            matches = relevant(actual) == target_rows and bool(target_rows) == check.expected_present
        results.append(check.model_copy(update={"result": "passed" if matches else "failed"}))
    return results


def sandbox_validation(config, before, target, sql_text, rollback, checks):
    if config is None:
        return SandboxReport(status="unavailable", tests=checks, findings=[
            issue("SANDBOX_UNCONFIGURED", "error", "Dedicated sandbox credentials are unavailable.",
                  "Configure the separate sandbox PostgreSQL instance.")])
    # Always recompile all executable input before opening any connection.
    forward = compile_sql(sql_text)
    reverse = compile_sql(rollback) if rollback is not None else None
    baseline = compile_sql(seed(before).sql)
    destination = compile_sql(seed(target).sql)
    deadline = monotonic() + 28
    names = []
    control = None
    executed, cleaned = False, None
    target_matches = None
    rollback_status = "not_run"
    findings = []
    status = "failed"
    try:
        control = connect_control(config)
        if not control.execute("SELECT pg_try_advisory_lock(73144018)").fetchone()[0]:
            raise SandboxUnavailable("Another sandbox run is in progress.")
        for _ in range(2):
            name = "sp_migration_" + uuid4().hex
            names.append(name)
            control.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0 CONNECTION LIMIT 3").format(sql.Identifier(name)))
            authorize_database(config, name)
        with connect(config.execution, names[1]) as expected_db:
            verify_role(expected_db, False)
            execute_statements(expected_db, destination, deadline)
            expected = catalog(expected_db)
        with connect(config.execution, names[0]) as migrated:
            verify_role(migrated, False)
            execute_statements(migrated, baseline, deadline)
            original = catalog(migrated)
            execute_statements(migrated, forward, deadline)
            executed = bool(forward)
            actual = catalog(migrated)
            target_matches = actual == expected
            checks = matching_checks(checks, actual, expected)
            if not target_matches:
                categories = ", ".join(kind for kind in actual if actual[kind] != expected[kind])
                findings.append(issue("SANDBOX_TARGET", "error", f"Catalog differences remain in: {categories}.",
                                      "Review the generated and edited SQL against the target snapshot."))
            elif reverse is not None:
                rollback_status = "failed"
                execute_statements(migrated, reverse, deadline)
                rollback_status = "passed" if catalog(migrated) == original else "failed"
                if rollback_status == "failed":
                    findings.append(issue("SANDBOX_ROLLBACK", "error", "The rollback did not restore the baseline catalog.",
                                          "Review rollback structure and recovery requirements."))
            status = "passed" if target_matches and rollback_status != "failed" else "failed"
    except SandboxUnavailable as error:
        status = "unavailable"
        findings.append(issue("SANDBOX_UNAVAILABLE", "error", str(error), "Check the dedicated sandbox configuration."))
    except (psycopg.Error, TimeoutError) as error:
        state = getattr(error, "sqlstate", None)
        rule = "SANDBOX_TIMEOUT" if state in {"57014", "55P03"} or isinstance(error, TimeoutError) else "SANDBOX_EXECUTION"
        findings.append(issue(rule, "error", "PostgreSQL rejected the run or its execution budget was exceeded"
                              + (f" (SQLSTATE {state})." if state else "."),
                              "Review the SQL and verify the dedicated sandbox configuration and limits."))
    finally:
        if names:
            cleaned = True
            for name in reversed(names):
                try:
                    control.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
                except psycopg.Error:
                    try:
                        with connect_control(config) as retry:
                            retry.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
                    except (psycopg.Error, SandboxUnavailable):
                        cleaned = False
            if not cleaned:
                status = "cleanup_failed"
                findings.append(issue("SANDBOX_CLEANUP", "error", "An isolated database could not be removed.",
                                      "Ask the sandbox operator to clean the disposable databases after confirming no run is active."))
        if control is not None:
            control.close()
    return SandboxReport(status=status, tests=checks, executed=executed, target_matches=target_matches,
                         rollback=rollback_status, cleaned_up=cleaned, findings=findings)
