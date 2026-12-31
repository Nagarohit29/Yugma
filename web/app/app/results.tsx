import { useState } from "react";
import { ChartColumn, Table2, TriangleAlert } from "lucide-react";
import type { Part, Row } from "../client";

const labels: Record<string, string> = {
  price: "Average item price",
  selling_price: "Average selling price",
  revenue: "Revenue",
  item_value: "Recorded item value",
  delivered_freight: "Shipping fees",
  freight: "Shipping fees",
  units: "Units sold",
  units_ordered: "Units ordered",
  orders: "Orders",
  payments: "Payments",
  bestsellers: "Units sold",
  rating: "Average rating",
  reviews: "Reviews",
  late: "Late deliveries",
  one_star: "Orders with a one-star review",
  customers: "Unique customers",
};

export function value(v: number | null, measure: string) {
  if (v === null) return "No data";
  const money = [
    "price",
    "selling_price",
    "revenue",
    "item_value",
    "delivered_freight",
    "freight",
    "payments",
  ].includes(measure);
  return (
    (money ? "R$ " : "") +
    v.toLocaleString("en-US", {
      minimumFractionDigits: money ? 2 : 0,
      maximumFractionDigits: 2,
    }) +
    (measure === "late" ? "%" : "")
  );
}

function periodText(period?: string) {
  if (!period) return "";
  if (period.includes("-Q"))
    return " in " + period.split("-").reverse().join(" ");
  if (period.length === 4) return " in " + period;
  const day = period.length === 10;
  const date = new Date(period + (day ? "" : "-01") + "T00:00:00Z");
  return (
    (day ? " on " : " in ") +
    date.toLocaleDateString("en-US", {
      year: "numeric",
      month: "long",
      day: day ? "numeric" : undefined,
      timeZone: "UTC",
    })
  );
}

function heading(part: Part) {
  return (
    (labels[part.measure] || part.measure) +
    (part.group ? " by " + part.group : "") +
    periodText(part.period) +
    (part.order_status ? " for " + part.order_status + " orders" : "")
  );
}

function short(label = "") {
  return /^[\da-f]{32}$/i.test(label)
    ? label.slice(0, 8) + "…"
    : label.replaceAll("_", " ");
}

const sampleWarningThreshold = 10;

function sampleUnit(measure: string) {
  if (measure === "late") return "eligible order";
  if (measure === "rating") return "review";
  return "priced item";
}

function sampleCount(n: number, measure: string) {
  const unit = sampleUnit(measure);
  return n.toLocaleString("en-US") + " " + unit + (n === 1 ? "" : "s");
}

function sampleText(row: Row, measure: string) {
  const n = row.sample_size;
  if (n === undefined) return "";
  const count = sampleCount(n, measure);
  return n < sampleWarningThreshold ? count + " · Small sample" : count;
}

function Sample({ row, measure }: Readonly<{ row: Row; measure: string }>) {
  if (row.sample_size === undefined) return null;
  const small = row.sample_size < sampleWarningThreshold;
  return (
    <small className={small ? "sample small-sample" : "sample"}>
      {small && <TriangleAlert size={13} aria-hidden="true" />}
      {sampleText(row, measure)}
    </small>
  );
}

function sharedFirst(rows: Row[]) {
  if (!rows.length || rows[0].value == null) return false;
  return rows.length === 1
    ? Boolean(rows[0].ties_omitted)
    : rows[0].value === rows[1].value;
}

function groupUnit(group: Part["group"]) {
  if (group === "city and state") return "location";
  if (group === "state") return "state";
  return "group";
}

function tieNotice(rows: Row[], part: Part) {
  const last = rows.at(-1);
  const n = last?.ties_omitted;
  if (!last || !n) return "";
  const unit = groupUnit(part.group);
  const count =
    n.toLocaleString("en-US") + " more " + unit + (n === 1 ? "" : "s");
  const cutoff = value(last.value, part.measure);
  const where =
    last.value === rows[0].value
      ? " tied for first at "
      : " tied at the cutoff of ";
  return count + where + cutoff + ". Tied results are ordered alphabetically.";
}

