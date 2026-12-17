import { Database } from 'lucide-react'
import { Link } from 'react-router-dom'

export function Brand() {
  return (
    <Link className="brand" to="/" aria-label="SchemaPilot home">
      <span className="brand-mark"><Database size={19} strokeWidth={2.2} aria-hidden="true" /></span>
      <span>Schema<span className="brand-accent">Pilot</span></span>
    </Link>
  )
}
