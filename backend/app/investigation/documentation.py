"""Bounded public-document ingestion and local vector retrieval."""
import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import hashlib
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
from typing import Protocol
from urllib.parse import urldefrag

import httpx

from .schema import Citation

INDEX = Path(__file__).with_name("public_index.json")
MAX_PAGE = 4_000_000
TOKENS = re.compile(r"[a-z][a-z0-9]+")
STOP = set("a an and are as at be by can for from in is it may of on or the this to using when which with".split())


@dataclass(frozen=True)
class SourceSpec:
    key: str
    title: str
    url: str
    version: str
    excerpt: str
    abstract: str


CATALOG = (
    SourceSpec("drop-column", "PostgreSQL · Modifying Tables", "https://www.postgresql.org/docs/17/ddl-alter.html#DDL-ALTER-REMOVING-A-COLUMN", "17",
               "Whatever data was in the column disappears.",
               "Dropping a column removes its stored values. Dependent objects can block removal. Check data retention and app compatibility before retiring a column."),
    SourceSpec("alter-table", "PostgreSQL · ALTER TABLE", "https://www.postgresql.org/docs/17/sql-altertable.html", "17",
               "Ordinarily this is checked during the ALTER TABLE by scanning the entire table",
               "Nullability and SET NOT NULL may require validating existing rows. Altering a column type can require conversion or rewrite. Verify casts, constraint validation, and locking."),
    SourceSpec("staged-fk", "PostgreSQL · ALTER TABLE examples", "https://www.postgresql.org/docs/17/sql-altertable.html#SQL-ALTERTABLE-EXAMPLES", "17",
               "to a table with the least impact on other work",
               "The example separates foreign key creation with NOT VALID from later VALIDATE CONSTRAINT. Verify engine restrictions and schedule the validation step."),
    SourceSpec("foreign-key", "PostgreSQL · Constraints", "https://www.postgresql.org/docs/17/ddl-constraints.html#DDL-CONSTRAINTS-FK", "17",
               "the declaration of a foreign key constraint does not automatically create an index on the referencing columns",
               "A foreign key needs an eligible referenced key. Review referencing indexes, orphaned rows, and effects on dependent writes and deletes."),
    SourceSpec("indexes", "PostgreSQL · CREATE INDEX", "https://www.postgresql.org/docs/17/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY", "17",
               "a standard index build locks out writes (but not reads) on the table until it's done",
               "Concurrent index builds have operational caveats and cannot run inside a transaction block. Check replacement query paths, unique enforcement, and maintenance windows."),
    SourceSpec("orm-fk", "SQLAlchemy · Defining Constraints and Indexes", "https://docs.sqlalchemy.org/en/20/core/constraints.html#defining-foreign-keys", "2.0",
               "This object can describe a single- or multi-column foreign key",
               "SQLAlchemy ForeignKeyConstraint describes grouped column references. Review composite key ordering, ORM mappings, and observed foreign key dependencies."),
    SourceSpec("alembic-column", "Alembic · Operation Reference", "https://alembic.sqlalchemy.org/en/latest/ops.html#alembic.operations.Operations.alter_column", "rolling",
               "Issue an “alter column” instruction using the current migration context.",
               "Alembic column operations can change data type, nullability, server defaults and names. Review the generated DDL and coordinate defaults with old writers."),
    SourceSpec("rolling", "GitLab · Avoiding downtime in migrations", "https://docs.gitlab.com/development/database/avoiding_downtime_in_migrations/#renaming-columns", "rolling",
               "an application might continue to use the old column names during or after a database migration",
               "Old clients can depend on existing schema identifiers. Plan a staged application cutover before removing or renaming tables or columns."),
)


class EmbeddingProvider(Protocol):
    name: str
    def encode(self, text: str) -> dict[str, float]: ...


class HashEmbedding:
    """Deterministic local lexical embedding with L2-normalized sparse output."""
    def __init__(self, name):
        self.name = name

    def encode(self, text):
        words = [word for word in TOKENS.findall(text.casefold()) if word not in STOP]
        if self.name == "char-hash.v1":
            terms = [f"^{word}$"[i:i+3] for word in words for i in range(len(word))]
        else:
            terms = words + [" ".join(pair) for pair in zip(words, words[1:])]
        counts = Counter(str(int.from_bytes(hashlib.blake2s(term.encode(), digest_size=2).digest(), "big") % 4096)
                         for term in terms)
        norm = math.sqrt(sum(count * count for count in counts.values()))
        return {key: count / norm for key, count in counts.items()} if norm else {}