export function summary(part: Part) {
  const row = part.sql[0];
  if (!row?.label) return heading(part);
  if (part.measure === "reviews") {
    const total = part.sql.reduce((sum, item) => sum + (item.value ?? 0), 0);
    return (
      <>
        {heading(part)} · <strong>{value(total, part.measure)}</strong> scored
        reviews
      </>
    );
  }
  const amount = value(row.value, part.measure);
  const name = short(row.label);
  const period = periodText(part.period);
  if (part.measure === "bestsellers") {
    const revenue =
      row.revenue == null
        ? ""
        : " for " + value(row.revenue, "revenue") + " in item revenue";
    const unit = row.value === 1 ? "unit" : "units";
    return (
      <>
        Product <strong title={row.label}>{name}</strong> sold{" "}
        <strong>
          {amount} {unit}
        </strong>
        {period}
        {revenue}.{" "}
        {sharedFirst(part.sql) ? "Multiple products tied for first." : ""}
      </>
    );
  }
  if (part.measure === "one_star") {
    return (
      <>
        <strong>{name}</strong> had <strong>{amount}</strong> distinct orders
        with a one-star review{period}. An order can include more than one
        category.
      </>
    );
  }
  return (
    <>
      {heading(part)} · <strong title={row.label}>{name}</strong>{" "}
      {sharedFirst(part.sql) ? "shares first place" : "ranked first"} with{" "}
      <strong>{amount}</strong>
      {row.sample_size !== undefined &&
        " based on " + sampleCount(row.sample_size, part.measure)}
      .
    </>
  );
}

export function resultText(part: Part) {
  function lines(rows: Row[]) {
    const text = rows
      .map((r) =>
        [
          r.label,
          value(r.value, part.measure),
          sampleText(r, part.measure),
          r.revenue === undefined
            ? ""
            : value(r.revenue, "revenue") + " revenue",
        ]
          .filter(Boolean)
          .join(" · "),
      )
      .join("\n");
    return [text, tieNotice(rows, part)].filter(Boolean).join("\n");
  }
  const table = part.matched
    ? lines(part.sql)
    : "SQL\n" + lines(part.sql) + "\nPandas\n" + lines(part.python);
  return heading(part) + "\n" + table;
}

type ResultsProps = Readonly<{ rows: Row[]; part: Part }>;

function DataTable({ rows, part }: ResultsProps) {
  const sales = part.measure === "bestsellers";
  const samples = rows.some((r) => r.sample_size !== undefined);
  return (
    <table>
      <thead>
        <tr>
          <th>{part.group}</th>
          <th>{labels[part.measure]}</th>
          {samples && <th>Sample size</th>}
          {sales && <th>Revenue</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.label}>
            <td>{r.label}</td>
            <td>{value(r.value, part.measure)}</td>
            {samples && (
              <td>
                <Sample row={r} measure={part.measure} />
              </td>
            )}
            {sales && <td>{value(r.revenue ?? null, "revenue")}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Columns({ rows, part }: ResultsProps) {
  const max = Math.max(...rows.map((r) => r.value ?? 0));
  return (
    <div className="columns">
      {rows.map((r) => (
        <div key={r.label} title={r.label}>
          <b>{value(r.value, part.measure)}</b>
          <i
            style={{ height: (max ? (72 * (r.value ?? 0)) / max : 0) + "px" }}
            className={max === r.value ? "peak" : ""}
          />
          <span>{short(r.label)}</span>
        </div>
      ))}
    </div>
  );
}

function Bars({ rows, part }: ResultsProps) {
  const max = Math.max(...rows.map((r) => r.value || 0));
  return rows.map((r) => (
    <div key={r.label} className="bar">
      <span title={r.label}>{short(r.label)}</span>
      <div>
        <i
          style={{ width: (max ? (100 * (r.value || 0)) / max : 0) + "%" }}
          className={max === r.value ? "peak" : ""}
        />
      </div>
      <b>{value(r.value, part.measure)}</b>
      <Sample row={r} measure={part.measure} />
    </div>
  ));
}

export default function Results({ rows, part }: ResultsProps) {
  const [table, setTable] = useState(false);
  const ties = tieNotice(rows, part);
  if (!rows.length) return <span>No rows</span>;
  if (rows[0].label === undefined)
    return (
      <strong className="number">{value(rows[0].value, part.measure)}</strong>
    );
  const Chart =
    rows.length <= 5 &&
    ["one_star", "units", "units_ordered", "bestsellers", "reviews"].includes(
      part.measure,
    )
      ? Columns
      : Bars;
  return (
    <figure>
      <figcaption className="spread">
        {heading(part)}
        <button type="button" onClick={() => setTable(!table)}>
          {table ? (
            <>
              <ChartColumn size={14} /> Chart
            </>
          ) : (
            <>
              <Table2 size={14} /> Data
            </>
          )}
        </button>
      </figcaption>
      {table ? (
        <DataTable part={part} rows={rows} />
      ) : (
        <Chart rows={rows} part={part} />
      )}
      {ties && <div className="sample-note tie-note">{ties}</div>}
      {rows.some(
        (r) =>
          r.sample_size !== undefined && r.sample_size < sampleWarningThreshold,
      ) && (
        <div className="sample-note">
          Small samples have fewer than {sampleWarningThreshold} observations.
          Interpret these rankings with caution.
        </div>
      )}
    </figure>
  );
}
