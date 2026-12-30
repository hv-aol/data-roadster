import { useState } from "react";
import { MapPin, Play, RotateCcw } from "lucide-react";
import { fetchApexPerformance } from "../api";
import type { ApexPerformanceResponse, MetaResponse } from "../types";
import { CourseMultiSelect } from "./CourseMultiSelect";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

interface ApexPerformanceViewProps {
  meta: MetaResponse | null;
  isActive?: boolean;
}

function getDefaultDates() {
  const today = new Date();
  const threeMonthsAgo = new Date(today);
  threeMonthsAgo.setMonth(today.getMonth() - 3);
  const fmt = (d: Date) => d.toISOString().slice(0, 10);
  return { from: fmt(threeMonthsAgo), to: fmt(today) };
}

export function ApexPerformanceView({ meta }: ApexPerformanceViewProps) {
  const defaults = getDefaultDates();
  const [apexName, setApexName] = useState("");
  const [selectedCourseIds, setSelectedCourseIds] = useState<string[]>([]);
  const [dateFrom, setDateFrom] = useState(defaults.from);
  const [dateTo, setDateTo] = useState(defaults.to);
  const [data, setData] = useState<ApexPerformanceResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runReport = async (overrides?: {
    apex?: string;
    courseIds?: string[];
    from?: string;
    to?: string;
  }) => {
    setLoading(true);
    setError(null);
    try {
      const nextApex = (overrides?.apex ?? apexName).trim();
      const res = await fetchApexPerformance({
        apex_name: nextApex || null,
        course_type_ids: overrides?.courseIds ?? selectedCourseIds,
        date_from: (overrides?.from ?? dateFrom) || null,
        date_to: (overrides?.to ?? dateTo) || null,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load apex performance.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <MapPin className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-900">
                Apex Performance (By Teacher Base Apex)
              </h2>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Filters by <span className="font-medium text-slate-700">where the teacher is based</span> (Teacher Base Apex) — includes all eligible teachers for the selected courses (even with 0 courses taught) and counts all courses they taught anywhere in India.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                const d = getDefaultDates();
                setApexName("");
                setSelectedCourseIds([]);
                setDateFrom(d.from);
                setDateTo(d.to);
                void runReport({
                  apex: "",
                  courseIds: [],
                  from: d.from,
                  to: d.to,
                });
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
            <button
              type="button"
              onClick={() => void runReport()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" />
              {loading ? "Running..." : "Run Report"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Base Apex</label>
            <select
              value={apexName}
              onChange={(e) => setApexName(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              <option value="">All Apexes</option>
              {(meta?.apex_names ?? []).map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </div>

          <div>
            <CourseMultiSelect
              courses={meta?.courses ?? []}
              selectedIds={selectedCourseIds}
              onChange={setSelectedCourseIds}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Start Date From</label>
            <input
              type="date"
              value={dateFrom}
              onChange={(e) => setDateFrom(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Start Date To</label>
            <input
              type="date"
              value={dateTo}
              onChange={(e) => setDateTo(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Zero-Course Teachers</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {Number(data.summary.zero_course_teachers ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Non-Zero Course Teachers</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {Number(data.summary.non_zero_course_teachers ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Courses Taught</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {Number(data.summary.total_courses_taught ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Participants Attended</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {Number(data.summary.total_participants_attended ?? 0).toLocaleString()}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Avg / Course</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {data.summary.avg_per_course ?? "—"}
              </p>
            </div>
          </div>

          <GraphStudio data={data.teachers} height={320} />
          <DataTable
            data={data.teachers}
            title="Teachers by Base Apex (Course Frequency & Participants)"
          />
        </>
      )}
    </div>
  );
}
