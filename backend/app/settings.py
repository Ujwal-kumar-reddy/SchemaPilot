from typing import Literal
from urllib.parse import urlsplit
import re

from cryptography.fernet import Fernet
from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL, make_url
from sqlalchemy.exc import ArgumentError


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)

    app_environment: Literal["development", "production"] = "development"
    render_deployment: bool = False
    render_external_url: str = ""
    render_run_migrations: bool = True
    postgres_dsn: SecretStr = Field(default=SecretStr(""), validation_alias=AliasChoices("DATABASE_URL", "postgres_dsn"))
    migration_dsn: SecretStr = Field(default=SecretStr(""), validation_alias="MIGRATION_DATABASE_URL")
    postgres_host: str = "127.0.0.1"
    postgres_port: int = Field(default=5432, ge=1, le=65535)
    postgres_db: str = "schemapilot"
    postgres_user: str = "schemapilot"
    postgres_password: SecretStr = SecretStr("schemapilot_local")
    postgres_sslmode: Literal["prefer", "require", "verify-full"] = "prefer"
    postgres_sslrootcert: str = ""
    postgres_pool_size: int = Field(default=5, ge=1, le=30)
    postgres_max_overflow: int = Field(default=10, ge=0, le=30)
    auth_origins: str = "http://127.0.0.1:8080,http://localhost:8080,http://127.0.0.1:5173,http://localhost:5173"
    auth_cookie_secure: bool = True
    auth_session_seconds: int = Field(default=43200, ge=60, le=604800)
    auth_rate_window_seconds: int = Field(default=900, ge=60, le=3600)
    ingest_max_file_bytes: int = Field(default=1_048_576, ge=1, le=4_194_304)
    ingest_max_upload_bytes: int = Field(default=8_388_608, ge=1, le=33_554_432)
    ingest_max_expanded_bytes: int = Field(default=16_777_216, ge=1, le=67_108_864)
    ingest_max_entries: int = Field(default=500, ge=1, le=2000)
    ingest_max_ratio: int = Field(default=100, ge=1, le=250)
    ingest_user_max_repositories: int = Field(default=25, ge=1, le=100)
    ingest_user_max_bytes: int = Field(default=104_857_600, ge=1, le=1_073_741_824)
    github_client_id: str = ""
    github_client_secret: SecretStr = SecretStr("")
    github_callback_url: str = ""
    github_token_key: SecretStr = SecretStr("")
    ml_experimental_enabled: bool = False
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = Field(default="", max_length=120, pattern=r"^[A-Za-z0-9][A-Za-z0-9_./:-]*$|^$")
    groq_timeout_seconds: float = Field(default=8, ge=2, le=12)
    investigation_per_minute: int = Field(default=3, ge=1, le=10)
    investigation_embeddings: Literal["word-hash.v1", "char-hash.v1"] = "word-hash.v1"
    sandbox_provision_dsn: SecretStr = SecretStr("")
    sandbox_execution_dsn: SecretStr = SecretStr("")

    @property
    def github_configured(self) -> bool:
        return bool(self.github_client_id)

    @model_validator(mode="after")
    def check_github_settings(self):
        values = (
            self.github_client_id, self.github_client_secret.get_secret_value(),
            self.github_callback_url, self.github_token_key.get_secret_value(),
        )
        if not any(values):
            return self
        if not all(values):
            raise ValueError("Configure all four GitHub App settings together")
        if self.github_callback_url not in {origin + "/github/callback" for origin in self.allowed_auth_origins}:
            raise ValueError("GITHUB_CALLBACK_URL must be the callback on an allowed frontend origin")
        try:
            Fernet(self.github_token_key.get_secret_value().encode())
        except (ValueError, TypeError):
            raise ValueError("GITHUB_TOKEN_KEY must be a Fernet key") from None
        return self

    @property
    def allowed_auth_origins(self) -> frozenset[str]:
        origins = self.auth_origins
        if self.render_deployment and "auth_origins" not in self.model_fields_set:
            origins = self.render_external_url
        return frozenset(origin.strip() for origin in origins.split(",") if origin.strip())

    @model_validator(mode="after")
    def check_auth_origins(self):
        if not self.allowed_auth_origins:
            raise ValueError("AUTH_ORIGINS must include at least one origin")
        for origin in self.allowed_auth_origins:
            try:
                parsed = urlsplit(origin)
                port = parsed.port
            except ValueError:
                raise ValueError("AUTH_ORIGINS must contain valid HTTP origins") from None
            local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or "*" in parsed.hostname
                or any(ord(char) < 33 or ord(char) > 126 for char in origin)
                or parsed.username is not None
                or (port is not None and port < 1)
                or origin != f"{parsed.scheme}://{parsed.netloc.lower()}"
            ):
                raise ValueError("AUTH_ORIGINS must contain exact HTTP origins without paths")
            if not local and (parsed.scheme != "https" or not self.auth_cookie_secure):
                raise ValueError("Non-loopback authentication requires HTTPS and secure cookies")
        return self

    @property
    def production(self) -> bool:
        return self.app_environment == "production"

    @property
    def trusted_hosts(self) -> list[str]:
        origins = self.allowed_auth_origins
        if self.render_deployment and self.render_external_url:
            origins = origins | {self.render_external_url}
        return sorted({"localhost", "127.0.0.1"} | {
            host for origin in origins if (host := urlsplit(origin).hostname)
        })

    @model_validator(mode="after")
    def check_production_settings(self):
        if self.render_deployment:
            if not self.production or not self.postgres_dsn.get_secret_value():
                raise ValueError("Render requires production mode and DATABASE_URL")
            if self.render_external_url and not re.fullmatch(r"https://[a-z0-9-]+\.onrender\.com", self.render_external_url):
                raise ValueError("RENDER_EXTERNAL_URL must be the Render HTTPS service URL")
        if not self.production:
            return self
        if not self.auth_cookie_secure or any(
            urlsplit(origin).scheme != "https" or urlsplit(origin).hostname in {"localhost", "127.0.0.1", "::1"}
            for origin in self.allowed_auth_origins
        ):
            raise ValueError("Production requires explicit HTTPS frontend origins and secure cookies")
        runtime, migration = self.database_url, self.migration_database_url
        if (runtime.host, runtime.port or 5432, runtime.database) != (migration.host, migration.port or 5432, migration.database):
            raise ValueError("The migration login must target the application database")
        for target in (runtime, migration):
            password = target.password or ""
            if len(password) < 16 or password in {"schemapilot_local", "replace-with-a-strong-password"}:
                raise ValueError("Production requires a strong database password supplied through a secret")
            render_private = self.render_deployment and re.fullmatch(r"dpg-[a-z0-9-]+", target.host or "")
            if self.postgres_sslmode != "verify-full" and not (render_private and self.postgres_sslmode == "require"):
                raise ValueError("Production PostgreSQL requires verified TLS or Render-private required TLS")
        if bool(self.groq_api_key.get_secret_value()) != bool(self.groq_model):
            raise ValueError("Configure both Groq settings together in production")
        if bool(self.sandbox_provision_dsn.get_secret_value()) != bool(self.sandbox_execution_dsn.get_secret_value()):
            raise ValueError("Configure both dedicated sandbox connections together")
        return self

    @property
    def session_cookie_name(self) -> str:
        return "__Host-schemapilot_session" if self.auth_cookie_secure else "schemapilot_session"

    @property
    def database_url(self) -> URL:
        return self._database_url(self.postgres_dsn)

    @property
    def migration_database_url(self) -> URL:
        if not self.migration_dsn.get_secret_value():
            return self.database_url
        return self._database_url(self.migration_dsn)

    def _database_url(self, dsn: SecretStr) -> URL:
        tls = {"sslmode": self.postgres_sslmode}
        if self.postgres_sslrootcert:
            tls["sslrootcert"] = self.postgres_sslrootcert
        if dsn.get_secret_value():
            try:
                parsed = make_url(dsn.get_secret_value())
            except (ArgumentError, ValueError):
                raise ValueError("Provide a valid PostgreSQL connection URL") from None
            if (parsed.drivername not in {"postgres", "postgresql", "postgresql+psycopg"}
                    or not all((parsed.host, parsed.username, parsed.password, parsed.database)) or parsed.query
                    or (parsed.port is not None and not 1 <= parsed.port <= 65535)):
                raise ValueError("Use a PostgreSQL URL with host, database, and credentials. Set TLS options separately.")
            return parsed.set(drivername="postgresql+psycopg", query=tls)
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
            query=tls,
        )
