from dataclasses import dataclass
import json
import re

from ..intelligence.compare import compare_schemas
from ..intelligence.schema import Finding, SchemaDocument, Source, identifier

INTEGER_WIDTH = {"SMALLINT": 16, "INTEGER": 32, "BIGINT": 64}
DATE_TYPES = {"DATE", "TIMESTAMP", "TIMESTAMP WITHOUT TIME ZONE", "TIMESTAMPTZ", "TIMESTAMP WITH TIME ZONE"}
TYPE_ALIASES = {"SMALLINT": "SMALLINT", "INT2": "SMALLINT", "INT": "INTEGER", "INT4": "INTEGER",
                "INT8": "BIGINT", "BOOL": "BOOLEAN", "CHARACTER VARYING": "VARCHAR", "NUMERIC": "DECIMAL"}


def type_name(value: str | None) -> str | None:
    if not value:
        return None
    # SQLGlot renders built-in types in SQL notation. Preserve quoted custom names.
    if '"' in value:
        return value.strip()
    cleaned = re.sub(r"\s*,\s*", ",", " ".join(value.split()))
    match = re.fullmatch(r"([A-Z][A-Z ]*)(\([\d,]+\))?(\[\])*", cleaned, re.I)
    if not match:
        return cleaned
    base = match.group(1).strip().upper()
    return TYPE_ALIASES.get(base, base) + cleaned[len(match.group(1)):]


def loss_reason(before: str, after: str) -> str | None:
    if before in INTEGER_WIDTH and after in INTEGER_WIDTH and INTEGER_WIDTH[before] > INTEGER_WIDTH[after]:
        return "The destination integer type has a smaller representable range."
    varchar = re.fullmatch(r"VARCHAR\((\d+)\)", after)
    old_varchar = re.fullmatch(r"VARCHAR\((\d+)\)", before)
    if varchar and (before in {"TEXT", "VARCHAR"} or old_varchar and int(old_varchar[1]) > int(varchar[1])):
        return "The destination declaration has a smaller maximum text length."
    old_numeric = re.fullmatch(r"(?:DECIMAL|NUMERIC)\((\d+)(?:,(\d+))?\)", before)
    new_numeric = re.fullmatch(r"(?:DECIMAL|NUMERIC)\((\d+)(?:,(\d+))?\)", after)
    if new_numeric and before in {"DECIMAL", "NUMERIC"}:
        return "An unconstrained numeric is becoming precision-limited."
    if old_numeric and new_numeric:
        p, s = int(old_numeric[1]), int(old_numeric[2] or 0)
        np, ns = int(new_numeric[1]), int(new_numeric[2] or 0)
        if np - ns < p - s or ns < s:
            return "The destination numeric supports fewer integral or fractional digits."
    if before in DATE_TYPES - {"DATE"} and after == "DATE":
        return "A date cannot retain the timestamp time-of-day component."
    return None


def text_widened(before: str, after: str) -> bool:
    limited = re.fullmatch(r"VARCHAR\((\d+)\)", before)
    target = re.fullmatch(r"VARCHAR\((\d+)\)", after)
    return (
        {before, after} == {"TEXT", "VARCHAR"}
        or limited is not None and (after in {"VARCHAR", "TEXT"} or target is not None and int(target[1]) >= int(limited[1]))
    )


def rewrite_evidence(before: str, after: str) -> bool:
    if before in INTEGER_WIDTH and after in INTEGER_WIDTH:
        return True
    if before in DATE_TYPES and after in DATE_TYPES and "DATE" in {before, after}:
        return True
    primitives = set(INTEGER_WIDTH) | {"BOOLEAN", "UUID", "TEXT", "VARCHAR", "JSON", "JSONB", "BYTEA"}
    return before in primitives and after in primitives and not text_widened(before, after)


@dataclass(frozen=True, slots=True)
class Change:
    findings: tuple[Finding, ...]
    before: dict | None
    after: dict | None

    @property
    def first(self) -> Finding:
        return self.findings[0]

    @property
    def id(self) -> str:
        return identifier(self.operation, *(finding.id for finding in self.findings))

    @property
    def table_id(self) -> str | None:
        return self.first.table_id

    @property
    def kind(self) -> str:
        return self.first.object_type

    @property
    def operation(self) -> str:
        return "added" if self.before is None else "removed" if self.after is None else "modified"

    @property
    def constraint(self) -> str | None:
        if self.kind == "constraint":
            return (self.after or self.before or {}).get("kind")
        return None

    @property
    def sources(self) -> list[Source]:
        return list({(source.file_id, source.line, source.statement): source
                     for finding in self.findings for source in finding.sources}.values())

    @property
    def types(self) -> tuple[str | None, str | None]:
        return type_name((self.before or {}).get("data_type")), type_name((self.after or {}).get("data_type"))

    @property
    def type_changed(self) -> bool:
        old, new = self.types
        return self.kind == "column" and self.operation == "modified" and bool(old and new and old != new)

    @property
    def tightened(self) -> bool:
        return (self.kind == "column" and self.operation == "modified"
                and self.before.get("nullable") is True and self.after.get("nullable") is False)

    @property
    def removed_default(self) -> bool:
        return (self.kind == "column" and self.operation == "modified"
                and self.before.get("default") is not None and self.after.get("default") is None
                and self.after.get("generated") is None)

    @property
    def required_addition(self) -> bool:
        return (self.kind == "column" and self.operation == "added" and self.after.get("nullable") is False
                and self.after.get("default") is None and self.after.get("generated") is None
                and self.types[1] not in {"SERIAL", "SMALLSERIAL", "BIGSERIAL"})


def structural_changes(before: SchemaDocument, after: SchemaDocument) -> list[Change]:
    changes = []
    for item in compare_schemas(before, after):
        if not item.table_id or (item.object_type != "table" and
                                 not (item.table_id in before.tables and item.table_id in after.tables)):
            continue
        if (item.object_type == "constraint" and item.previous and item.current
                and item.previous["kind"] != item.current["kind"]):
            changes.extend((Change((item,), item.previous, None), Change((item,), None, item.current)))
        else:
            changes.append(Change((item,), item.previous, item.current))
    # Names identify named FKs. An unambiguous replacement of an unnamed FK
    # on exactly the same local columns is one modification with two diff references.
    groups: dict[tuple, list[Change]] = {}
    for item in changes:
        version = item.before or item.after or {}
        if item.constraint == "foreign_key" and item.operation != "modified" and not version.get("name"):
            groups.setdefault((item.table_id, tuple(version["columns"])), []).append(item)
    replacements = {}
    for group in groups.values():
        if len(group) == 2 and {item.operation for item in group} == {"added", "removed"}:
            old, new = sorted(group, key=lambda item: item.operation == "added")
            combined = Change((old.first, new.first), old.before, new.after)
            replacements[old.id] = combined
            replacements[new.id] = None
    return [result for item in changes if (result := replacements.get(item.id, item)) is not None]


def equivalent_definition(value: dict) -> dict:
    return {key: field for key, field in value.items() if key not in {"id", "name"}}


def renamed_equivalents(changes: list[Change]) -> set[str]:
    groups: dict[tuple, list[Change]] = {}
    for item in changes:
        if item.kind in {"constraint", "index"} and item.operation != "modified":
            value = json.dumps(equivalent_definition(item.before or item.after), sort_keys=True)
            groups.setdefault((item.table_id, item.kind, value), []).append(item)
    return {item.id for group in groups.values()
            if len(group) == 2 and {item.operation for item in group} == {"added", "removed"}
            for item in group}
