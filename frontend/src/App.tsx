
import { useCallback, useEffect, useMemo, useState } from 'react'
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
  skipped_duplicates: number
}

async function fetchDashboard() {
  const [
    summaryResponse,
    recordsResponse,
    analyticsResponse,
  ] = await Promise.all([
    fetch('/api/summary'),
    fetch('/api/records'),
    fetch('/api/analytics'),
  ])

  if (
    !summaryResponse.ok ||
    !recordsResponse.ok ||
    !analyticsResponse.ok
  ) {
    throw new Error('Unable to fetch healthcare data')
  }

  const summaryData: Summary = await summaryResponse.json()
  const recordsData: LabRecord[] = await recordsResponse.json()
  const analyticsData: AnalyticsData = await analyticsResponse.json()

  return { summaryData, recordsData, analyticsData }
}

function App() {
  const [summary, setSummary] = useState<Summary | null>(null)
  const [records, setRecords] = useState<LabRecord[]>([])
  const [search, setSearch] = useState('')
  const [filter, setFilter] = useState('all')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadResult, setUploadResult] = useState<UploadResult | null>(null)
  const [uploadError, setUploadError] = useState('')
  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null)

  const loadData = useCallback(() => {
    return fetchDashboard().then(({ summaryData, recordsData, analyticsData }) => {
      setSummary(summaryData)
      setRecords(recordsData)
      setAnalytics(analyticsData)
    }).catch((err: unknown) => {
      setError(err instanceof Error ? err.message : String(err))
    }).finally(() => {
      setLoading(false)
    })
  }, [])


  const refreshData = () => {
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

      const response = await fetch('/api/upload', {
        method: 'POST',
        body: formData,
      })

      const result = await response.json()

        if (!response.ok) {
          throw new Error(
            typeof result.detail === 'string'
              ? result.detail
              : 'CSV upload failed'
          )
        }

        setUploadResult(result as UploadResult)
        setSelectedFile(null)

        // Reload summary and records from FastAPI
        await refreshData()
      } catch (err) {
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

  const filteredRecords = useMemo(() => {
    return records.filter((record) => {
      const matchesStatus = filter === 'all' || record.status === filter

      const keyword = search.toLowerCase().trim()
      const matchesSearch =
        record.patient_id.toLowerCase().includes(keyword) ||
        record.source_id.toLowerCase().includes(keyword) ||
        record.test_code.toLowerCase().includes(keyword)

      return matchesStatus && matchesSearch
    })
  }, [records, search, filter])

  return (
    <main className="dashboard">
      <header className="dashboard-header">
        <div>
          <h1>Healthcare Data Quality Dashboard</h1>
          <p>Automated Laboratory Data Monitoring</p>
          <small>Synthetic data only · Not for clinical decision-making</small>
        </div>

        <button onClick={() => void refreshData()} disabled={loading}>
          {loading ? 'Loading...' : 'Refresh Data'}
        </button>
      </header>

      {error && <p className="error">{error}</p>}

      <section className="upload-panel">
        <div>
          <h2>Upload Laboratory Data</h2>
          <p>
            Upload a synthetic CSV file to automatically validate
            and import laboratory records.
          </p>
        </div>

        <div className="upload-controls">
          <input
            type="file"
            accept=".csv,text/csv"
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
            <p>Imported: {uploadResult.imported}</p>
            <p>Invalid: {uploadResult.invalid}</p>
            <p>
              Skipped duplicates: {uploadResult.skipped_duplicates}
            </p>
          </div>
        )}
      </section>

      <section className="stats">
        <div className="stat-card">
          <h3>Total Records</h3>
          <strong>{summary?.total_records ?? '—'}</strong>
        </div>

        <div className="stat-card">
          <h3>Valid Records</h3>
          <strong>{summary?.valid_records ?? '—'}</strong>
        </div>

        <div className="stat-card">
          <h3>Invalid Records</h3>
          <strong>{summary?.invalid_records ?? '—'}</strong>
        </div>

        <div className="stat-card">
          <h3>Validation Pass Rate</h3>
          <strong>
            {summary?.data_quality_pass_rate != null ? `${summary.data_quality_pass_rate}%` : '—'}
          </strong>
        </div>
      </section>

      {summary && summary.total_records > 0 && <Analytics data={analytics} />}

      <section className="records">
        <div className="records-header">
          <div>
            <h2>Laboratory Records</h2>
            <p>{filteredRecords.length} records displayed</p>
          </div>

          <div className="controls">
            <input
              type="search"
              placeholder="Search patient, source or test..."
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />

            <select
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
            >
              <option value="all">All Records</option>
              <option value="valid">Valid</option>
              <option value="invalid">Invalid</option>
            </select>
          </div>
        </div>

        <div className="table-container">
          <table>
            <thead>
              <tr>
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
              {filteredRecords.map((record) => (
                <tr key={record.id}>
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
                          <div className="issue" key={issue.code}>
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

          {!loading && !error && filteredRecords.length === 0 && (
            <p className="empty">
              {summary?.total_records === 0
                ? 'No records yet. Upload a synthetic CSV to get started.'
                : 'No matching records found.'}
            </p>
          )}
        </div>
      </section>
    </main>
  )
}

export default App
