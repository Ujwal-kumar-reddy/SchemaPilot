import re
from pathlib import PurePosixPath
from unicodedata import category, normalize

from fastapi import Request

from ..auth.errors import AuthError

SQL_MIME = {"application/sql", "application/x-sql", "text/plain", "text/sql", "text/x-sql", "application/octet-stream"}
ZIP_MIME = {"application/zip", "application/x-zip-compressed", "application/octet-stream"}
SQL_PREFIX = re.compile(
    r"(?:CREATE|ALTER|DROP|INSERT|UPDATE|DELETE|SELECT|WITH|BEGIN|COMMIT|ROLLBACK|"
    r"SET|RESET|GRANT|REVOKE|COMMENT|COPY|TRUNCATE|DO|ANALYZE|VACUUM|REINDEX|"
    r"REFRESH|VALUES|MERGE|CALL|EXPLAIN|LOCK)\b", re.IGNORECASE,
)
WINDOWS_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"{p}{i}" for p in ("COM", "LPT") for i in range(1, 10))}


def reject(code: str, message: str, status: int = 422):
    raise AuthError(status, code, message)


def safe_path(value: str) -> str:
    value = normalize("NFC", value)
    parts = value.split("/")
    if (
        len(value) > 512 or len(parts) > 24
        or any(
            not part or part in {".", ".."} or len(part) > 150 or part.endswith((" ", "."))
            or part.split(".", 1)[0].strip().upper() in WINDOWS_NAMES
            or any(c in '\\:*?"<>|' or category(c).startswith("C") for c in part)
            for part in parts
        )
    ):
        reject("unsafe_path", "A file or archive path is unsafe.")
    return value


def upload_name(value: str, suffix: str) -> str:
    value = safe_path(value)
    if "/" in value or not value.strip() or PurePosixPath(value).suffix.lower() != suffix:
        reject("invalid_extension", f"Choose a {suffix} file.")
    return value


async def read_upload(request: Request, max_bytes: int, types: set[str]) -> bytes:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type not in types or request.headers.get("content-encoding", "identity").lower() != "identity":
        reject("invalid_media_type", "The upload media type or encoding is unsupported.", 415)
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.isascii() or not declared.isdecimal() or len(declared) > 12:
            reject("invalid_length", "The upload length is invalid.", 400)
        if int(declared) > max_bytes:
            reject("upload_too_large", "The upload exceeds the configured size limit.", 413)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > max_bytes:
            reject("upload_too_large", "The upload exceeds the configured size limit.", 413)
        data.extend(chunk)
    if not data:
        reject("empty_upload", "The upload is empty.")
    return bytes(data)


def text_content(payload: bytes) -> str:
    try:
        text = payload.decode("utf-8-sig")
    except UnicodeError:
        reject("invalid_text", "A selected file is not UTF-8 text.")
    if not text.strip() or any(category(c) == "Cc" and c not in "\t\n\r" for c in text):
        reject("invalid_text", "A selected file is empty or contains binary data.")
    return text


def validate_sql(text: str) -> None:
    # Only identify plausible input. SQL syntax is outside the ingestion contract.
    index = 0
    while index < len(text):
        if text[index].isspace():
            index += 1
        elif text.startswith("--", index):
            end = text.find("\n", index)
            index = len(text) if end == -1 else end + 1
        elif text.startswith("/*", index):
            depth = 1
            index += 2
            while index < len(text) and depth:
                pair = text[index:index + 2]
                if pair == "/*":
                    depth += 1
                elif pair == "*/":
                    depth -= 1
                index += 2 if pair in {"/*", "*/"} else 1
        elif text.startswith("\\restrict ", index):
            end = text.find("\n", index)
            index = len(text) if end == -1 else end + 1
        else:
            break
    if not SQL_PREFIX.match(text, index):
        reject("invalid_sql_content", "The file does not start with recognizable SQL content.")
