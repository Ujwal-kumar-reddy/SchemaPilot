from hashlib import sha256

from ..models import RepositoryFile
from .inventory import SourceFile


def build_record(source: SourceFile) -> RepositoryFile:
    return RepositoryFile(
        path=source.path, kind=source.kind, size=len(source.payload),
        sha256=sha256(source.payload).hexdigest(), content=source.payload,
    )
