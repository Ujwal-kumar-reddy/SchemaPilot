export type HealthState = {
  api: 'online' | 'unreachable'
  database: 'ready' | 'unavailable' | 'unknown'
}

type HealthResponse = { status?: string; database?: string }

async function readHealth(path: string, signal: AbortSignal) {
  const response = await fetch(`/api/v1/health/${path}`, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(8000)]),
    cache: 'no-store',
  })
  const body: HealthResponse | null = await response.json()
  return { status: response.status, body }
}

export async function checkHealth(signal: AbortSignal): Promise<HealthState> {
  const [live, ready] = await Promise.allSettled([
    readHealth('live', signal),
    readHealth('ready', signal),
  ])

  let database: HealthState['database'] = 'unknown'
  if (ready.status === 'fulfilled') {
    const { status, body } = ready.value
    if (status === 200 && body?.status === 'ok' && body.database === 'ok') database = 'ready'
    if (status === 503 && body?.status === 'unavailable' && body.database === 'unavailable') {
      database = 'unavailable'
    }
  }

  const liveConfirmed = live.status === 'fulfilled' && live.value.status === 200
    && live.value.body?.status === 'ok'

  return { api: liveConfirmed || database !== 'unknown' ? 'online' : 'unreachable', database }
}
