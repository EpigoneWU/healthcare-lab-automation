import { useNotifications } from './useNotifications'
import { Notifications } from './Notifications'
import Tasks from './Tasks'
import Monitor from './Monitor'
import Assistant from "./Assistant"
import Security from './Security'
import Integrations from "./Integrations"
import Reports from "./Reports"
import Insights from "./Insights"
import Registry from "./Registry"
import Patients from "./Patients"
import Reviews from "./Reviews"
import Password from './Password'
import Accounts from './Accounts'
import type { Identity } from './Access'
import { isDemo } from './demo'
import { FlaskConical, RefreshCw, Layers, CircleCheck, TriangleAlert, Gauge, ArrowRight } from 'lucide-react'
import { request } from './api'
import Activity from './Activity'
import { usePage } from './usePage'

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import './App.css'
import Analytics from './Analytics'
import type { AnalyticsData } from './Analytics'

type Summary = {
  total_records: number
  valid_records: number
  invalid_records: number
  validation_issues: number
  data_quality_pass_rate: number | null
}

type ValidationIssue = {
  code: string
  message: string
}

type LabRecord = {
  id: number
  format: string
  source_id: string
  patient_id: string
  test_code: string
  result: string
  unit: string
  status: 'valid' | 'invalid'
  issues: ValidationIssue[]
}

type UploadResult = {
  message: string
  filename: string
  imported: number
  invalid: number
  skipped_unsupported?: number
  skipped_duplicates: number
}

async function fetchDashboard() {
  const [
    summaryResponse,
    analyticsResponse,
  ] = await Promise.all([
    request('/api/summary'),
    request('/api/analytics'),
  ])

  if (
    !summaryResponse.ok ||
    !analyticsResponse.ok
  ) {
    throw new Error('Unable to fetch healthcare data')
  }

  const summaryData: Summary = await summaryResponse.json()
  const analyticsData: AnalyticsData = await analyticsResponse.json()

  return { summaryData, analyticsData }
}

