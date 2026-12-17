import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from .validation import text_content, validate_sql

CONFIG = re.compile(r"(?:database|databases|db|datasource|application|settings)\.(?:ini|toml|json|ya?ml|conf)$")
DOC = re.compile(r"(?:schema|database|data-model|erd)(?:[-_.][a-z0-9_-]+)?\.(?:md|rst|txt|dbml|prisma|json|ya?ml)$")
PY_MARKER = re.compile(r"\b(?:sqlalchemy|alembic|DeclarativeBase|declarative_base|MappedAsDataclass)\b")
CONFIG_MARKER = re.compile(r"(?i)\b(?:postgres(?:ql)?|sqlalchemy|datasource|database|jdbc|spring\.jpa)\b")
EXCLUDED_SEGMENTS = {".git", ".github", ".venv", "venv", "node_modules", "vendor", "__macosx", "__pycache__"}
SECRET_NAMES = {"credentials", "secrets", "id_rsa", "id_ed25519", ".env", ".pgpass", ".npmrc", ".netrc", "kubeconfig"}
REJECT_SUFFIXES = {
    ".exe", ".dll", ".msi", ".bat", ".cmd", ".ps1", ".com", ".scr", ".jar", ".class",
    ".so", ".dylib", ".bin", ".pyc", ".pyo", ".wasm", ".zip", ".gz", ".7z", ".rar", ".tar", ".xz", ".bz2",
    ".pem", ".key", ".p12", ".pfx", ".jks", ".crt", ".cer", ".keystore",
}
PROJECT_SUFFIXES = {
    ".sql", ".py", ".ini", ".toml", ".json", ".yaml", ".yml", ".conf", ".md", ".rst", ".txt", ".dbml", ".prisma",
    ".xml", ".properties", ".cfg", ".csv", ".tsv", ".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx", ".css",
    ".scss", ".html", ".java", ".kt", ".go", ".rs", ".rb", ".php", ".cs", ".c", ".h", ".cpp", ".sh",
    ".lock", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".vue", ".svelte", ".tf", ".log",
}
PROJECT_NAMES = {"dockerfile", "makefile", "gemfile", "license", "readme", "procfile", "justfile"}


@dataclass(frozen=True, slots=True)
class SourceFile:
    path: str
    kind: str
    payload: bytes


def is_secret(path: PurePosixPath) -> bool:
    return any(
        part in SECRET_NAMES or part.startswith((".env.", "credentials.", "secrets."))
        for part in path.parts
    )


def candidate_kind(path: str) -> str | None:
    entry = PurePosixPath(path.lower())
    if EXCLUDED_SEGMENTS.intersection(entry.parts) or is_secret(entry) or entry.suffix in REJECT_SUFFIXES:
        return None
    if entry.suffix == ".sql":
        return "sql"
    if entry.suffix == ".py":
        if {"alembic", "migrations", "versions"}.intersection(entry.parts[:-1]):
            return "alembic"
        return "sqlalchemy"
    if entry.name == "alembic.ini" or CONFIG.fullmatch(entry.name):
        return "configuration"
    if DOC.fullmatch(entry.name) or entry.suffix in {".dbml", ".prisma"}:
        return "schema_document"
    return None


def discover(path: str, payload: bytes, kind: str) -> SourceFile | None:
    if kind != "sql" and not payload.strip(b" \t\n\r"):
        return None
    text = text_content(payload)
    if kind == "sql":
        validate_sql(text)
    elif kind in {"alembic", "sqlalchemy"}:
        if not PY_MARKER.search(text):
            return None
        kind = "alembic" if re.search(r"\balembic\b", text) else "sqlalchemy"
    elif kind == "configuration" and PurePosixPath(path.lower()).name != "alembic.ini":
        if not CONFIG_MARKER.search(text):
            return None
    return SourceFile(path, kind, payload)
