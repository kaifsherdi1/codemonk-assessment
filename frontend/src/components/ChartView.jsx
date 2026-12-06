import {
  Bar, BarChart, CartesianGrid, Cell, Label, Legend, Line, LineChart, Pie, PieChart,
  ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts'
import { compactNumber, formatNumber } from '../utils'

const COLORS = ['#111111', '#c5ec2c', '#6b6b66', '#9cbf1f', '#b8b8b2', '#3a3a38', '#e4f99c', '#85857f', '#d8f86a']

export default function ChartView({ chart }) {
  if (!chart?.data?.length) return null
  const data = chart.data
  const tooltip = <Tooltip formatter={(v) => formatNumber(v)} contentStyle={{ borderRadius: 8, fontSize: 12 }} />

  return (
    <div className="my-3 rounded-xl bg-white p-4 shadow-[0_1px_4px_rgb(80_40_80/0.1)]">
      <div className="mb-2 text-center text-sm font-extrabold text-ink">{chart.title}</div>
      <div className="h-80 w-full">
        <ResponsiveContainer>
          {chart.type === 'pie' ? (
            <PieChart>
              <Pie data={data} dataKey="value" nameKey="label" outerRadius="75%"
                label={({ percent }) => `${(percent * 100).toFixed(1)}%`}>
                {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
              </Pie>
              {tooltip}
              <Legend wrapperStyle={{ fontSize: 12 }} />
            </PieChart>
          ) : chart.type === 'line' ? (
            <LineChart data={data} margin={{ top: 10, right: 20, left: 20, bottom: 30 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#ecece7" />
              <XAxis dataKey="label" tick={{ fontSize: 11 }}>
                <Label value={chart.x_label} position="bottom" offset={10} style={{ fontSize: 12, fill: '#475569' }} />
              </XAxis>
              <YAxis tickFormatter={compactNumber} tick={{ fontSize: 11 }}>
                <Label value={chart.y_label} angle={-90} position="insideLeft" offset={-10} style={{ fontSize: 12, fill: '#475569', textAnchor: 'middle' }} />
              </YAxis>
              {tooltip}
              <Line type="monotone" dataKey="value" name={chart.y_label} stroke="#111111" strokeWidth={2.5} dot={{ r: 3.5 }} />
            </LineChart>
          ) : (
            <BarChart data={data} margin={{ top: 10, right: 20, left: 20, bottom: 30 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#ecece7" vertical={false} />
              <XAxis dataKey="label" tick={{ fontSize: 11 }} interval={0}>
                <Label value={chart.x_label} position="bottom" offset={10} style={{ fontSize: 12, fill: '#475569' }} />
              </XAxis>
              <YAxis tickFormatter={compactNumber} tick={{ fontSize: 11 }}>
                <Label value={chart.y_label} angle={-90} position="insideLeft" offset={-10} style={{ fontSize: 12, fill: '#475569', textAnchor: 'middle' }} />
              </YAxis>
              {tooltip}
              <Bar dataKey="value" name={chart.y_label} radius={[5, 5, 0, 0]}>
                {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
              </Bar>
            </BarChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  )
}
