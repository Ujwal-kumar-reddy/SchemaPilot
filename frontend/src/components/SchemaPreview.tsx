import { Database, GitCompareArrows, KeyRound, Link2, Table2 } from 'lucide-react'

export function SchemaPreview() {
  return (
    <figure className="schema-preview">
      <figcaption className="preview-header">
        <span><Database size={15} aria-hidden="true" /> Commerce schema</span>
        <span className="preview-label">Sample schema</span>
      </figcaption>
      <div className="preview-canvas">
        <div className="preview-table">
          <div className="preview-table-title"><Table2 size={15} aria-hidden="true" /> customers</div>
          <div className="preview-row">
            <KeyRound size={12} /><span>id <abbr title="Primary key">PK</abbr></span><span>uuid</span>
          </div>
          <div className="preview-row"><span /><span>email</span><span>text</span></div>
          <div className="preview-row"><span /><span>created_at</span><span>timestamptz</span></div>
        </div>
        <div className="schema-connector" aria-hidden="true"><span /><i /><span /></div>
        <div className="preview-table">
          <div className="preview-table-title"><Table2 size={15} aria-hidden="true" /> orders</div>
          <div className="preview-row">
            <KeyRound size={12} /><span>id <abbr title="Primary key">PK</abbr></span><span>uuid</span>
          </div>
          <div className="preview-row linked-row">
            <Link2 size={12} /><span>customer_id <abbr title="Foreign key">FK</abbr></span><span>uuid</span>
          </div>
          <div className="preview-row"><span /><span>status</span><span>text</span></div>
        </div>
      </div>
      <div className="preview-footer">
        <GitCompareArrows size={17} aria-hidden="true" />
        <span>Foreign key</span>
        <code>orders.customer_id <span>→</span> customers.id</code>
      </div>
    </figure>
  )
}
