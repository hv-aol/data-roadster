import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Download, Search } from "lucide-react";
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

export function DataTable({ data, title = "Dataframe Result", maxHeightClass = "max-h-[460px]" }: DataTableProps) {
  const [filterText, setFilterText] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("desc");
  const [downloading, setDownloading] = useState(false);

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

  const handleSort = (col: string) => {
    if (sortCol === col) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortCol(col);
      setSortDir("desc");
    }
  };

  const handleExportCsv = async () => {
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
            disabled={downloading}
            onClick={() => void handleExportCsv()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            <Download className="h-3.5 w-3.5" />
            {downloading ? "Exporting..." : data.truncated ? `CSV (all ${totalCount.toLocaleString()})` : "CSV"}
          </button>
        </div>
      </div>

      <div className={`overflow-auto ${maxHeightClass}`}>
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
      </div>
    </div>
  );
}