PROVIDERS = {name: HashEmbedding(name) for name in ("word-hash.v1", "char-hash.v1")}


class HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.ignored = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.ignored += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.ignored = max(0, self.ignored - 1)

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)

    def extract(self, html):
        self.feed(html)
        self.close()
        return " ".join(" ".join(self.parts).split())


def fetch_document(client, url):
    with client.stream("GET", url) as response:
        response.raise_for_status()
        body = bytearray()
        for block in response.iter_bytes():
            if len(body) + len(block) > MAX_PAGE:
                raise ValueError("Public documentation page exceeds the byte limit")
            body.extend(block)
        return HTMLText().extract(body.decode("utf-8", errors="replace"))


def ingest(client, destination, verified_on):
    """Extract and verify selected short quotations, then embed the bounded chunks."""
    pages, chunks = {}, []
    for source in CATALOG:
        page = urldefrag(source.url).url
        if page not in pages:
            pages[page] = fetch_document(client, page)
        text = pages[page]
        if source.excerpt not in text:
            raise ValueError(f"Source changed or excerpt missing: {source.key}")
        release = re.search(r"Alembic\s+(\d+(?:\.\d+){1,3})\s+documentation", text) if source.key == "alembic-column" else None
        training_text = f"{source.title} {source.excerpt} {source.abstract}"
        chunks.append({
            "key": source.key, "title": source.title, "url": source.url,
            "version": release[1] if release else source.version,
            "excerpt": source.excerpt, "document_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "verified_on": verified_on.isoformat(),
            "vectors": {name: provider.encode(training_text) for name, provider in PROVIDERS.items()},
        })
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False) as file:
            temporary = Path(file.name)
            json.dump({"version": 1, "chunks": chunks}, file, separators=(",", ":"))
            file.write("\n")
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@lru_cache(maxsize=2)
def load_index(path=INDEX):
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["version"] != 1:
        raise ValueError("Unsupported public index version")
    return {row["key"]: row for row in data["chunks"]}


class VectorStore:
    """Small, versioned JSON vector store. Exact cosine scan with a lexical relevance gate."""
    def __init__(self, embedding: EmbeddingProvider, path=INDEX):
        self.embedding, self.path = embedding, path

    def retrieve(self, queries, limit=5):
        try:
            records = load_index(self.path)
        except (OSError, ValueError, KeyError):
            return []
        queries = [(self.embedding.encode(query), set(TOKENS.findall(query.casefold())) - STOP) for query in queries]
        matches = []
        for item in CATALOG:
            record = records.get(item.key)
            if not record or record["excerpt"] != item.excerpt or self.embedding.name not in record["vectors"]:
                continue
            verified = date.fromisoformat(record["verified_on"])
            if not 0 <= (date.today() - verified).days <= 180:
                continue
            tokens = set(TOKENS.findall(f"{item.title} {item.abstract} {item.excerpt}".casefold())) - STOP
            vector = record["vectors"][self.embedding.name]
            score = max((sum(value * vector.get(term, 0) for term, value in query.items())
                         for query, terms in queries if len(terms & tokens) >= 2), default=0)
            if score >= .09:
                version = record.get("version", item.version)
                if version != item.version and (item.key != "alembic-column" or not re.fullmatch(r"\d+(?:\.\d+){1,3}", version)):
                    version = item.version
                matches.append((score, item.key, item, verified.isoformat(), version))
        return [
            Citation(id=f"S{idx}", title=item.title, url=item.url, version=version,
                     excerpt=item.excerpt, relevance=round(score, 4), verified_on=verified)
            for idx, (score, _, item, verified, version) in enumerate(sorted(matches, key=lambda row: (-row[0], row[1]))[:limit], 1)
        ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=INDEX)
    options = parser.parse_args()
    with httpx.Client(timeout=12, follow_redirects=False, trust_env=False) as client:
        ingest(client, options.output, date.today())
