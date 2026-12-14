import { useEffect, useRef, useState } from "react";
import { Play, RotateCcw, Users } from "lucide-react";
import { fetchTeacherReport } from "../api";
import type { MetaResponse, TeacherReportResponse } from "../types";
import { CourseMultiSelect } from "./CourseMultiSelect";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

interface TeacherPerformanceViewProps {
  meta: MetaResponse | null;
  isActive?: boolean;
}

function getDefaultDates() {
  const today = new Date();
  const oneYearAgo = new Date(today);
  oneYearAgo.setFullYear(today.getFullYear() - 1);
  const fmt = (d: Date) => d.toISOString().slice(0, 10);
  return { from: fmt(oneYearAgo), to: fmt(today) };
}

export function TeacherPerformanceView({ meta, isActive = true }: TeacherPerformanceViewProps) {
  const defaults = getDefaultDates();
  const hasLoadedRef = useRef(false);
  const [codesInput, setCodesInput] = useState("");
  const [selectedCourseIds, setSelectedCourseIds] = useState<string[]>([]);
  const [employmentType, setEmploymentType] = useState("all");
  const [deskId, setDeskId] = useState("");
  const [dateFrom, setDateFrom] = useState(defaults.from);
  const [dateTo, setDateTo] = useState(defaults.to);
  const [data, setData] = useState<TeacherReportResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runReport = async (overrides?: {
    codes?: string;
    courseIds?: string[];
    emp?: string;
    desk?: string;
    from?: string;
    to?: string;
  }) => {
    setLoading(true);
    setError(null);
    try {
      const raw = overrides?.codes ?? codesInput;
      const teacher_codes = raw
        .split(/[\s,;]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      const res = await fetchTeacherReport({
        teacher_codes,
        course_type_ids: overrides?.courseIds ?? selectedCourseIds,
        employment_type: overrides?.emp ?? employmentType,
        desk_id: (overrides?.desk ?? deskId) ? Number(overrides?.desk ?? deskId) : null,
        date_from: (overrides?.from ?? dateFrom) || null,
        date_to: (overrides?.to ?? dateTo) || null,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load teacher report.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isActive && !hasLoadedRef.current) {
      hasLoadedRef.current = true;
      void runReport();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive]);

  const toggleTeacherChip = (code: string) => {
    const existing = codesInput
      .split(/[\s,;]+/)
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    const next = existing.includes(code)
      ? existing.filter((c) => c !== code)
      : [...existing, code];
    setCodesInput(next.join(", "));
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">Teacher Performance</h2>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                const d = getDefaultDates();
                setCodesInput("");
                setSelectedCourseIds([]);
                setEmploymentType("all");
                setDeskId("");
                setDateFrom(d.from);
                setDateTo(d.to);
                void runReport({
                  codes: "",
                  courseIds: [],
                  emp: "all",
                  desk: "",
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

        <div className="grid grid-cols-1 gap-3 md:grid-cols-6">
          <div className="md:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Teacher Codes (comma or space separated; blank = all)
            </label>
            <input
              type="text"
              value={codesInput}
              onChange={(e) => setCodesInput(e.target.value)}
              placeholder="Enter teacher codes (comma or space separated)"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div>
            <CourseMultiSelect
              courses={meta?.courses ?? []}
              subGroups={meta?.course_sub_groups ?? []}
              selectedIds={selectedCourseIds}
              onChange={setSelectedCourseIds}
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Employment Type</label>
            <select
              value={employmentType}
              onChange={(e) => setEmploymentType(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              <option value="all">All Types</option>
              {meta?.employment_types.map((emp) => (
                <option key={emp} value={emp}>
                  {emp}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Desk</label>
            <select
              value={deskId}
              onChange={(e) => setDeskId(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              <option value="">All Desks</option>
              {meta?.desks.map((d) => (
                <option key={d.desk_id} value={String(d.desk_id)}>
                  {d.desk_name}
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">From</label>
              <input
                type="date"
                value={dateFrom}
                onChange={(e) => setDateFrom(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-600">To</label>
              <input
                type="date"
                value={dateTo}
                onChange={(e) => setDateTo(e.target.value)}
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
              />
            </div>
          </div>
        </div>

        {meta?.teachers && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
            <span className="text-[11px] font-medium text-slate-400">Quick toggle:</span>
            {meta.teachers.slice(0, 12).map((t) => {
              const selected = codesInput
                .toUpperCase()
                .split(/[\s,;]+/)
                .includes(t.teacher_code.toUpperCase());
              return (
                <button
                  key={t.teacher_code}
                  type="button"
                  onClick={() => toggleTeacherChip(t.teacher_code)}
                  className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                    selected
                      ? "bg-indigo-100 text-indigo-800 ring-1 ring-indigo-300"
                      : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                  }`}
                >
                  {t.teacher_code} · {t.teacher_name.split(" ")[0]}
                </button>
              );
            })}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {data && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Teachers Matched</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {data.summary.teachers_matched}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Courses Taught</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {data.summary.total_courses_taught}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Participants Attended</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {data.summary.total_participants_attended}
              </p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
              <p className="text-[11px] font-medium text-slate-500">Avg / Course</p>
              <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                {data.summary.avg_per_course ?? "—"}
              </p>
            </div>
          </div>

          <GraphStudio data={data.summary_by_course_type} height={320} />
          <DataTable
            data={data.summary_by_course_type}
            title="Summary by Course Type ID"
            maxHeightClass="max-h-[320px]"
          />
          <DataTable data={data.events} title="Individual Course Events" />
        </>
      )}
    </div>
  );
}
