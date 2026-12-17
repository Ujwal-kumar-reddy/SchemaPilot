import { useEffect, useRef } from 'react'
import { PostgreSQL, sql } from '@codemirror/lang-sql'
import { HighlightStyle, syntaxHighlighting } from '@codemirror/language'
import { tags } from '@lezer/highlight'
import { basicSetup, EditorView } from 'codemirror'

const theme = EditorView.theme({
  '&': { minHeight: '220px', backgroundColor: 'var(--surface)', color: 'var(--ink)' },
  '.cm-scroller': { fontFamily: 'var(--mono)', overflow: 'auto', maxHeight: '440px' },
  '.cm-gutters': { backgroundColor: 'var(--subtle)', color: 'var(--muted)', borderRight: '1px solid var(--border)' },
  '.cm-activeLine, .cm-activeLineGutter': { backgroundColor: 'color-mix(in srgb, var(--accent) 9%, transparent)' },
  '.cm-cursor': { borderLeftColor: 'var(--accent)' },
  '.cm-content': { padding: '8px 0' },
  '.cm-line': { padding: '0 10px' },
})

const syntax = HighlightStyle.define([
  { tag: [tags.keyword, tags.operatorKeyword, tags.typeName], color: 'var(--accent)', fontWeight: '650' },
  { tag: [tags.literal, tags.number, tags.bool, tags.string], color: 'var(--warn)' },
  { tag: tags.comment, color: 'var(--muted)', fontStyle: 'italic' },
  { tag: [tags.name, tags.operator, tags.punctuation], color: 'var(--ink)' },
])

export function SqlEditor({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const host = useRef<HTMLDivElement>(null)
  const view = useRef<EditorView | null>(null)
  const syncing = useRef(false)
  const callback = useRef(onChange)
  callback.current = onChange
  const start = useRef(value)

  useEffect(() => {
    if (!host.current) return
    const editor = new EditorView({
      parent: host.current, doc: start.current,
      extensions: [basicSetup, sql({ dialect: PostgreSQL }), syntaxHighlighting(syntax), theme, EditorView.lineWrapping,
        EditorView.contentAttributes.of({ 'aria-label': label, 'aria-multiline': 'true' }),
        EditorView.updateListener.of((update) => {
          if (update.docChanged && !syncing.current) {
            callback.current(update.state.doc.toString())
          }
        })],
    })
    view.current = editor
    return () => {
      view.current = null
      editor.destroy()
    }
  }, [label])

  useEffect(() => {
    const editor = view.current
    if (editor && editor.state.doc.toString() !== value) {
      syncing.current = true
      editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: value } })
      syncing.current = false
    }
  }, [value])

  return <div className="migration-editor" ref={host} />
}

type DiffLine = { sign: ' ' | '+' | '-'; line: string }
const diffLimit = 250

function difference(left: string[], right: string[]): DiffLine[] {
  const lengths = Array.from({ length: left.length + 1 }, () => new Uint16Array(right.length + 1))
  for (let i = left.length - 1; i >= 0; i--) {
    for (let j = right.length - 1; j >= 0; j--) {
      lengths[i][j] = left[i] === right[j] ? 1 + lengths[i + 1][j + 1] : Math.max(lengths[i + 1][j], lengths[i][j + 1])
    }
  }
  const result: DiffLine[] = []
  let i = 0
  let j = 0
  while (i < left.length || j < right.length) {
    if (i < left.length && j < right.length && left[i] === right[j]) {
      result.push({ sign: ' ', line: left[i++] })
      j++
    } else if (j < right.length && (i === left.length || lengths[i][j + 1] > lengths[i + 1][j])) {
      result.push({ sign: '+', line: right[j++] })
    } else {
      result.push({ sign: '-', line: left[i++] })
    }
  }
  return result
}

export function SqlDiff({ original, edited }: { original: string; edited: string }) {
  const old = original.split('\n')
  const next = edited.split('\n')
  return <>
    {(old.length > diffLimit || next.length > diffLimit) && <p>Showing the first {diffLimit} lines in each script.</p>}
    <pre className="migration-code migration-diff" aria-label="SQL changes">{difference(old.slice(0, diffLimit), next.slice(0, diffLimit)).map((row, idx) =>
      <span key={idx} data-change={row.sign}>{row.sign} {row.line}{'\n'}</span>)}</pre>
  </>
}
