import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronDown, Download, Search, Table2 } from "lucide-react";
import { downloadFullCsv } from "../api";
import type { DataFrameResponse } from "../types";

function formatHeader(col: string): string {
  return col.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

const BADGE_VALUES = new Set([
  "volunteer",
  "full_time",
  "completed",
  "ongoing",
  "upcoming",
  "in_progress",
  "dropped",
  "registered",
  "in_person",
  "hybrid",
  "online",
  "Completed",
  "Ongoing",
  "Upcoming",
  "Paid",
  "Pending",
  "Failed",
  "Attended",
  "Confirmed",
  "Registered",
  "Full-Time",
  "Volunteer",
]);

function renderBadge(value: string) {
  const key = value.toLowerCase();
  const styles: Record<string, string> = {
    completed: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    attended: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    paid: "bg-emerald-50 text-emerald-700 ring-emerald-200",
    ongoing: "bg-indigo-50 text-indigo-700 ring-indigo-200",
    confirmed: "bg-indigo-50 text-indigo-700 ring-indigo-200",
    in_progress: "bg-indigo-50 text-indigo-700 ring-indigo-200",
    upcoming: "bg-amber-50 text-amber-700 ring-amber-200",
    pending: "bg-amber-50 text-amber-700 ring-amber-200",
    registered: "bg-sky-50 text-sky-700 ring-sky-200",
    dropped: "bg-rose-50 text-rose-700 ring-rose-200",
    failed: "bg-rose-50 text-rose-700 ring-rose-200",
    "full-time": "bg-violet-50 text-violet-700 ring-violet-200",
    full_time: "bg-violet-50 text-violet-700 ring-violet-200",
    volunteer: "bg-teal-50 text-teal-700 ring-teal-200",
  };
  const cls = styles[key] ?? "bg-slate-100 text-slate-700 ring-slate-200";
  return (
    <span className={`inline-flex rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${cls}`}>
      {value.replace(/_/g, " ")}
    </span>
  );
}

interface DataTableProps {
  data: DataFrameResponse;
  title?: string;
  maxHeightClass?: string;
}

type PivotAgg = "sum" | "count" | "avg" | "min" | "max";

function aggregateValues(values: number[], agg: PivotAgg): number | null {
  if (agg === "count") return values.length;
  if (values.length === 0) return null;
  if (agg === "sum") return values.reduce((a, b) => a + b, 0);
  if (agg === "avg") return values.reduce((a, b) => a + b, 0) / values.length;
  if (agg === "min") return Math.min(...values);
  return Math.max(...values);
}

function formatPivotNumber(val: number | null): string {
  if (val === null || Number.isNaN(val)) return "—";
  return Number.isInteger(val) ? val.toLocaleString() : val.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

export function DataTable({ data, title = "Dataframe Result", maxHeightClass = "max-h-[460px]" }: DataTableProps) {
  const [filterText, setFilterText] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [downloading, setDownloading] = useState(false);

  const numericCols = useMemo(
    () => data.columns.filter((c) => data.column_types[c] === "number"),
    [data]
  );
  const categoricalCols = useMemo(
    () => data.columns.filter((c) => data.column_types[c] !== "number"),
    [data]
  );

  const [pivotEnabled, setPivotEnabled] = useState(false);
  const [pivotRowKey, setPivotRowKey] = useState<string>(categoricalCols[0] ?? data.columns[0] ?? "");
  const [pivotColKeys, setPivotColKeys] = useState<string[]>([]);
  const [pivotColMenuOpen, setPivotColMenuOpen] = useState(false);
  const pivotColMenuRef = useRef<HTMLDivElement | null>(null);
  const [pivotValKeys, setPivotValKeys] = useState<string[]>(
    numericCols.length > 0 ? [numericCols[0]] : ["__count__"]
  );
  const [pivotValMenuOpen, setPivotValMenuOpen] = useState(false);
  const pivotValMenuRef = useRef<HTMLDivElement | null>(null);
  const [pivotAgg, setPivotAgg] = useState<PivotAgg>(numericCols.length > 0 ? "sum" : "count");

  useEffect(() => {
    if (!data.columns.includes(pivotRowKey)) {
      setPivotRowKey(categoricalCols[0] ?? data.columns[0] ?? "");
    }
    setPivotColKeys((prev) => prev.filter((c) => data.columns.includes(c) && c !== pivotRowKey));
    setPivotValKeys((prev) => {
      const valid = prev.filter((v) => v === "__count__" || numericCols.includes(v));
      if (valid.length > 0) return valid;
      return numericCols.length > 0 ? [numericCols[0]] : ["__count__"];
    });
  }, [data.columns, categoricalCols, numericCols, pivotRowKey]);

  useEffect(() => {
    if (!pivotColMenuOpen && !pivotValMenuOpen) return;
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as Node;
      if (pivotColMenuOpen && pivotColMenuRef.current && !pivotColMenuRef.current.contains(target)) {
        setPivotColMenuOpen(false);
      }
      if (pivotValMenuOpen && pivotValMenuRef.current && !pivotValMenuRef.current.contains(target)) {
        setPivotValMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", onDocClick);
    return () => document.removeEventListener("mousedown", onDocClick);
  }, [pivotColMenuOpen, pivotValMenuOpen]);

  const filteredAndSorted = useMemo(() => {
    const q = filterText.trim().toLowerCase();
    let rows = data.rows;
    if (q) {
      rows = rows.filter((row) =>
        data.columns.some((col) => String(row[col] ?? "").toLowerCase().includes(q))
      );
    }
    if (!sortCol) return rows;
    return [...rows].sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      if (av === bv) return 0;
      if (av === null || av === undefined) return 1;
      if (bv === null || bv === undefined) return -1;
      if (typeof av === "number" && typeof bv === "number") {
        return sortDir === "asc" ? av - bv : bv - av;
      }
      const cmp = String(av).localeCompare(String(bv));
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [data, filterText, sortCol, sortDir]);

  const pivotResult = useMemo(() => {
    if (!pivotEnabled || !pivotRowKey || pivotValKeys.length === 0 || filteredAndSorted.length === 0) {
      return null;
    }

    const valLabel = (vk: string) => (vk === "__count__" ? "Row Count" : formatHeader(vk));
    const aggForVal = (vk: string): PivotAgg => (vk === "__count__" ? "count" : pivotAgg);
    const hasColSplit = pivotColKeys.length > 0;
    const multiVal = pivotValKeys.length > 1;

    const colKeysSet = new Set<string>();
    // cellMap[rLabel][colHeader] -> number[]
    const cellMap = new Map<string, Map<string, number[]>>();
    // rowMetricMap[rLabel][vk] -> number[]
    const rowMetricMap = new Map<string, Map<string, number[]>>();
    // colAllMap[colHeader] -> number[]
    const colAllMap = new Map<string, number[]>();
    // grandMetricMap[vk] -> number[]
    const grandMetricMap = new Map<string, number[]>();

    for (const row of filteredAndSorted) {
      const rLabel =
        row[pivotRowKey] === null || row[pivotRowKey] === undefined || row[pivotRowKey] === ""
          ? "(Empty)"
          : String(row[pivotRowKey]);
      const baseColLabel = hasColSplit
        ? pivotColKeys
            .map((ck) =>
              row[ck] === null || row[ck] === undefined || row[ck] === "" ? "(Empty)" : String(row[ck])
            )
            .join(" · ")
        : "";

      for (const vk of pivotValKeys) {
        let numVal = 1;
        if (vk !== "__count__") {
          const raw = row[vk];
          if (raw === null || raw === undefined || raw === "") continue;
          const parsed = Number(raw);
          if (Number.isNaN(parsed)) continue;
          numVal = parsed;
        }

        const headerKey = hasColSplit
          ? multiVal
            ? `${baseColLabel} · ${valLabel(vk)}`
            : baseColLabel
          : valLabel(vk);

        colKeysSet.add(headerKey);

        if (!cellMap.has(rLabel)) cellMap.set(rLabel, new Map());
        const rCells = cellMap.get(rLabel)!;
        if (!rCells.has(headerKey)) rCells.set(headerKey, []);
        rCells.get(headerKey)!.push(numVal);

        if (!rowMetricMap.has(rLabel)) rowMetricMap.set(rLabel, new Map());
        const rMetrics = rowMetricMap.get(rLabel)!;
        if (!rMetrics.has(vk)) rMetrics.set(vk, []);
        rMetrics.get(vk)!.push(numVal);

        if (!colAllMap.has(headerKey)) colAllMap.set(headerKey, []);
        colAllMap.get(headerKey)!.push(numVal);

        if (!grandMetricMap.has(vk)) grandMetricMap.set(vk, []);
        grandMetricMap.get(vk)!.push(numVal);
      }
    }

    const colHeaders = hasColSplit
      ? Array.from(colKeysSet).sort((a, b) => a.localeCompare(b))
      : pivotValKeys.map(valLabel);

    const headerAgg = new Map<string, PivotAgg>();
    if (hasColSplit) {
      for (const h of colHeaders) {
        if (!multiVal) {
          headerAgg.set(h, aggForVal(pivotValKeys[0]));
        } else {
          const matchedVk = pivotValKeys.find((vk) => h.endsWith(` · ${valLabel(vk)}`)) ?? pivotValKeys[0];
          headerAgg.set(h, aggForVal(matchedVk));
        }
      }
    } else {
      for (const vk of pivotValKeys) {
        headerAgg.set(valLabel(vk), aggForVal(vk));
      }
    }

    const totalHeaders = hasColSplit
      ? pivotValKeys.map((vk) => (multiVal ? `Total · ${valLabel(vk)}` : "Total"))
      : [];

    const firstVk = pivotValKeys[0];
    const rows = Array.from(cellMap.keys())
      .map((rLabel) => {
        const rCells = cellMap.get(rLabel)!;
        const rMetrics = rowMetricMap.get(rLabel)!;
        const values: Record<string, number | null> = {};
        for (const h of colHeaders) {
          values[h] = aggregateValues(rCells.get(h) ?? [], headerAgg.get(h) ?? "sum");
        }
        const rowTotals: Record<string, number | null> = {};
        if (hasColSplit) {
          pivotValKeys.forEach((vk, i) => {
            rowTotals[totalHeaders[i]] = aggregateValues(rMetrics.get(vk) ?? [], aggForVal(vk));
          });
        }
        const sortScore = aggregateValues(rMetrics.get(firstVk) ?? [], aggForVal(firstVk)) ?? -Infinity;
        return { rLabel, values, rowTotals, sortScore };
      })
      .sort((a, b) => b.sortScore - a.sortScore);

    const colTotals: Record<string, number | null> = {};
    for (const h of colHeaders) {
      colTotals[h] = aggregateValues(colAllMap.get(h) ?? [], headerAgg.get(h) ?? "sum");
    }
    const grandTotals: Record<string, number | null> = {};
    if (hasColSplit) {
      pivotValKeys.forEach((vk, i) => {
        grandTotals[totalHeaders[i]] = aggregateValues(grandMetricMap.get(vk) ?? [], aggForVal(vk));
      });
    }

    return { colLabels: colHeaders, totalHeaders, rows, colTotals, grandTotals };
  }, [pivotEnabled, pivotRowKey, pivotColKeys, pivotValKeys, pivotAgg, filteredAndSorted]);

  const handleSort = (col: string) => {
    if (sortCol === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortCol(col);
      setSortDir("desc");
    }
  };

  const handleExportCsv = async () => {
    if (pivotEnabled && pivotResult) {
      const headers = [
        formatHeader(pivotRowKey),
        ...pivotResult.colLabels,
        ...pivotResult.totalHeaders,
      ];
      const csvRows = pivotResult.rows.map((r) => [
        r.rLabel,
        ...pivotResult.colLabels.map((c) => r.values[c] ?? ""),
        ...pivotResult.totalHeaders.map((t) => r.rowTotals[t] ?? ""),
      ]);
      csvRows.push([
        "Total",
        ...pivotResult.colLabels.map((c) => pivotResult.colTotals[c] ?? ""),
        ...pivotResult.totalHeaders.map((t) => pivotResult.grandTotals[t] ?? ""),
      ]);
      const csvText = [headers, ...csvRows]
        .map((line) => line.map((cell) => `"${String(cell).replace(/"/g, '""')}"`).join(","))
        .join("\n");
      const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "pivot-export.csv";
      a.click();
      URL.revokeObjectURL(url);
      return;
    }
    if (data.sql_query) {
      setDownloading(true);
      try {
        await downloadFullCsv(data.sql_query, data.sql_params);
        return;
      } finally {
        setDownloading(false);
      }
    }
    const header = data.columns.join(",");
    const body = filteredAndSorted
      .map((row) =>
        data.columns
          .map((col) => {
            const val = row[col] ?? "";
            const str = String(val).replace(/"/g, '""');
            return `"${str}"`;
          })
          .join(",")
      )
      .join("\n");
    const blob = new Blob([`${header}\n${body}`], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "dataframe-export.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  const totalCount = data.total_row_count ?? data.row_count;

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600 tabular-nums">
            {data.truncated
              ? `Showing ${filteredAndSorted.length} of ${totalCount.toLocaleString()} rows`
              : `${filteredAndSorted.length} rows`}
          </span>
          {pivotEnabled && data.truncated && (
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-700 ring-1 ring-amber-200">
              Pivoting {filteredAndSorted.length.toLocaleString()} preview rows
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={filterText}
              onChange={(e) => setFilterText(e.target.value)}
              placeholder="Quick filter rows..."
              className="w-44 rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-800 placeholder:text-slate-400 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>
          <button
            type="button"
            onClick={() => setPivotEnabled((v) => !v)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
              pivotEnabled
                ? "border-indigo-300 bg-indigo-50 text-indigo-700"
                : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
            }`}
          >
            <Table2 className="h-3.5 w-3.5" />
            Pivot
          </button>
          <button
            type="button"
            disabled={downloading}
            onClick={() => void handleExportCsv()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            {downloading
              ? "Exporting..."
              : pivotEnabled
                ? "Pivot CSV"
                : data.truncated
                  ? `CSV (all ${totalCount.toLocaleString()})`
                  : "CSV"}
          </button>
        </div>
      </div>

      {pivotEnabled && (
        <div className="grid grid-cols-2 gap-3 border-b border-slate-100 bg-slate-50 px-4 py-3 sm:grid-cols-4">
          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Rows
            </label>
            <select
              value={pivotRowKey}
              onChange={(e) => setPivotRowKey(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              {data.columns.map((col) => (
                <option key={col} value={col}>
                  {formatHeader(col)}
                </option>
              ))}
            </select>
          </div>
          <div ref={pivotColMenuRef} className="relative">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Columns
            </label>
            <button
              type="button"
              onClick={() => setPivotColMenuOpen((o) => !o)}
              className="flex w-full items-center justify-between rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-left text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              <span className="truncate">
                {pivotColKeys.length === 0
                  ? "None (Group by Row)"
                  : pivotColKeys.map(formatHeader).join(", ")}
              </span>
              <ChevronDown className="ml-1.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
            </button>
            {pivotColMenuOpen && (
              <div className="absolute left-0 z-30 mt-1 max-h-56 w-56 overflow-auto rounded-lg border border-slate-200 bg-white p-1.5 shadow-lg">
                <div className="mb-1 flex items-center justify-between border-b border-slate-100 px-2 pb-1">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    Select Columns
                  </span>
                  {pivotColKeys.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setPivotColKeys([])}
                      className="text-[11px] font-medium text-indigo-600 hover:text-indigo-800"
                    >
                      Clear
                    </button>
                  )}
                </div>
                {data.columns
                  .filter((col) => col !== pivotRowKey)
                  .map((col) => {
                    const checked = pivotColKeys.includes(col);
                    return (
                      <label
                        key={col}
                        className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-xs text-slate-700 hover:bg-slate-50"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() =>
                            setPivotColKeys((prev) =>
                              checked ? prev.filter((c) => c !== col) : [...prev, col]
                            )
                          }
                          className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                        />
                        <span className="truncate">{formatHeader(col)}</span>
                      </label>
                    );
                  })}
              </div>
            )}
          </div>
          <div ref={pivotValMenuRef} className="relative">
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Values
            </label>
            <button
              type="button"
              onClick={() => setPivotValMenuOpen((o) => !o)}
              className="flex w-full items-center justify-between rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-left text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
            >
              <span className="truncate">
                {pivotValKeys
                  .map((v) => (v === "__count__" ? "Row Count" : formatHeader(v)))
                  .join(", ")}
              </span>
              <ChevronDown className="ml-1.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
            </button>
            {pivotValMenuOpen && (
              <div className="absolute left-0 z-30 mt-1 max-h-56 w-56 overflow-auto rounded-lg border border-slate-200 bg-white p-1.5 shadow-lg">
                <div className="mb-1 border-b border-slate-100 px-2 pb-1">
                  <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                    Select Values
                  </span>
                </div>
                {["__count__", ...numericCols].map((col) => {
                  const checked = pivotValKeys.includes(col);
                  const label = col === "__count__" ? "Row Count" : formatHeader(col);
                  return (
                    <label
                      key={col}
                      className="flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-xs text-slate-700 hover:bg-slate-50"
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setPivotValKeys((prev) => {
                            if (checked) {
                              return prev.length > 1 ? prev.filter((v) => v !== col) : prev;
                            }
                            return [...prev, col];
                          })
                        }
                        className="h-3.5 w-3.5 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
                      />
                      <span className="truncate">{label}</span>
                    </label>
                  );
                })}
              </div>
            )}
          </div>
          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Aggregation
            </label>
            <select
              value={pivotValKeys.every((v) => v === "__count__") ? "count" : pivotAgg}
              disabled={pivotValKeys.every((v) => v === "__count__")}
              onChange={(e) => setPivotAgg(e.target.value as PivotAgg)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none disabled:opacity-60"
            >
              <option value="sum">Sum</option>
              <option value="count">Count</option>
              <option value="avg">Average</option>
              <option value="min">Min</option>
              <option value="max">Max</option>
            </select>
          </div>
        </div>
      )}

      <div className={`overflow-auto ${maxHeightClass}`}>
        {pivotEnabled && pivotResult ? (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 z-10 bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500 shadow-[inset_0_-1px_0_#e2e8f0]">
              <tr>
                <th className="whitespace-nowrap px-3.5 py-2.5">{formatHeader(pivotRowKey)}</th>
                {pivotResult.colLabels.map((cLabel) => (
                  <th key={cLabel} className="whitespace-nowrap px-3.5 py-2.5 text-right">
                    {cLabel}
                  </th>
                ))}
                {pivotResult.totalHeaders.map((tHeader) => (
                  <th key={tHeader} className="whitespace-nowrap bg-slate-100/80 px-3.5 py-2.5 text-right text-slate-700">
                    {tHeader}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {pivotResult.rows.map((r) => (
                <tr key={r.rLabel} className="transition hover:bg-indigo-50/40">
                  <td className="whitespace-nowrap px-3.5 py-2.5 font-medium text-slate-800">{r.rLabel}</td>
                  {pivotResult.colLabels.map((cLabel) => (
                    <td key={cLabel} className="whitespace-nowrap px-3.5 py-2.5 text-right font-medium text-slate-700 tabular-nums">
                      {formatPivotNumber(r.values[cLabel])}
                    </td>
                  ))}
                  {pivotResult.totalHeaders.map((tHeader) => (
                    <td key={tHeader} className="whitespace-nowrap bg-slate-50/80 px-3.5 py-2.5 text-right font-semibold text-slate-900 tabular-nums">
                      {formatPivotNumber(r.rowTotals[tHeader])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
            <tfoot className="sticky bottom-0 bg-slate-100 text-xs font-semibold text-slate-900 shadow-[inset_0_1px_0_#e2e8f0]">
              <tr>
                <td className="whitespace-nowrap px-3.5 py-2.5">Total</td>
                {pivotResult.colLabels.map((cLabel) => (
                  <td key={cLabel} className="whitespace-nowrap px-3.5 py-2.5 text-right tabular-nums">
                    {formatPivotNumber(pivotResult.colTotals[cLabel])}
                  </td>
                ))}
                {pivotResult.totalHeaders.map((tHeader) => (
                  <td key={tHeader} className="whitespace-nowrap px-3.5 py-2.5 text-right tabular-nums">
                    {formatPivotNumber(pivotResult.grandTotals[tHeader])}
                  </td>
                ))}
              </tr>
            </tfoot>
          </table>
        ) : (
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 z-10 bg-slate-50 text-[11px] font-semibold uppercase tracking-wider text-slate-500 shadow-[inset_0_-1px_0_#e2e8f0]">
            <tr>
              {data.columns.map((col) => (
                <th
                  key={col}
                  onClick={() => handleSort(col)}
                  className="cursor-pointer whitespace-nowrap px-3.5 py-2.5 transition hover:bg-slate-100"
                >
                  <div className="inline-flex items-center gap-1">
                    <span>{formatHeader(col)}</span>
                    {sortCol === col ? (
                      sortDir === "asc" ? (
                        <ArrowUp className="h-3 w-3 text-indigo-600" />
                      ) : (
                        <ArrowDown className="h-3 w-3 text-indigo-600" />
                      )
                    ) : (
                      <ArrowUpDown className="h-3 w-3 text-slate-300" />
                    )}
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {filteredAndSorted.length === 0 ? (
              <tr>
                <td colSpan={Math.max(data.columns.length, 1)} className="px-4 py-8 text-center text-slate-400">
                  No matching rows.
                </td>
              </tr>
            ) : (
              filteredAndSorted.map((row, idx) => (
                <tr key={idx} className="transition hover:bg-indigo-50/40">
                  {data.columns.map((col) => {
                    const val = row[col];
                    const isNum = data.column_types[col] === "number";
                    const strVal = val === null || val === undefined ? "—" : String(val);
                    return (
                      <td
                        key={col}
                        className={`whitespace-nowrap px-3.5 py-2.5 text-slate-700 ${
                          isNum ? "font-medium tabular-nums" : ""
                        }`}
                      >
                        {typeof val === "string" && BADGE_VALUES.has(val) ? renderBadge(val) : strVal}
                      </td>
                    );
                  })}
                </tr>
              ))
            )}
          </tbody>
        </table>
        )}
      </div>
    </div>
  );
}
