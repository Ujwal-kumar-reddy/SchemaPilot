import { fireEvent, render, screen, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { SchemaComparison } from './SchemaComparison'
import type { SnapshotSummary } from '../../services/schema'

const snapshot = (id: string, label: string): SnapshotSummary => ({
  id, label, repository_id: 'repository', repository_name: 'schema.sql', created_at: '',
  engine_version: 'test', table_count: 1, diagnostic_count: 0, dialect: 'postgres',
})

test('compares selected snapshots, filters changes, and opens the proper version for a removed table', async () => {
  const open = vi.fn()
  const source = { file_id: 'source', path: 'schema.sql', language: 'sql', line: 2, statement: 1 }
  const fetcher = vi.fn(async () => new Response(JSON.stringify({
    findings: [
      { id: 'removed', change: 'removed', object_type: 'table', name: 'public.before', table_id: 'before-table',
        description: 'Table public.before was removed.', previous: { name: 'before' }, current: null, sources: [source] },
      { id: 'added', change: 'added', object_type: 'table', name: 'public.after', table_id: 'after-table',
        description: 'Table public.after was added.', previous: null, current: { name: 'after' }, sources: [source] },
    ],
    total: 2, next_offset: null,
  })))
  vi.stubGlobal('fetch', fetcher)
  render(<MemoryRouter><SchemaComparison history={[snapshot('old', 'Baseline'), snapshot('new', 'Current')]}
    more={false} loadMore={() => {}} active="new" inspect={open} /></MemoryRouter>)
  expect(screen.getByRole('button', { name: 'Compare selected versions' })).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Before'), { target: { value: 'old' } })
  fireEvent.click(screen.getByRole('button', { name: 'Compare selected versions' }))
  expect(await screen.findByText('2 structural findings · 2 loaded')).toBeVisible()
  fireEvent.change(screen.getByLabelText('Change type'), { target: { value: 'removed' } })
  expect(screen.queryByText('public.after')).not.toBeInTheDocument()
  const finding = screen.getByText('public.before').closest('li')!
  fireEvent.click(within(finding).getByRole('button', { name: 'Inspect change' }))
  expect(within(finding).getByText('schema.sql · line 2 · statement 1')).toBeVisible()
  fireEvent.click(within(finding).getByRole('button', { name: 'View table' }))
  expect(open).toHaveBeenCalledWith('old', 'before-table')
})
