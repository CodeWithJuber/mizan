/**
 * Each model's score (log strength) as a dot on its 95 % bootstrap interval, best at the
 * top. Loaded on demand with recharts, only when a leaderboard has models.
 */

import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type BarShapeProps,
} from "recharts";
import { chartDomain, intervalText, scoreAt, signed, type ChartRow } from "./logic";

/** A thin whisker from low to high with the fitted score as a dot. */
function Whisker(props: BarShapeProps) {
  const row = props.payload as ChartRow | undefined;
  if (!row) return null;
  const left = Math.min(props.x, props.x + props.width);
  const span = Math.abs(props.width);
  const middle = props.y + props.height / 2;
  const dot = left + scoreAt(row.score, row.range) * span;
  return (
    <g>
      <line x1={left} x2={left + span} y1={middle} y2={middle} stroke="var(--muted-foreground)" strokeWidth={2} />
      <line x1={left} x2={left} y1={middle - 5} y2={middle + 5} stroke="var(--muted-foreground)" strokeWidth={2} />
      <line x1={left + span} x2={left + span} y1={middle - 5} y2={middle + 5} stroke="var(--muted-foreground)" strokeWidth={2} />
      <circle cx={dot} cy={middle} r={5} fill="var(--brand)" />
    </g>
  );
}

export default function IntervalChart({ rows }: { rows: ChartRow[] }) {
  const height = Math.max(120, rows.length * 36 + 48);
  return (
    <figure className="space-y-1">
      <div style={{ height }} className="text-muted-foreground">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} layout="vertical" margin={{ top: 4, right: 12, bottom: 4, left: 4 }}>
            <CartesianGrid stroke="var(--border)" horizontal={false} />
            <XAxis
              type="number"
              domain={chartDomain(rows)}
              tickFormatter={(value: number) => signed(value)}
              tick={{ fontSize: 11, fill: "currentColor" }}
              stroke="var(--border)"
            />
            <YAxis
              type="category"
              dataKey="model"
              width={120}
              tick={{ fontSize: 11, fill: "currentColor" }}
              stroke="var(--border)"
            />
            <ReferenceLine x={0} stroke="var(--border)" strokeDasharray="3 3" />
            <Tooltip
              cursor={{ fill: "var(--muted)", fillOpacity: 0.5 }}
              contentStyle={{
                background: "var(--popover)",
                border: "1px solid var(--border)",
                borderRadius: 8,
                color: "var(--popover-foreground)",
                fontSize: 12,
              }}
              formatter={(_value, _name, item) => {
                const row = item.payload as ChartRow;
                return [
                  `${signed(row.score)} (95 % interval ${intervalText({ low: row.range[0], high: row.range[1] })})`,
                  "Score",
                ];
              }}
            />
            <Bar dataKey="range" shape={Whisker} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <figcaption className="text-xs text-muted-foreground">
        Dot: the score from all the votes shown. Line: where 95 % of 200 resamples of those votes
        put it.
      </figcaption>
    </figure>
  );
}
