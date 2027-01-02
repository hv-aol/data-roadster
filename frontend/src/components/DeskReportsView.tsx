import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { Download, Loader2, Play, Table2 } from "lucide-react";
import { fetchIpMonthlyMatrix } from "../api";
import type { IpMonthlyMatrixResponse, IpMonthlyMatrixRow, UserSession } from "../types";

interface Props {
  user: UserSession;
  isActive?: boolean;
}

type DeskReportId = "ip_monthly_matrix";

function defaultDateRange(): { from: string; to: string } {
  const now = new Date();
  const prevFirst = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const currLast = new Date(now.getFullYear(), now.getMonth() + 1, 0);
  const fmt = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  return { from: fmt(prevFirst), to: fmt(currLast) };
}

const ZONE_ROW_BG: Record<string, string> = {
  north: "bg-amber-50/70 hover:bg-amber-100/60",
  east: "bg-emerald-50/60 hover:bg-emerald-100/50",
  west: "bg-sky-50/70 hover:bg-sky-100/60",
  south: "bg-orange-50/70 hover:bg-orange-100/60",
  other: "bg-white hover:bg-slate-50",
};

function csvEscape(v: string | number): string {
  const s = String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function DeskReportsView({ user, isActive = true }: Props) {
  const defaults = useMemo(() => defaultDateRange(), []);
  const [selectedReport, setSelectedReport] = useState<DeskReportId>("ip_monthly_matrix");
  const [dateFrom, setDateFrom] = useState(defaults.from);
  const [dateTo, setDateTo] = useState(defaults.to);
  const [data, setData] = useState<IpMonthlyMatrixResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showSql, setShowSql] = useState(false);

  const canSeeChildTeen = user.role === "admin" || user.desk_ids.includes(1);

  const runReport = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchIpMonthlyMatrix({ date_from: dateFrom, date_to: dateTo });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load desk report.");
    } finally {
      setLoading(false);
    }
  }, [dateFrom, dateTo]);

  useEffect(() => {
    if (!isActive || !canSeeChildTeen || data) return;
    void runReport();
  }, [isActive, canSeeChildTeen, data, runReport]);

  const handleExportCsv = () => {
    if (!data) return;
    const headers: string[] = ["Apex / State"];
    for (const m of data.months) {
      headers.push(
        `${m.label} General IP # Courses`,
        `${m.label} General IP # Pax`,
        `${m.label} Vacation # Courses`,
        `${m.label} Vacation # Pax`,
        `${m.label} Combined # Courses`,
        `${m.label} Combined # Pax`,
        `${m.label} IP2 # Courses`,
        `${m.label} IP2 # Pax`
      );
    }
    headers.push("Total Courses (Gen+Vac)", "Total Pax (Gen+Vac)", "Total IP2 Courses", "Total IP2 Pax");

    const formatRow = (r: IpMonthlyMatrixRow) => {
      const cols: (string | number)[] = [r.apex_name];
      for (const m of data.months) {
        const c = r.by_month[m.key];
        cols.push(
          c?.general_courses ?? 0,
          c?.general_pax ?? 0,
          c?.vacation_courses ?? 0,
          c?.vacation_pax ?? 0,
          c?.combined_courses ?? 0,
          c?.combined_pax ?? 0,
          c?.ip2_courses ?? 0,
          c?.ip2_pax ?? 0
        );
      }
      cols.push(r.total_courses, r.total_pax, r.total_ip2_courses, r.total_ip2_pax);
      return cols.map(csvEscape).join(",");
    };

    const lines = [headers.map(csvEscape).join(","), ...data.rows.map(formatRow), formatRow(data.grand_total)];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `ip_monthly_apex_matrix_${dateFrom}_to_${dateTo}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (!canSeeChildTeen) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-6 text-xs text-slate-600">
        No custom desk reports are configured for your active desk(s).
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-700">
              <Table2 className="h-4 w-4 text-indigo-600" />
              Desk Reports:
            </span>
            <button
              type="button"
              onClick={() => setSelectedReport("ip_monthly_matrix")}
              className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                selectedReport === "ip_monthly_matrix"
                  ? "bg-indigo-600 text-white shadow-sm"
                  : "bg-slate-100 text-slate-600 hover:bg-slate-200"
              }`}
            >
              Child &amp; Teen · IP Monthly Apex Matrix
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <label className="flex items-center gap-1.5 text-xs text-slate-600">
              <span>From</span>
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
              />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-slate-600">
              <span>To</span>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
              />
            </label>
            <button
              type="button"
              disabled={loading}
              onClick={() => void runReport()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm transition hover:bg-indigo-700 disabled:opacity-50"
            >
              {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5" />}
              Run Report
            </button>
            {data && (
              <button
                type="button"
                onClick={handleExportCsv}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                <Download className="h-3.5 w-3.5" />
                Export CSV
              </button>
            )}
          </div>
        </div>

        <p className="mt-2.5 text-[11px] text-slate-500">
          General IP (<code>900, 903</code>) vs Vacation (<code>913, 914</code>) — Combined &amp; Totals sum General + Vacation only;{" "}
          IP2 (<code>925</code>) is shown separately — non-cancelled courses &amp; <strong>registered</strong> participants.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">{error}</div>
      )}

      {data && (
        <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="min-w-full border-collapse text-xs">
              <thead>
                <tr className="border-b border-slate-300 text-center font-semibold text-slate-900">
                  <th
                    rowSpan={3}
                    className="sticky left-0 z-10 border-r border-slate-300 bg-slate-200 px-3 py-2 text-left"
                  >
                    States / Apex
                  </th>
                  {data.months.map((m) => (
                    <th key={m.key} colSpan={8} className="border-r border-slate-300 bg-orange-100/80 px-2 py-1.5">
                      {m.label}
                    </th>
                  ))}
                  <th rowSpan={2} className="border-r border-slate-300 bg-emerald-100 px-2 py-1.5">
                    Total Courses
                  </th>
                  <th rowSpan={2} className="border-r border-slate-300 bg-emerald-100 px-2 py-1.5">
                    Total Pax
                  </th>
                  <th rowSpan={2} className="border-r border-slate-300 bg-indigo-100 px-2 py-1.5">
                    Total IP2 Courses
                  </th>
                  <th rowSpan={2} className="bg-indigo-100 px-2 py-1.5">
                    Total IP2 Pax
                  </th>
                </tr>
                <tr className="border-b border-slate-300 text-center font-semibold text-slate-800">
                  {data.months.map((m) => (
                    <Fragment key={m.key}>
                      <th colSpan={2} className="border-r border-slate-300 bg-orange-50 px-2 py-1">
                        General IP
                      </th>
                      <th colSpan={2} className="border-r border-slate-300 bg-orange-50 px-2 py-1">
                        Vacation
                      </th>
                      <th colSpan={2} className="border-r border-slate-300 bg-white px-2 py-1">
                        Combined IP
                      </th>
                      <th colSpan={2} className="border-r border-slate-300 bg-indigo-50 px-2 py-1">
                        IP2 (925)
                      </th>
                    </Fragment>
                  ))}
                </tr>
                <tr className="border-b border-slate-300 text-center text-[11px] font-semibold text-slate-700">
                  {data.months.map((m) => (
                    <Fragment key={m.key}>
                      <th className="border-r border-slate-200 bg-slate-50 px-2 py-1"># Courses</th>
                      <th className="border-r border-slate-300 bg-slate-50 px-2 py-1"># Pax</th>
                      <th className="border-r border-slate-200 bg-slate-50 px-2 py-1"># Courses</th>
                      <th className="border-r border-slate-300 bg-slate-50 px-2 py-1"># Pax</th>
                      <th className="border-r border-slate-200 bg-slate-50 px-2 py-1"># Courses</th>
                      <th className="border-r border-slate-300 bg-slate-50 px-2 py-1"># Pax</th>
                      <th className="border-r border-slate-200 bg-indigo-50/60 px-2 py-1"># Courses</th>
                      <th className="border-r border-slate-300 bg-indigo-50/60 px-2 py-1"># Pax</th>
                    </Fragment>
                  ))}
                  <th className="border-r border-slate-300 bg-emerald-50 px-2 py-1"># Courses</th>
                  <th className="border-r border-slate-300 bg-emerald-50 px-2 py-1"># Pax</th>
                  <th className="border-r border-slate-300 bg-indigo-50 px-2 py-1"># Courses</th>
                  <th className="bg-indigo-50 px-2 py-1"># Pax</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {data.rows.length === 0 ? (
                  <tr>
                    <td colSpan={5 + data.months.length * 8} className="px-4 py-6 text-center text-slate-500">
                      No matching courses found for the selected date range.
                    </td>
                  </tr>
                ) : (
                  data.rows.map((row) => (
                    <tr key={row.apex_name} className={ZONE_ROW_BG[row.zone] ?? ZONE_ROW_BG.other}>
                      <td className="sticky left-0 z-10 border-r border-slate-300 bg-inherit px-3 py-1.5 font-medium text-slate-900 whitespace-nowrap">
                        {row.apex_name}
                      </td>
                      {data.months.map((m) => {
                        const c = row.by_month[m.key];
                        return (
                          <Fragment key={m.key}>
                            <td className="border-r border-slate-200 px-2 py-1.5 text-right tabular-nums">
                              {c?.general_courses ?? 0}
                            </td>
                            <td className="border-r border-slate-300 px-2 py-1.5 text-right tabular-nums">
                              {c?.general_pax ?? 0}
                            </td>
                            <td className="border-r border-slate-200 px-2 py-1.5 text-right tabular-nums">
                              {c?.vacation_courses ?? 0}
                            </td>
                            <td className="border-r border-slate-300 px-2 py-1.5 text-right tabular-nums">
                              {c?.vacation_pax ?? 0}
                            </td>
                            <td className="border-r border-slate-200 px-2 py-1.5 text-right font-medium tabular-nums">
                              {c?.combined_courses ?? 0}
                            </td>
                            <td className="border-r border-slate-300 px-2 py-1.5 text-right font-medium tabular-nums">
                              {c?.combined_pax ?? 0}
                            </td>
                            <td className="border-r border-slate-200 bg-indigo-50/30 px-2 py-1.5 text-right tabular-nums">
                              {c?.ip2_courses ?? 0}
                            </td>
                            <td className="border-r border-slate-300 bg-indigo-50/30 px-2 py-1.5 text-right tabular-nums">
                              {c?.ip2_pax ?? 0}
                            </td>
                          </Fragment>
                        );
                      })}
                      <td className="border-r border-slate-300 px-2 py-1.5 text-right font-semibold tabular-nums">
                        {row.total_courses.toLocaleString()}
                      </td>
                      <td className="border-r border-slate-300 px-2 py-1.5 text-right font-semibold tabular-nums">
                        {row.total_pax.toLocaleString()}
                      </td>
                      <td className="border-r border-slate-300 bg-indigo-50/40 px-2 py-1.5 text-right font-semibold tabular-nums">
                        {row.total_ip2_courses.toLocaleString()}
                      </td>
                      <td className="bg-indigo-50/40 px-2 py-1.5 text-right font-semibold tabular-nums">
                        {row.total_ip2_pax.toLocaleString()}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
              <tfoot>
                <tr className="border-t-2 border-slate-400 bg-slate-100 font-bold text-slate-900">
                  <td className="sticky left-0 z-10 border-r border-slate-300 bg-slate-100 px-3 py-2">
                    Grand Total
                  </td>
                  {data.months.map((m) => {
                    const c = data.grand_total.by_month[m.key];
                    return (
                      <Fragment key={m.key}>
                        <td className="border-r border-slate-200 px-2 py-2 text-right tabular-nums">
                          {(c?.general_courses ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-300 px-2 py-2 text-right tabular-nums">
                          {(c?.general_pax ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-200 px-2 py-2 text-right tabular-nums">
                          {(c?.vacation_courses ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-300 px-2 py-2 text-right tabular-nums">
                          {(c?.vacation_pax ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-200 px-2 py-2 text-right tabular-nums">
                          {(c?.combined_courses ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-300 px-2 py-2 text-right tabular-nums">
                          {(c?.combined_pax ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-200 bg-indigo-50/50 px-2 py-2 text-right tabular-nums">
                          {(c?.ip2_courses ?? 0).toLocaleString()}
                        </td>
                        <td className="border-r border-slate-300 bg-indigo-50/50 px-2 py-2 text-right tabular-nums">
                          {(c?.ip2_pax ?? 0).toLocaleString()}
                        </td>
                      </Fragment>
                    );
                  })}
                  <td className="border-r border-slate-300 bg-emerald-100/70 px-2 py-2 text-right tabular-nums">
                    {data.grand_total.total_courses.toLocaleString()}
                  </td>
                  <td className="border-r border-slate-300 bg-emerald-100/70 px-2 py-2 text-right tabular-nums">
                    {data.grand_total.total_pax.toLocaleString()}
                  </td>
                  <td className="border-r border-slate-300 bg-indigo-100/70 px-2 py-2 text-right tabular-nums">
                    {data.grand_total.total_ip2_courses.toLocaleString()}
                  </td>
                  <td className="bg-indigo-100/70 px-2 py-2 text-right tabular-nums">
                    {data.grand_total.total_ip2_pax.toLocaleString()}
                  </td>
                </tr>
              </tfoot>
            </table>
          </div>

          <div className="border-t border-slate-100 px-4 py-2">
            <button
              type="button"
              onClick={() => setShowSql((s) => !s)}
              className="text-[11px] font-medium text-indigo-700 hover:underline"
            >
              {showSql ? "Hide SQL query" : "Inspect SQL query"}
            </button>
            {showSql && (
              <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">
                {data.sql_query}
              </pre>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
