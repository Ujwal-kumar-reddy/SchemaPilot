import stat
import struct
from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, LargeZipFile, ZIP_DEFLATED, ZIP_STORED, ZipFile
from zlib import error as CompressionError

from ..settings import Settings
from .inventory import (
    EXCLUDED_SEGMENTS, PROJECT_NAMES, PROJECT_SUFFIXES, REJECT_SUFFIXES,
    SourceFile, candidate_kind, discover, is_secret,
)
from .validation import reject, safe_path


def check_directory(data: bytes, limit: int) -> None:
    if not data.startswith(b"PK\x03\x04"):
        reject("invalid_archive", "Choose a nonempty ZIP archive.")
    # Inspect the end record before ZipFile allocates its entry list.
    offset = data.rfind(b"PK\x05\x06", max(0, len(data) - 65557))
    if offset < 0 or offset + 22 > len(data):
        reject("invalid_archive", "The ZIP directory is missing or damaged.")
    disk, directory_disk, disk_count, count, directory_size, directory_offset, comment_size = (
        struct.unpack_from("<4H2LH", data, offset + 4)
    )
    if disk or directory_disk or disk_count != count or directory_offset + directory_size != offset or offset + 22 + comment_size != len(data):
        reject("invalid_archive", "Split, ZIP64, or malformed archives are unsupported.")
    if count > limit or directory_size > min(len(data), limit * 4096):
        reject("archive_entry_limit", "The ZIP archive has too many entries or an oversized directory.", 413)


def inspect_archive(data: bytes, settings: Settings) -> list[SourceFile]:
    check_directory(data, settings.ingest_max_entries)
    paths: dict[str, bool] = {}
    total = 0
    files: list[SourceFile] = []
    try:
        with ZipFile(BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > settings.ingest_max_entries:
                reject("archive_entry_limit", "The ZIP archive has too many entries.", 413)
            for item in entries:
                directory = item.is_dir()
                raw = item.orig_filename
                path = safe_path(raw[:-1] if directory else raw)
                key = path.casefold()
                if key in paths:
                    reject("duplicate_path", "The ZIP archive contains duplicate paths.")
                paths[key] = directory
                file_type = stat.S_IFMT(item.external_attr >> 16)
                if file_type not in (0, stat.S_IFDIR if directory else stat.S_IFREG) or item.flag_bits & 1:
                    reject("unsafe_archive_entry", "Links, special files, and encrypted ZIP entries are unsupported.")
                if item.compress_type not in (ZIP_STORED, ZIP_DEFLATED):
                    reject("unsupported_compression", "Only stored and deflated ZIP entries are supported.")
                total += item.file_size
                if (
                    total > settings.ingest_max_expanded_bytes
                    or (item.file_size > 0 and item.file_size > settings.ingest_max_ratio * max(1, item.compress_size))
                ):
                    reject("archive_expansion_limit", "The ZIP archive exceeds the permitted expansion limits.", 413)
                if directory:
                    if item.file_size:
                        reject("unsafe_archive_entry", "A ZIP directory unexpectedly contains file data.")
                    continue
                name = PurePosixPath(path.lower())
                if name.suffix in REJECT_SUFFIXES or is_secret(name):
                    reject("unsupported_archive_file", "The ZIP contains a blocked file type or secret-bearing filename.")
                if EXCLUDED_SEGMENTS.intersection(name.parts) or name.name.startswith("."):
                    continue
                if name.suffix not in PROJECT_SUFFIXES and name.name not in PROJECT_NAMES:
                    reject("unsupported_archive_file", "The ZIP contains an unsupported file type.")
                kind = candidate_kind(path)
                if kind is None:
                    continue
                if item.file_size > settings.ingest_max_file_bytes:
                    reject("file_too_large", "A selected project file exceeds the per-file limit.", 413)
                with archive.open(item) as entry:
                    payload = entry.read(settings.ingest_max_file_bytes + 1)
                    if len(payload) != item.file_size or entry.read(1):
                        reject("invalid_archive", "A ZIP entry does not match its declared size.")
                source = discover(path, payload, kind)
                if source is not None:
                    files.append(source)
            for key in paths:
                segments = key.split("/")
                if any(paths.get("/".join(segments[:position])) is False for position in range(1, len(segments))):
                    reject("duplicate_path", "A ZIP entry is used as both a file and a directory.")
    except (BadZipFile, LargeZipFile, EOFError, OSError, RuntimeError, ValueError, CompressionError):
        reject("invalid_archive", "The ZIP archive is damaged or cannot be read.")
    if not files:
        reject("no_relevant_files", "No supported database-related files were found.")
    return files
