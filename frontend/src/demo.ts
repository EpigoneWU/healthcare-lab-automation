import data from './demo.json'

// The demo uses a separate page load and never falls back to live endpoints.
export const isDemo = window.location.protocol === 'file:' || new URLSearchParams(window.location.search).has('demo')

export function demoResponse(url: URL, method = 'GET') {
  if (method !== 'GET') return new Response(null, { status: 405 })
  const params = url.searchParams
  function page(rows: unknown[]) {
    const start = Number(params.get('offset') ?? 0)
    const limit = Number(params.get('limit') ?? 25)
    return Response.json(rows.slice(start, start + limit), {
      headers: { 'X-Total-Count': String(rows.length) },
    })
  }
  switch (url.pathname) {
    case '/api/summary': return Response.json(data.summary)
    case '/api/analytics': return Response.json(data.analytics)
    case '/api/audit': return page(data.audit)
    case '/api/imports': return page(data.audit.filter(event => event.action === 'import'))
    case '/api/records': {
      const term = (params.get('search') ?? '').trim().toLowerCase()
      const status = params.get('status')
      return page(data.records.filter(row =>
        (!status || row.status === status) &&
        [row.source_id, row.patient_id, row.test_code].some(field => field.toLowerCase().includes(term))
      ))
    }
    default: return new Response(null, { status: 404 })
  }
}
