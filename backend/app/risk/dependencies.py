from collections import defaultdict
from dataclasses import dataclass
import re

import networkx as nx

from ..intelligence.graph import build_graph
from ..intelligence.schema import Constraint, GraphEdge, SchemaDocument, Table
from .changes import Change
from .schema import DependencyPath, Side, Subject

SIMPLE_TERM = re.compile(r'("(?:[^"]|"")+"|[A-Za-z_][A-Za-z0-9_$]*)(?: (?:ASC|DESC))?(?: NULLS (?:FIRST|LAST))?')


def display(table: Table) -> str:
    return f"{table.schema_name}.{table.name}"


def object_ref(table: Table, kind, obj, side: Side) -> Subject:
    label = getattr(obj, "name", None) or getattr(obj, "kind", kind).replace("_", " ")
    return Subject(kind=kind, id=obj.id, name=display(table) if kind == "table" else f"{display(table)}.{label}",
                   table_id=table.id, side=side)


def target_columns(target: Table | None, key: Constraint) -> list[str]:
    if key.target_columns or target is None:
        return key.target_columns
    return next((constraint.columns for constraint in target.constraints.values() if constraint.kind == "primary_key"), [])


def simple_terms(index) -> list[str]:
    terms = []
    for term in index.terms:
        match = SIMPLE_TERM.fullmatch(term)
        if match is None:
            break
        token = match[1]
        terms.append(token[1:-1].replace('""', '"') if token.startswith('"') else token.lower())
    return terms


def covers_fk(table: Table, columns: list[str]) -> bool:
    return not columns or any(covers_columns(item, columns) for item in [*table.constraints.values(), *table.indexes.values()])


def covers_columns(item, columns: list[str]) -> bool:
    if isinstance(item, Constraint):
        terms = item.columns if item.kind in {"unique", "primary_key"} else []
    else:
        terms = simple_terms(item) if item.predicate is None and not item.options and item.method in {None, "btree"} else []
    prefix = terms[:len(columns)]
    return len(prefix) == len(columns) and set(prefix) == set(columns)


@dataclass(frozen=True, slots=True)
class Impact:
    paths: tuple[DependencyPath, ...] = ()
    objects: tuple[Subject, ...] = ()


