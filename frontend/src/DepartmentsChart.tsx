import { PieChart, Pie, Tooltip } from "recharts";
import Decimal from "decimal.js";
import { useWorkspace, type S } from "./api";
import { money } from "./format";
const palette = [
  "#574be4",
  "#14a99a",
  "#f5aa44",
  "#5996ee",
  "#e47699",
  "#a38ae7",
  "#718095",
];
type Group = S["Group"];
export default function Departments({
  rows,
  total,
}: {
  rows: Group[];
  total: S["Total"];
}) {
  const { code } = useWorkspace();
  const data = rows.map((r, i) => ({
    ...r,
    fill: palette[i % palette.length],
    value: Number(r.annualized_cost),
  }));
  return (
    <section className="panel chart">
      <div className="between">
        <h2>Spend by department</h2>
        <small>Monthly · {code}</small>
      </div>
      <div className="donutWrap">
        <div className="donut">
          <PieChart width={184} height={184}>
            <Pie
              data={data}
              dataKey="value"
              innerRadius={66}
              outerRadius={88}
              strokeWidth={2}
              startAngle={90}
              endAngle={-270}
              isAnimationActive={false}
            />
            <Tooltip
              formatter={(_, name, entry) => [
                money(entry.payload.monthly_equivalent, code),
                name,
              ]}
            />
          </PieChart>
          <div>
            <small>Monthly</small>
            <strong>{money(total.monthly_equivalent, code)}</strong>
          </div>
        </div>
        <ul className="legend">
          {data.map((r) => (
            <li key={r.id ?? "none"}>
              <i style={{ background: r.fill }} />
              <span>{r.name}</span>
              <strong>{money(r.monthly_equivalent, code)}</strong>
              <small>
                {Number(total.annualized_cost)
                  ? new Decimal(r.annualized_cost)
                      .times(100)
                      .div(total.annualized_cost)
                      .toFixed(1)
                  : 0}
                %
              </small>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
