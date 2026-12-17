import networkx as nx

from ..ingestion.validation import reject
from .schema import DependencyGraph, GraphEdge, GraphIssue, GraphNode, SchemaDocument, Traversal, identifier


def build_graph(document: SchemaDocument) -> tuple[DependencyGraph, nx.DiGraph]:
    objects = nx.MultiDiGraph()
    tables = nx.DiGraph()
    relations = []
    issues = []

    def node(value, kind, table, label):
        objects.add_node(value.id, model=GraphNode(
            id=value.id, kind=kind, label=label, table_id=table.id, source=value.source,
        ))

    def edge(origin, target, kind, source_ref=None):
        key = identifier(origin, target, kind)
        objects.add_edge(origin, target, key=key, model=GraphEdge(
            id=key, kind=kind, source=origin, target=target, source_ref=source_ref,
        ))

    for table in document.tables.values():
        tables.add_node(table.id)
        node(table, "table", table, f"{table.schema_name}.{table.name}")
        for column in table.columns.values():
            node(column, "column", table, column.name)
            edge(table.id, column.id, "contains")
        for constraint in table.constraints.values():
            if constraint.kind in {"primary_key", "foreign_key"}:
                node(constraint, constraint.kind, table, constraint.name or constraint.kind.replace("_", " "))
                edge(table.id, constraint.id, "contains")
                for key in constraint.columns:
                    if key in table.columns:
                        edge(constraint.id, table.columns[key].id, "uses")
                    else:
                        issues.append(GraphIssue(message=f"Key column {key} is missing.", source=constraint.source))
        for index in table.indexes.values():
            node(index, "index", table, index.name)
            edge(table.id, index.id, "contains")
            for key in index.columns:
                if key in table.columns:
                    edge(index.id, table.columns[key].id, "uses")
                else:
                    issues.append(GraphIssue(message=f"Index column {key} is missing.", source=index.source))

    for table in document.tables.values():
        for key in table.constraints.values():
            if key.kind != "foreign_key":
                continue
            parent = document.tables.get(key.target_id or "")
            if parent is None:
                issues.append(GraphIssue(
                    message=f"Referenced table {key.target_schema}.{key.target_table} is outside this snapshot.", source=key.source,
                ))
                continue
            label = key.name or ", ".join(key.columns)
            relations.append(GraphEdge(
                id=key.id, kind="foreign_key", source=table.id, target=parent.id, label=label, source_ref=key.source,
            ))
            tables.add_edge(table.id, parent.id)
            primary = next((c for c in parent.constraints.values() if c.kind == "primary_key"), None)
            target_columns = key.target_columns or (primary.columns if primary else [])
            if len(target_columns) != len(key.columns) or any(col not in parent.columns for col in target_columns):
                issues.append(GraphIssue(message="Foreign-key target columns or key arity could not be resolved.", source=key.source))
            edge(key.id, parent.id, "references", key.source)
            for col in target_columns:
                if col in parent.columns:
                    edge(key.id, parent.columns[col].id, "references", key.source)
        for relationship in table.orm_relationships:
            if relationship.target_id in document.tables:
                relations.append(GraphEdge(
                    id=relationship.id, kind="orm", source=table.id, target=relationship.target_id,
                    label=relationship.name, source_ref=relationship.source,
                ))

    cycles = sorted(
        sorted(group) for group in nx.strongly_connected_components(tables)
        if len(group) > 1 or any(tables.has_edge(item, item) for item in group)
    )
    return DependencyGraph(
        nodes=[data["model"] for _, data in sorted(objects.nodes(data=True))],
        edges=sorted((data["model"] for _, _, data in objects.edges(data=True)), key=lambda edge: edge.id),
        relationships=sorted(relations, key=lambda edge: edge.id), cycles=cycles, issues=issues,
    ), tables


def traverse(document: SchemaDocument, origin: str, destination: str | None = None) -> Traversal:
    graph = build_graph(document)[1]
    if origin not in graph or (destination is not None and destination not in graph):
        reject("table_not_found", "Table not found in this snapshot.", 404)
    path = None
    if destination is not None:
        try:
            path = nx.shortest_path(graph, source=origin, target=destination)
        except nx.NetworkXNoPath:
            pass
    return Traversal(
        parents=sorted(graph.successors(origin)), children=sorted(graph.predecessors(origin)),
        ancestors=sorted(nx.descendants(graph, origin)), descendants=sorted(nx.ancestors(graph, origin)), path=path,
    )
