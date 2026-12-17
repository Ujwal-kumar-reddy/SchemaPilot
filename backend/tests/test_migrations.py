from sqlalchemy import inspect


def test_migration_upgrade_downgrade_and_reupgrade(postgres_schema, migrate):
    migrate("upgrade", "head")
    inspector = inspect(postgres_schema)
    assert set(inspector.get_table_names()) == {
        "users", "sessions", "auth_rate_limits", "alembic_version",
        "repositories", "repository_files", "github_grants", "schema_snapshots", "risk_analyses", "investigations",
        "migration_drafts", "migration_versions", "schema_comparisons",
    }
    assert {item["name"] for item in inspector.get_unique_constraints("users")} == {"uq_users_email"}
    assert {item["name"] for item in inspector.get_indexes("sessions")} == {
        "ix_sessions_expires_at", "ix_sessions_user_id",
    }
    assert inspector.get_foreign_keys("sessions")[0]["options"]["ondelete"] == "CASCADE"
    assert inspector.get_foreign_keys("investigations")[0]["options"]["ondelete"] == "CASCADE"
    migrate("check")
    migrate("downgrade", "0005_investigations")
    assert not {"migration_drafts", "migration_versions"} & set(inspect(postgres_schema).get_table_names())
    assert "investigations" in inspect(postgres_schema).get_table_names()
    migrate("downgrade", "0004_risk")
    assert "investigations" not in inspect(postgres_schema).get_table_names()
    assert "risk_analyses" in inspect(postgres_schema).get_table_names()
    migrate("downgrade", "0003_schema")
    assert "risk_analyses" not in inspect(postgres_schema).get_table_names()
    migrate("downgrade", "0002_ingestion")
    assert "schema_snapshots" not in inspect(postgres_schema).get_table_names()
    migrate("downgrade", "0001_auth")
    assert set(inspect(postgres_schema).get_table_names()) == {"users", "sessions", "auth_rate_limits", "alembic_version"}
    migrate("upgrade", "head")

    migrate("downgrade", "base")
    assert set(inspect(postgres_schema).get_table_names()) == {"alembic_version"}

    migrate("upgrade", "head")
    assert "users" in inspect(postgres_schema).get_table_names()
