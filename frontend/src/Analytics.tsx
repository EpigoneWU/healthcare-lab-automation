
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Legend,
} from 'recharts'

export type AnalyticsData = {
  status_distribution: {
    name: string
    value: number
  }[]
  issue_distribution: {
    code: string
    count: number
  }[]
  test_distribution: {
    test_code: string
    count: number
  }[]
}

type Props = {
  data: AnalyticsData | null
}

const STATUS_COLORS: Record<string, string> = {
  valid: '#16a34a',
  invalid: '#ef4444',
}

const OTHER_COLOR = '#64748b'

export default function Analytics({ data }: Props) {
  if (!data) {
    return (
      <section className="analytics-panel">
        <h2>Data Quality Analytics</h2>
        <p>Analytics data is unavailable.</p>
      </section>
    )
  }

  const hasStatus = data.status_distribution.some(
    (item) => item.value > 0
  )
  const hasIssues = data.issue_distribution.length > 0

  return (
    <section className="analytics-panel">
      <div className="analytics-heading">
        <h2>Data Quality Analytics</h2>
        <p>Automatic quality monitoring and validation insights</p>
      </div>

      <div className="analytics-grid">
        <div className="chart-card">
          <h3>Validation Status</h3>

          {hasStatus ? (
            <ResponsiveContainer width="100%" height={300}>
              <PieChart>
                <Pie
                  data={data.status_distribution}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={65}
                  outerRadius={100}
                >
                  {data.status_distribution.map((item) => (
                    <Cell
                      key={item.name}
                      fill={
                        STATUS_COLORS[item.name.toLowerCase()]
                        ?? OTHER_COLOR
                      }
                    />
                  ))}
                </Pie>

                <Tooltip />
                <Legend />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <p className="chart-empty">No records available.</p>
          )}
        </div>

        <div className="chart-card">
          <h3>Validation Issues by Type</h3>

          {hasIssues ? (
            <ResponsiveContainer width="100%" height={300}>
              <BarChart
                data={data.issue_distribution}
                layout="vertical"
                margin={{ left: 20, right: 20 }}
              >
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis type="number" allowDecimals={false} />
                <YAxis
                  type="category"
                  dataKey="code"
                  width={120}
                  tick={{ fontSize: 11 }}
                />
                <Tooltip />
                <Bar
                  dataKey="count"
                  name="Issues"
                  fill="#2563eb"
                  radius={[0, 5, 5, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <p className="chart-empty">No validation issues.</p>
          )}
        </div>
      </div>
    </section>
  )
}