class Dependencies:
    def __init__(self, before: SchemaDocument, after: SchemaDocument):
        self.docs = {"before": before, "after": after}
        self.graphs = {}
        self.issues = {}
        self.incoming: dict[str, dict[str, list[GraphEdge]]] = {}
        self.keys = {}
        self.path_cache = {}
        for side, doc in self.docs.items():
            graph, table_graph = build_graph(doc)
            self.graphs[side] = table_graph
            self.issues[side] = len(graph.issues)
            incoming = defaultdict(list)
            for rel in graph.relationships:
                incoming[rel.target].append(rel)
            self.incoming[side] = incoming
            self.keys[side] = {key.id: key for table in doc.tables.values() for key in table.constraints.values()
                               if key.kind == "foreign_key"}

    def paths(self, table_id: str, side: Side, columns: tuple[str, ...] | None) -> tuple[DependencyPath, ...]:
        key = (side, table_id, columns)
        if key in self.path_cache:
            return self.path_cache[key]
        doc = self.docs[side]
        reversed_graph = self.graphs[side].reverse(copy=False)
        incoming = self.incoming[side]
        fk_keys = self.keys[side]
        root = doc.tables[table_id]

        def relevant(rel: GraphEdge):
            return columns is None or bool(set(columns).intersection(target_columns(root, fk_keys[rel.id])))

        def path(links, nodes, kind):
            linked_columns = {}
            if kind == "foreign_key":
                for rel in links:
                    child = doc.tables[rel.source]
                    fk = fk_keys[rel.id]
                    for name in fk.columns:
                        if name in child.columns:
                            child_column = child.columns[name]
                            linked_columns[child_column.id] = object_ref(child, "column", child_column, side)
            return DependencyPath(
                kind=kind, side=side, tables=[object_ref(doc.tables[node], "table", doc.tables[node], side) for node in nodes],
                columns=list(linked_columns.values()), relationship_ids=[rel.id for rel in links],
                sources=[rel.source_ref for rel in links if rel.source_ref is not None],
            )

        first = defaultdict(list)
        orm = []
        for rel in incoming[table_id]:
            if rel.kind == "foreign_key" and relevant(rel):
                first[rel.source].append(rel)
            elif rel.kind == "orm" and columns is None:
                orm.append(path([rel], [rel.source, table_id], "orm"))
        output = [path([rel], [child, table_id], "foreign_key") for child, group in sorted(first.items()) for rel in group]
        if first:
            # Only the first edge is column-sensitive. Every later edge must be
            # observed in the same snapshot. One shortest path per downstream table.
            allowed = nx.subgraph_view(reversed_graph, filter_edge=lambda left, right: left != table_id or right in first)
            for downstream, sequence in sorted(nx.single_source_shortest_path(allowed, table_id).items()):
                if downstream == table_id or downstream in first:
                    continue
                links = [first[sequence[1]][0]]
                for upstream, child in zip(sequence[1:], sequence[2:]):
                    links.append(next(rel for rel in incoming[upstream] if rel.kind == "foreign_key" and rel.source == child))
                output.append(path(list(reversed(links)), list(reversed(sequence)), "foreign_key"))
        result = tuple([*output, *orm])
        self.path_cache[key] = result
        return result

    def impact(self, change: Change) -> Impact:
        side: Side = "before" if change.before is not None else "after"
        doc = self.docs[side]
        table = doc.tables.get(change.table_id or "")
        if table is None:
            return Impact()
        definition = change.before or change.after or {}
        columns = (definition["name"],) if change.kind == "column" else tuple(definition.get("columns", ()))
        affected = {}
        if change.kind == "column":
            for kind, group in (("index", table.indexes.values()), ("constraint", table.constraints.values())):
                for item in group:
                    if columns[0] in item.columns:
                        affected[item.id] = object_ref(table, kind, item, side)
        if change.constraint == "foreign_key" or change.kind == "relationship":
            target = doc.tables.get(definition.get("target_id") or "")
            if target:
                affected[target.id] = object_ref(target, "table", target, side)
                for key in target_columns(target, self.keys[side][definition["id"]]) if change.constraint == "foreign_key" else []:
                    if key in target.columns:
                        item = target.columns[key]
                        affected[item.id] = object_ref(target, "column", item, side)
                rel = next((edge for edge in self.incoming[side].get(target.id, ()) if edge.id == definition["id"]), None)
                if rel:
                    path = DependencyPath(
                        kind=rel.kind, side=side, tables=[object_ref(table, "table", table, side), object_ref(target, "table", target, side)],
                        columns=[object_ref(table, "column", table.columns[key], side) for key in definition.get("columns", []) if key in table.columns],
                        relationship_ids=[rel.id], sources=[rel.source_ref] if rel.source_ref else [],
                    )
                    return Impact((path,), tuple(affected.values()))
        paths = ()
        if change.kind == "table" and change.operation == "removed":
            paths = self.paths(table.id, side, None)
        elif (change.kind == "column" and (change.operation == "removed" or change.type_changed)) or (
            change.constraint in {"unique", "primary_key"} and change.operation != "added"
        ):
            paths = self.paths(table.id, side, columns)
        for path in paths:
            for subject in [*path.tables[:-1], *path.columns]:
                if subject.id != table.id:
                    affected[subject.id] = subject
            for relation_id in path.relationship_ids:
                constraint = self.keys[side].get(relation_id)
                if constraint:
                    owner = next((ref for ref in path.tables if relation_id in doc.tables[ref.id].constraints), None)
                    if owner:
                        affected[relation_id] = object_ref(doc.tables[owner.id], "constraint", constraint, side)
        return Impact(paths, tuple(sorted(affected.values(), key=lambda item: (item.kind, item.id))))
