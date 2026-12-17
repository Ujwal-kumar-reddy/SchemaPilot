import { Activity, ArrowUpRight, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { checkHealth, type HealthState } from '../services/health'

export function SystemStatus() {
  const [health, setHealth] = useState<HealthState | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    void checkHealth(controller.signal).then((result) => {
      if (!controller.signal.aborted) setHealth(result)
    })
    return () => controller.abort()
  }, [attempt])

  return (
    <section className="workspace-panel" aria-labelledby="status-label">
      <div className="panel-heading">
        <div className="panel-title">
          <Activity size={18} aria-hidden="true" /><h2 id="status-label">System status</h2>
        </div>
        <button className="button button-outline button-small" type="button" disabled={!health} onClick={() => {
          setHealth(null)
          setAttempt(attempt + 1)
        }}>
          <RefreshCw size={14} aria-hidden="true" /> Refresh
        </button>
      </div>
      <div role="status" aria-live="polite" className="status-content">
        <dl className="status-rows">
          <div>
            <dt>API service</dt>
            <dd className="status-pill" data-state={health?.api ?? 'checking'}>
              {health ? (health.api === 'online' ? 'Online' : 'Unreachable') : 'Checking'}
            </dd>
          </div>
          <div>
            <dt>PostgreSQL</dt>
            <dd className="status-pill" data-state={health?.database ?? 'checking'}>
              {health ? { ready: 'Ready', unavailable: 'Unavailable', unknown: 'Unknown' }[health.database] : 'Checking'}
            </dd>
          </div>
        </dl>
        {health?.api === 'unreachable' && <p className="status-message">Start the API service, then refresh.</p>}
        {health?.database === 'unavailable' && <p className="status-message">Check PostgreSQL and the API connection settings.</p>}
        {health?.api === 'online' && health.database === 'unknown' && <p className="status-message">The API responded, but its database check could not be confirmed.</p>}
      </div>
      <a className="panel-link" href="/api/docs" target="_blank" rel="noreferrer">
        API documentation <ArrowUpRight size={15} aria-hidden="true" />
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
    </section>
  )
}
