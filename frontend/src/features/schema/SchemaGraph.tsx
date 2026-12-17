import { useCallback, useDeferredValue, useEffect, useMemo, useState } from 'react'
import {
  Background, Controls, Handle, MarkerType, MiniMap, Position, ReactFlow,
  type Edge, type Node, type NodeProps, type ReactFlowInstance,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { schemaApi, schemaError, sourceLabel, tableLabel, type Graph, type Snapshot, type Table, type Traversal } from '../../services/schema'

type TableNode = Node<{ table: Table; expanded: boolean; onToggle: (id: string) => void }, 'schemaTable'>

function keysFor(table: Table, kind: 'primary_key' | 'foreign_key') {
  return new Set(Object.values(table.constraints).filter((key) => key.kind === kind).flatMap((key) => key.columns))
}

function columnsFor(table: Table) {
  return Object.values(table.columns).sort((first, second) => first.ordinal - second.ordinal)
}

function TableBox({ data, selected }: NodeProps<TableNode>) {
  const { table, expanded, onToggle } = data
  const primary = keysFor(table, 'primary_key')
  const foreign = keysFor(table, 'foreign_key')
  return (
    <article className={selected ? 'schema-node is-selected' : 'schema-node'}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className="schema-node-head">
        <strong title={tableLabel(table)}>{tableLabel(table)}</strong>
        <button className="nodrag nopan" type="button" aria-expanded={expanded}
          aria-label={`${expanded ? 'Collapse' : 'Expand'} ${tableLabel(table)}`}
          onClick={(event) => { event.stopPropagation(); onToggle(table.id) }}>{expanded ? '−' : '+'}</button>
      </div>
      {expanded ? <ul className="nowheel schema-node-columns">
        {columnsFor(table).map((column) => (
          <li key={column.id}><code>{column.name}</code><span>{primary.has(column.name) ? 'PK ' : ''}{foreign.has(column.name) ? 'FK ' : ''}{column.data_type ?? 'Unknown'}</span></li>
        ))}
      </ul> : <p>{Object.keys(table.columns).length} columns · {primary.size} PK · {foreign.size} FK</p>}
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </article>
  )
}

const nodeTypes = { schemaTable: TableBox }

function TableDetails({ table, snapshot, graph }: { table: Table; snapshot: Snapshot; graph: Graph }) {
  const [destination, setDestination] = useState('')
  const [traversal, setTraversal] = useState<Traversal | null>(null)
  const [error, setError] = useState('')
  const primary = keysFor(table, 'primary_key')
  const foreign = keysFor(table, 'foreign_key')

  useEffect(() => {
    const controller = new AbortController()
    setTraversal(null)
    setError('')
    schemaApi.traversal(snapshot.id, table.id, destination, controller.signal).then((result) => {
      if (!controller.signal.aborted) setTraversal(result)
    }).catch((failure) => { if (!controller.signal.aborted) setError(schemaError(failure)) })
    return () => controller.abort()
  }, [snapshot.id, table.id, destination])

  const labels = (ids: string[]) => ids.map((id) => tableLabel(snapshot.document.tables[id])).join(', ') || 'None'
  return (
    <section className="schema-details" aria-label="Table details">
      <h3>{tableLabel(table)}</h3>
      <p className="schema-source">{sourceLabel(table.source)}{table.model ? ` · ORM model ${table.model}` : ''}</p>
      {!!table.properties.length && <p>{table.properties.join(' · ')}</p>}
      <div className="schema-table-wrap" tabIndex={0} role="region" aria-label="Selected table columns"><table>
        <caption className="sr-only">Columns</caption>
        <thead><tr><th>Name</th><th>Data type</th><th>Nullability</th><th>Default or generated</th><th>Source</th></tr></thead>
        <tbody>{columnsFor(table).map((column) => (
          <tr key={column.id}>
            <th scope="row"><code>{column.name}</code>{primary.has(column.name) && <span className="schema-tag">PK</span>}
              {foreign.has(column.name) && <span className="schema-tag">FK</span>}</th>
            <td>{column.data_type ?? 'Unresolved'}</td>
            <td>{column.nullable === null ? 'Unresolved' : column.nullable ? 'Nullable' : 'Required'}</td>
            <td>{[column.default, column.generated, ...column.properties].filter(Boolean).join(' · ') || '—'}</td>
            <td className="schema-source">{sourceLabel(column.source)}</td>
          </tr>
        ))}</tbody>
      </table></div>
      <div className="schema-detail-grid">
        <section>
          <h4>Constraints</h4>
          {Object.keys(table.constraints).length === 0 && <p>None extracted.</p>}
          <ul>{Object.values(table.constraints).map((key) => <li key={key.id}>
            <strong>{key.name || key.kind.replaceAll('_', ' ')}</strong>
            <p>{key.columns.join(', ')}{key.target_table && ` → ${key.target_schema}.${key.target_table}(${key.target_columns.join(', ') || 'primary key'})`}
              {key.expression && ` · ${key.expression}`}{key.options.length > 0 && ` · ${key.options.join(' · ')}`}</p>
            <small className="schema-source">{sourceLabel(key.source)}</small>
          </li>)}</ul>
        </section>
        <section>
          <h4>Indexes</h4>
          {Object.keys(table.indexes).length === 0 && <p>None extracted.</p>}
          <ul>{Object.values(table.indexes).map((index) => <li key={index.id}>
            <strong>{index.name}</strong>
            <p>{index.unique ? 'Unique · ' : ''}{index.method && `${index.method} · `}{index.terms.join(', ')}
              {index.include.length > 0 && ` · includes ${index.include.join(', ')}`}
              {index.predicate && ` · where ${index.predicate}`}{index.options.length > 0 && ` · ${index.options.join(' · ')}`}</p>
            <small className="schema-source">{sourceLabel(index.source)}</small>
          </li>)}</ul>
        </section>
        {table.orm_relationships.length > 0 && <section>
          <h4>ORM relationships</h4>
          <ul>{table.orm_relationships.map((link) => <li key={link.id}>
            <strong>{link.name}</strong><p>{link.model}{!link.target_id && ' · Unresolved'}</p>
            <small className="schema-source">{sourceLabel(link.source)}</small>
          </li>)}</ul>
        </section>}
      </div>
      <div className="schema-traversal">
        <h4>Foreign-key dependencies</h4>
        {!!error && <p role="alert">{error}</p>}
        {traversal && <dl>
          <div><dt>Parents</dt><dd>{labels(traversal.parents)}</dd></div>
          <div><dt>Children</dt><dd>{labels(traversal.children)}</dd></div>
          <div><dt>Referenced transitively</dt><dd>{labels(traversal.ancestors)}</dd></div>
          <div><dt>Dependents transitively</dt><dd>{labels(traversal.descendants)}</dd></div>
        </dl>}
        <label>Find a path to
          <select value={destination} onChange={(event) => setDestination(event.currentTarget.value)}>
            <option value="">Choose a table</option>
            {Object.values(snapshot.document.tables).map((target) => <option key={target.id} value={target.id}>{tableLabel(target)}</option>)}
          </select>
        </label>
        {destination && traversal && <p role="status">{traversal.path
          ? traversal.path.map((id) => tableLabel(snapshot.document.tables[id])).join(' → ')
          : 'No directed foreign-key path.'}</p>}
        {graph.cycles.some((group) => group.includes(table.id)) && <p>This table participates in a foreign-key cycle.</p>}
      </div>
    </section>
  )
}

export function SchemaGraph({ snapshot, graph, selected, onSelect }: {
  snapshot: Snapshot; graph: Graph; selected: string; onSelect: (id: string) => void
}) {
  const [search, setSearch] = useState('')
  const [namespace, setNamespace] = useState('')
  const [relationshipFilter, setRelationshipFilter] = useState('all')
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [instance, setInstance] = useState<ReactFlowInstance<TableNode, Edge> | null>(null)
  const [view, setView] = useState<'graph' | 'table'>('graph')
  const [rowLimit, setRowLimit] = useState(25)
  const needle = useDeferredValue(search.trim().toLowerCase())
  const tables = useMemo(
    () => Object.values(snapshot.document.tables).sort((a, b) => tableLabel(a).localeCompare(tableLabel(b))),
    [snapshot],
  )
  const visible = useMemo(() => tables.filter((table) => (!namespace || table.schema_name === namespace)
    && (!needle || tableLabel(table).toLowerCase().includes(needle))), [tables, namespace, needle])
  const shownRelationships = useMemo(() => graph.relationships.filter((edge) => relationshipFilter === 'all' || edge.kind === relationshipFilter),
    [graph, relationshipFilter])
  const shownIds = useMemo(() => new Set(visible.map((table) => table.id)), [visible])
  const visibleRelationships = useMemo(() => shownRelationships.filter((edge) => shownIds.has(edge.source) && shownIds.has(edge.target)),
    [shownRelationships, shownIds])
  const linked = useMemo(() => {
    const counts = new Map<string, number>()
    for (const edge of visibleRelationships) {
      counts.set(edge.source, (counts.get(edge.source) ?? 0) + 1)
      if (edge.source !== edge.target) counts.set(edge.target, (counts.get(edge.target) ?? 0) + 1)
    }
    return counts
  }, [visibleRelationships])
  const connected = useMemo(() => new Set(visibleRelationships.filter((edge) => edge.source === selected || edge.target === selected)
    .flatMap((edge) => [edge.source, edge.target])), [visibleRelationships, selected])
  const toggle = useCallback((id: string) => setExpanded((current) => {
    const next = new Set(current)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    return next
  }), [])
  const nodes = useMemo<TableNode[]>(() => view === 'table' ? [] : visible.map((table, index) => ({
    id: table.id, type: 'schemaTable', position: { x: (index % 3) * 360, y: Math.floor(index / 3) * 310 },
    data: {
      table, expanded: expanded.has(table.id),
      onToggle: toggle,
    },
    selected: selected === table.id,
    className: selected && connected.has(table.id) ? 'schema-related' : '',
    ariaLabel: tableLabel(table),
  })), [visible, expanded, selected, connected, toggle, view])
  const edges = useMemo<Edge[]>(() => view === 'table' ? [] : visibleRelationships.map((edge) => {
    const active = selected === edge.source || selected === edge.target
    return {
      id: edge.id, source: edge.source, target: edge.target,
      label: active ? edge.label : undefined, markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: active ? 'var(--accent)' : 'var(--muted)', strokeWidth: active ? 2.6 : 1.4,
        strokeDasharray: edge.kind === 'orm' ? '5 5' : undefined },
    }
  }), [visibleRelationships, selected, view])
  const table = snapshot.document.tables[selected]

  function selectTable(id: string) {
    onSelect(id)
    const position = nodes.find((node) => node.id === id)?.position
    if (position) void instance?.setCenter(position.x + 120, position.y + 50, {
      zoom: 0.9, duration: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : 200,
    })
  }

  return (
    <>
      <div className="schema-tools">
        <label>Search tables<input type="search" value={search} onChange={(event) => { setSearch(event.currentTarget.value); setRowLimit(25) }} /></label>
        <label>Schema<select value={namespace} onChange={(event) => setNamespace(event.currentTarget.value)}>
          <option value="">All schemas</option>
          {Object.keys(snapshot.document.namespaces).sort().map((value) => <option key={value}>{value}</option>)}
        </select></label>
        <label>Relationships<select value={relationshipFilter} onChange={(event) => setRelationshipFilter(event.currentTarget.value)}>
          <option value="all">All relationships</option><option value="foreign_key">Foreign keys</option><option value="orm">ORM declarations</option>
        </select></label>
        <label>Inspect table<select value={shownIds.has(selected) ? selected : ''} onChange={(event) => selectTable(event.currentTarget.value)}>
          <option value="">Choose a table</option>
          {visible.map((item) => <option key={item.id} value={item.id}>{tableLabel(item)}</option>)}
        </select></label>
      </div>
      <div className="schema-view-controls" role="group" aria-label="Dependency display">
        <button type="button" className="button button-outline button-small" aria-pressed={view === 'graph'} onClick={() => setView('graph')}>Graph</button>
        <button type="button" className="button button-outline button-small" aria-pressed={view === 'table'} onClick={() => setView('table')}>Tables and relationships</button>
        <span>{visible.length} tables · {visibleRelationships.length} relationships</span>
      </div>
      {visible.length === 0 ? <p className="schema-empty">{tables.length ? 'No tables match this search.' : 'No tables were extracted. Review the parsing diagnostics.'}</p> : view === 'graph' ? (
        <div className="schema-flow" role="region" aria-label="Schema dependency graph">
          <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} nodesDraggable={false} nodesConnectable={false}
            elementsSelectable={false} fitView minZoom={0.08} maxZoom={2} onInit={setInstance}
            onlyRenderVisibleElements={visible.length > 40}
            onNodeClick={(_, node) => onSelect(node.id)}
            defaultEdgeOptions={{ labelStyle: { fill: 'var(--ink)' }, labelBgStyle: { fill: 'var(--surface)' } }}>
            <Background color="var(--border)" gap={18} />
            <Controls showInteractive={false} />
            {visible.length > 9 && <MiniMap pannable zoomable nodeColor="var(--accent)" maskColor="var(--accent-soft)"
              style={{ width: 96, height: 62 }} />}
          </ReactFlow>
        </div>
      ) : <>
        <div className="schema-table-wrap" tabIndex={0} role="region" aria-label="Tables and relationships">
          <table><caption className="sr-only">Tables and relationship counts</caption>
            <thead><tr><th scope="col">Table</th><th scope="col">Columns</th><th scope="col">Primary key columns</th>
              <th scope="col">Foreign key columns</th><th scope="col">Visible relationships</th></tr></thead>
            <tbody>{visible.slice(0, rowLimit).map((row) => <tr key={row.id}>
              <th scope="row"><button type="button" className="graph-table-link" aria-pressed={selected === row.id}
                onClick={() => selectTable(row.id)}>{tableLabel(row)}</button></th>
              <td>{Object.keys(row.columns).length}</td><td>{keysFor(row, 'primary_key').size}</td>
              <td>{keysFor(row, 'foreign_key').size}</td><td>{linked.get(row.id) ?? 0}</td>
            </tr>)}</tbody>
          </table>
        </div>
        {visible.length > rowLimit && <button type="button" className="button button-outline button-small"
          onClick={() => setRowLimit(rowLimit + 25)}>Show more tables</button>}
        {!!visibleRelationships.length && <details className="schema-notes">
          <summary>Relationship targets ({visibleRelationships.length})</summary>
          <div className="schema-table-wrap" role="region" aria-label="Relationship targets" tabIndex={0}>
            <table><caption className="sr-only">Relationship targets</caption>
              <thead><tr><th scope="col">From</th><th scope="col">To</th><th scope="col">Relationship</th></tr></thead>
              <tbody>{visibleRelationships.slice(0, rowLimit).map((edge) => <tr key={edge.id}>
                <th scope="row">{tableLabel(snapshot.document.tables[edge.source])}</th>
                <td>{tableLabel(snapshot.document.tables[edge.target])}</td>
                <td>{edge.label || edge.kind.replaceAll('_', ' ')}</td>
              </tr>)}</tbody>
            </table>
          </div>
          {visibleRelationships.length > rowLimit && <button type="button" className="button button-outline button-small"
            onClick={() => setRowLimit(rowLimit + 25)}>Show more relationships</button>}
        </details>}
      </>}
      {table && <TableDetails key={`${snapshot.id}-${table.id}`} table={table} snapshot={snapshot} graph={graph} />}
    </>
  )
}