function App({ onLogout, identity }: { onLogout?: () => void; identity?: Identity }) {
  const mast = useRef<HTMLElement>(null)
  useLayoutEffect(() => {
    const nav = mast.current!
    const root = document.documentElement
    const measure = () => root.style.setProperty('--mast-height', nav.offsetHeight + 'px')
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(nav)
    const anchor = document.getElementById(location.hash.slice(1))
    anchor?.scrollIntoView()
    return () => {
      observer.disconnect()
      root.style.removeProperty('--mast-height')
    }
  }, [])
  const viewer = identity?.role === 'viewer'
  const canImport = identity?.role !== 'analyst' || identity.imports !== false
  const canWrite = !isDemo && !viewer
  const [summary, setSummary] = useState<Summary | null>(null)
  const [focusTask, setFocusTask] = useState<{ id: number; done: boolean }>()
  const [decisions, setDecisions] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const centre = useNotifications(!isDemo && !viewer ? identity?.username : undefined, refresh + decisions)
  const [exporting, setExporting] = useState(false)
  const [exportError, setExportError] = useState(false)
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const fileInput = useRef<HTMLInputElement>(null)
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadResult, setUploadResult] = useState<UploadResult | null>(null)
  const [uploadError, setUploadError] = useState('')
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null)

  const loadData = useCallback(() => {
    return fetchDashboard().then(({ summaryData, analyticsData }) => {
      setSummary(summaryData)
      setAnalytics(analyticsData)
    }).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : String(err))
    }).finally(() => {
      setLoading(false)
    })
  }, [])


  const refreshData = () => {
    setRefresh(value => value + 1)
    setLoading(true)
    setError('')
    return loadData()
  }

  const handleUpload = async () => {
    if (!selectedFile || uploading) return

    setUploading(true)
    setUploadError('')
    setUploadResult(null)

    try {
      const formData = new FormData()
      formData.append('file', selectedFile)

      const isFhir = selectedFile.name.toLowerCase().endsWith('.json')
      const response = await request(isFhir ? '/api/fhir/import' : '/api/upload', {
        method: 'POST',
        body: formData,
      })

      const result = await response.json()

        if (!response.ok) {
          throw new Error(
            typeof result.detail === 'string'
              ? result.detail
              : 'Upload failed'
          )
        }

        setUploadResult(result as UploadResult)
        setSelectedFile(null)
        if (fileInput.current) fileInput.current.value = ''

        // Reload summary and records from FastAPI
        await refreshData()
      } catch (err) {
        setRefresh(value => value + 1)
        setUploadError(
          err instanceof Error ? err.message : String(err)
        )
      } finally {
        setUploading(false)
      }
  }


  useEffect(() => {
    void loadData()
  }, [loadData])

  const params = new URLSearchParams({ search: search.trim() })
  if (filter !== 'all') params.set('status', filter)
  const page = usePage<LabRecord>('/api/records?' + params, refresh)

  async function exportRecords(fhir: boolean) {
    setExporting(true)
    setExportError(false)
    try {
      const response = await request(fhir ? '/api/fhir/export' : '/api/records/invalid.csv')
      if (!response.ok) throw new Error()
      const link = document.createElement('a')
      link.href = URL.createObjectURL(await response.blob())
      link.download = fhir ? 'observations.json' : 'invalid-records.csv'
      link.click()
      setTimeout(() => URL.revokeObjectURL(link.href), 1000)
      setRefresh(value => value + 1)
    } catch {
      setExportError(true)
    } finally {
      setExporting(false)
    }
  }

  return (
    <main className="dashboard">
      <nav ref={mast} className="mast" aria-label="Dashboard navigation">
        <a className="wordmark" href="#overview"><FlaskConical size={22} /> Healthcare Lab</a>
        <div className="mast-links">
          <a href="#records">Records</a>
          {!isDemo && identity && !viewer && <a href="#tasks">Tasks</a>}
          {!isDemo && identity && !viewer && <a href="#notifications">Alerts {centre.page?.data ? '(' + centre.unread + ')' : ''}</a>}
          {!isDemo && identity && !viewer && <a href="#patients">Patients</a>}
          {!isDemo && identity && !viewer && <a href="#registry">Cancer registry</a>}
          {(isDemo || (identity && !viewer)) && <a href="#insights">Insights</a>}
          {!isDemo && identity && !viewer && <a href="#reports">Reports</a>}
          {!isDemo && identity && !viewer && <a href="#integrations">Integrations</a>}
          {!isDemo && <a href="#quality">Data quality</a>}
          {!isDemo && identity && !viewer && <a href="#monitor">Monitor</a>}
          {!isDemo && identity && !viewer && <a href="#assistant">Assistant</a>}
          {!viewer && <a href="#activity">Activity</a>}
          {identity && <a href="#security">Security</a>}
          {identity?.role === 'admin' && <a href="#accounts">Accounts</a>}
        </div>
        {identity && <span title={identity.username}>{identity.username} · {identity.role}</span>}
        {!isDemo && <a href="?demo=1">View demo</a>}
        {isDemo && window.location.protocol !== 'file:' && <a href="./">Exit demo</a>}
        {onLogout && <button onClick={onLogout}>Sign out</button>}
      </nav>
      <header id="overview" className="dashboard-header">
        <div>
          <div className="eyebrow">{isDemo ? 'Read-only demo' : 'Workspace'} · Synthetic data only</div>
          <h1>Lab data quality</h1>
          <p>Validation checks cover data format and units, not clinical interpretation.</p>
        </div>
        {isDemo ? (
          <a className="demo-link" href="#records" onClick={() => {
            page.reset()
            setSearch('')
            setFilter('invalid')
          }}>Review invalid records <ArrowRight size={17} /></a>
        ) : (
          <button onClick={() => void refreshData()} disabled={loading}>
            <RefreshCw size={16} /> {loading ? 'Loading...' : 'Refresh Data'}
          </button>
        )}
      </header>

      {error && <p className="error">{error}</p>}

      {canWrite && canImport && <section className="upload-panel">
        <div>
          <h2>Upload Laboratory Data</h2>
          <p>
            Upload synthetic CSV or FHIR R4 JSON (Observation or Bundle, up to 5 MiB).
          </p>
        </div>

        <div className="upload-controls">
          <input
            ref={fileInput}
            type="file"
            disabled={uploading}
            accept=".csv,.json,text/csv,application/json,application/fhir+json"
            onChange={(event) => {
              setSelectedFile(event.target.files?.[0] ?? null)
              setUploadResult(null)
              setUploadError('')
            }}
          />

          <button
            type="button"
            onClick={() => void handleUpload()}
            disabled={!selectedFile || uploading}
          >
            {uploading ? 'Processing...' : 'Upload & Validate'}
          </button>
        </div>

        {uploadError && (
          <p className="upload-error">{uploadError}</p>
        )}

        {uploadResult && (
          <div className="upload-result">
            <strong>{uploadResult.message}</strong>
            <p>File: {uploadResult.filename}</p>
            {uploadResult.skipped_unsupported !== undefined && (
              <p>Skipped unsupported resources: {uploadResult.skipped_unsupported}</p>
            )}
            <p>Imported: {uploadResult.imported}</p>
            <p>Invalid: {uploadResult.invalid}</p>
            <p>
              Skipped duplicates: {uploadResult.skipped_duplicates}
            </p>
          </div>
        )}
      </section>}

      <section className="stats">
        <div className="stat-card">
          <h3>Total Records <Layers size={19} /></h3>
          <strong>{summary?.total_records ?? '—'}</strong>
        </div>

        <div className="stat-card">
          <h3>Valid Records <CircleCheck size={19} /></h3>
          <strong>{summary?.valid_records ?? '—'}</strong>
        </div>

        <div className="stat-card">
          <h3>Invalid Records <TriangleAlert size={19} /></h3>
          <strong>{summary?.invalid_records ?? '—'}</strong>
        </div>

        <div className="stat-card">
          <h3>Validation Pass Rate <Gauge size={19} /></h3>
          <strong>
            {summary?.data_quality_pass_rate != null ? `${summary.data_quality_pass_rate}%` : '—'}
          </strong>
        </div>
      </section>

      {summary && summary.total_records > 0 && <Analytics data={analytics} />}

      <section className="records" id="records">
        <div className="records-header">
          <div>
            <h2>Laboratory Records</h2>
            <p>Search all records by patient, source or test.</p>
          </div>

          <div className="controls">
            <input
              type="search"
              aria-label="Search records"
              placeholder="Search patient, source or test..."
              value={search}
              onChange={(event) => { page.reset(); setSearch(event.target.value) }}
            />

            <select
              aria-label="Record status"
              value={filter}
              onChange={(event) => { page.reset(); setFilter(event.target.value) }}
            >
              <option value="all">All Records</option>
              <option value="valid">Valid</option>
              <option value="invalid">Invalid</option>
            </select>
            {canWrite && <button onClick={() => exportRecords(true)} disabled={exporting || !summary?.valid_records}>
              Export valid (FHIR)
            </button>}
            {canWrite && <button onClick={() => exportRecords(false)} disabled={exporting || !summary?.invalid_records}>
              Export all invalid (CSV)
            </button>}
          </div>
        </div>

        {exportError && <p role="alert">Export failed. Please try again.</p>}
        <div className="table-container">
          <table>
            <thead>
              <tr>
                <th>Format</th>
                <th>Source ID</th>
                <th>Patient ID</th>
                <th>Test</th>
                <th>Result</th>
                <th>Unit</th>
                <th>Status</th>
                <th>Validation Issues</th>
              </tr>
            </thead>

            <tbody>
              {page.rows.map((record) => (
                <tr key={record.id}>
                  <td>{record.format}</td>
                  <td>{record.source_id}</td>
                  <td>{record.patient_id}</td>
                  <td>{record.test_code}</td>
                  <td>{record.result || '—'}</td>
                  <td>{record.unit}</td>
                  <td>
                    <span className={`status ${record.status}`}>
                      {record.status}
                    </span>
                  </td>
                  <td>
                    {record.issues.length > 0
                      ? record.issues.map((issue) => (
                          <div className="issue" key={issue.message}>
                            <strong>{issue.code}</strong>
                            <span>{issue.message}</span>
                          </div>
                        ))
                      : '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {!loading && !error && page.ready && page.rows.length === 0 && (
            <p className="empty">
              {summary?.total_records === 0
                ? 'No records yet. Upload a synthetic CSV or FHIR JSON file to get started.'
                : 'No matching records found.'}
            </p>
          )}
        </div>
        {page.pager}
      </section>
      {!isDemo && identity && !viewer && <Patients admin={identity.role === "admin"} refresh={refresh} reload={refreshData} />}
      {!isDemo && identity && !viewer && <Registry refresh={refresh} reload={refreshData} />}
      {(isDemo || (identity && !viewer)) && <Insights refresh={refresh} />}
      {!isDemo && identity && !viewer && <Reports admin={identity.role === "admin"} refresh={refresh} />}
      {!isDemo && identity && !viewer && <Integrations canImport={canImport} admin={identity.role === "admin"} refresh={refresh} reload={refreshData} />}
      {!isDemo && identity && !viewer && <Tasks username={identity.username} admin={identity.role === 'admin'}
        refresh={refresh} reload={refreshData} open={(id, done) => setFocusTask({ id, done })} />}
      {!isDemo && identity && !viewer && <Notifications centre={centre} />}
      {!isDemo && identity && !viewer && <Monitor refresh={refresh + decisions} />}
      {!isDemo && identity && !viewer && <Assistant onDecision={() => setDecisions(v => v + 1)} refresh={refresh} reload={refreshData} />}
      {!isDemo && <Reviews focus={focusTask} clear={() => setFocusTask(undefined)} refresh={refresh} role={identity?.role} reload={refreshData} />}
      {!viewer && <div id="activity"><Activity refresh={refresh + decisions} canAudit={identity?.role !== 'analyst'} /></div>}
      {identity?.role === 'admin' && <Accounts username={identity.username} />}
      {identity && <Security admin={identity.role === 'admin'} />}
      {identity && <Password />}
    </main>
  )
}

export default App
