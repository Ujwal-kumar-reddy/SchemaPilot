import { useState } from 'react'
import { Download } from 'lucide-react'

const formats = ['pdf', 'json', 'csv'] as const

export function ReportDownloads({ path, name, params, disabled = false }: {
  path: string; name: string; params?: Record<string, string>; disabled?: boolean
}) {
  const [busy, setBusy] = useState('')
  const [message, setMessage] = useState('')
  const [failed, setFailed] = useState(false)

  async function download(format: typeof formats[number]) {
    setBusy(format)
    setMessage('')
    setFailed(false)
    let url = ''
    try {
      const query = new URLSearchParams({ ...params, format })
      const response = await fetch('/api/v1/reports/' + path + '?' + query, {
        credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(45_000),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        throw new Error(body?.detail?.message || 'The report could not be downloaded.')
      }
      url = URL.createObjectURL(await response.blob())
      const link = document.createElement('a')
      link.href = url
      link.download = 'schemapilot-' + name + '.' + format
      document.body.append(link)
      link.click()
      link.remove()
      setMessage(format.toUpperCase() + ' report downloaded.')
    } catch (error) {
      setFailed(true)
      setMessage(error instanceof Error ? error.message : 'Report download failed.')
    } finally {
      if (url) window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      setBusy('')
    }
  }

  return <div className="report-actions" role="group" aria-label="Report downloads">
    <Download size={16} aria-hidden="true" />
    {formats.map((format) => <button type="button" className="button button-outline button-small" key={format}
      onClick={() => { void download(format) }} disabled={!!busy || disabled}
      aria-label={'Download ' + format.toUpperCase() + ' report'}>
      {busy === format ? 'Preparing…' : format.toUpperCase()}
    </button>)}
    {message && <p role={failed ? 'alert' : 'status'}>{message}</p>}
  </div>
}
