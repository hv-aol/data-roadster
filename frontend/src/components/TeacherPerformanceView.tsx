import { useState } from "react";
import { AlertTriangle, Play, RotateCcw, Users } from "lucide-react";
import { fetchTeacherReport } from "../api";
import type { MetaResponse, TeacherReportResponse } from "../types";
import { CourseMultiSelect } from "./CourseMultiSelect";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

interface TeacherPerformanceViewProps {
  meta: MetaResponse | null;
  isActive?: boolean;
  deskIds?: number[];
}

function getDefaultDates() {
  const today = new Date();
  const threeMonthsAgo = new Date(today);
  threeMonthsAgo.setMonth(today.getMonth() - 3);
  const fmt = (d: Date) => d.toISOString().slice(0, 10);
  return { from: fmt(threeMonthsAgo), to: fmt(today) };
}

export function TeacherPerformanceView({ meta, deskIds }: TeacherPerformanceViewProps) {
  const defaults = getDefaultDates();
  const [codesInput, setCodesInput] = useState("");
  const [selectedCourseIds, setSelectedCourseIds] = useState<string[]>([]);
  const [employmentType, setEmploymentType] = useState("all");
  const [deskId, setDeskId] = useState("");
  const [apexName, setApexName] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [dateFrom, setDateFrom] = useState(defaults.from);
  const [dateTo, setDateTo] = useState(defaults.to);
  const [data, setData] = useState<TeacherReportResponse | null>(null);
  const [eventViewMode, setEventViewMode] = useState<"teacher_course" | "merged_program">("teacher_course");
  const [lastQueryContext, setLastQueryContext] = useState<{
    codes: string[];
    apex: string;
    state: string;
  } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runReport = async (overrides?: {
    codes?: string;
    courseIds?: string[];
    emp?: string;
    desk?: string;
    apex?: string;
    state?: string;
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
      const nextApex = (overrides?.apex ?? apexName).trim();
      const nextState = (overrides?.state ?? stateFilter).trim();
      const res = await fetchTeacherReport({
        teacher_codes,
        course_type_ids: overrides?.courseIds ?? selectedCourseIds,
        employment_type: overrides?.emp ?? employmentType,
        desk_id: (overrides?.desk ?? deskId) ? Number(overrides?.desk ?? deskId) : null,
        apex_name: nextApex || null,
        state: nextState || null,
        date_from: (overrides?.from ?? dateFrom) || null,
        date_to: (overrides?.to ?? dateTo) || null,
      });
      setData(res);
      setLastQueryContext({
        codes: teacher_codes,
        apex: nextApex,
        state: nextState,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load teacher report.");
    } finally {
      setLoading(false);
    }
  };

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
          <div>
            <div className="flex items-center gap-2">
              <Users className="h-4 w-4 text-indigo-600" />
              <h2 className="text-sm font-semibold text-slate-900">Course &amp; Teacher Activity</h2>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-500">
              Filters by <span className="font-medium text-slate-700">where the course happened</span> (Course Apex &amp; State) — shows courses conducted in that Apex regardless of the teacher&apos;s Base Apex.
            </p>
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
                setApexName("");
                setStateFilter("");
                setDateFrom(d.from);
                setDateTo(d.to);
                void runReport({
                  codes: "",
                  courseIds: [],
                  emp: "all",
                  desk: "",
                  apex: "",
                  state: "",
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
              deletedIds={meta?.deleted_course_ids}
              deskId={deskId}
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

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Course Apex</label>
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
            <label className="mb-1 block text-xs font-medium text-slate-600">State</label>
            <input
              type="text"
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
              placeholder="e.g. Karnataka"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-2 gap-2 md:col-span-2">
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
          {data.events.row_count === 0 &&
            lastQueryContext &&
            lastQueryContext.codes.length > 0 &&
            (lastQueryContext.apex || lastQueryContext.state) && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-800">
                <div className="flex items-start gap-2">
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                  <span>
                    No events found for teacher code(s){" "}
                    <span className="font-semibold">{lastQueryContext.codes.join(", ")}</span>{" "}
                    with{" "}
                    {[
                      lastQueryContext.apex ? `Apex "${lastQueryContext.apex}"` : "",
                      lastQueryContext.state ? `State "${lastQueryContext.state}"` : "",
                    ]
                      .filter(Boolean)
                      .join(" and ")}
                    . They may teach in a different geography — try clearing the Apex/State filter.
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setApexName("");
                    setStateFilter("");
                    void runReport({ apex: "", state: "" });
                  }}
                  className="rounded-lg border border-amber-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                >
                  Clear Apex &amp; State
                </button>
              </div>
            )}

          {(() => {
            const activeDesks = deskIds ?? meta?.active_desk_ids ?? [];
            const hasIp = activeDesks.includes(1);
            const hasHp = activeDesks.includes(22);

            const kpiCards: { label: string; value: number; sub: string }[] = [];
            if (hasIp && hasHp) {
              kpiCards.push(
                {
                  label: "IP (General + Vacation) · Teachers",
                  value: Number(data.summary.ip_combined_teachers ?? 0),
                  sub: "Child & Teen Desk",
                },
                {
                  label: "IP (General + Vacation) · Courses",
                  value: Number(data.summary.ip_combined_courses ?? 0),
                  sub: "Child & Teen Desk",
                },
                {
                  label: "HP (All Courses) · Teachers",
                  value: Number(data.summary.hp_teachers ?? 0),
                  sub: "HP Desk",
                },
                {
                  label: "HP (All Courses) · Courses",
                  value: Number(data.summary.hp_courses ?? 0),
                  sub: "HP Desk",
                },
              );
            } else if (hasIp) {
              kpiCards.push(
                {
                  label: "IP General · Teachers",
                  value: Number(data.summary.ip_general_teachers ?? 0),
                  sub: "Child & Teen Desk",
                },
                {
                  label: "IP General · Courses",
                  value: Number(data.summary.ip_general_courses ?? 0),
                  sub: "Child & Teen Desk",
                },
                {
                  label: "IP Vacation · Teachers",
                  value: Number(data.summary.ip_vacation_teachers ?? 0),
                  sub: "Child & Teen Desk",
                },
                {
                  label: "IP Vacation · Courses",
                  value: Number(data.summary.ip_vacation_courses ?? 0),
                  sub: "Child & Teen Desk",
                },
              );
            } else if (hasHp) {
              kpiCards.push(
                {
                  label: "HP (All Courses) · Teachers",
                  value: Number(data.summary.hp_teachers ?? 0),
                  sub: "HP Desk",
                },
                {
                  label: "HP (All Courses) · Courses",
                  value: Number(data.summary.hp_courses ?? 0),
                  sub: "HP Desk",
                },
              );
            } else {
              kpiCards.push(
                {
                  label: "Teachers Matched",
                  value: Number(data.summary.teachers_matched ?? 0),
                  sub: "Active filters",
                },
                {
                  label: "Courses Taught",
                  value: Number(data.summary.total_courses_taught ?? 0),
                  sub: "Active filters",
                },
              );
            }

            return (
              <div className={`grid grid-cols-2 gap-3 ${kpiCards.length >= 4 ? "sm:grid-cols-4" : ""}`}>
                {kpiCards.map((card) => (
                  <div key={card.label} className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                    <p className="text-[11px] font-medium text-slate-500">{card.label}</p>
                    <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                      {card.value.toLocaleString()}
                    </p>
                    <p className="mt-1 text-[11px] text-slate-400">{card.sub}</p>
                  </div>
                ))}
              </div>
            );
          })()}

          <GraphStudio data={data.summary_by_course_type} height={320} />
          <DataTable
            data={data.summary_by_course_type}
            title="Summary by Course Type ID"
            maxHeightClass="max-h-[320px]"
          />
          {data.summary_by_teacher && (
            <DataTable
              data={data.summary_by_teacher}
              title="Summary by Teacher (1 Row per Teacher)"
              maxHeightClass="max-h-[360px]"
            />
          )}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 shadow-xs">
            <span className="text-xs font-semibold text-slate-700">Course Events View</span>
            <div className="flex flex-wrap items-center gap-4 text-xs">
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-slate-700">
                <input
                  type="radio"
                  name="teacher-events-view-mode"
                  checked={eventViewMode === "teacher_course"}
                  onChange={() => setEventViewMode("teacher_course")}
                  className="text-indigo-600 focus:ring-indigo-500"
                />
                <span>By Teacher &amp; Course</span>
              </label>
              <label className="inline-flex cursor-pointer items-center gap-1.5 text-slate-700">
                <input
                  type="radio"
                  name="teacher-events-view-mode"
                  checked={eventViewMode === "merged_program"}
                  onChange={() => setEventViewMode("merged_program")}
                  className="text-indigo-600 focus:ring-indigo-500"
                />
                <span>Merged by Program ID (Teachers List + Summed Pax)</span>
              </label>
            </div>
          </div>

          <DataTable
            data={
              eventViewMode === "merged_program" && data.merged_events
                ? data.merged_events
                : data.events
            }
            title={
              eventViewMode === "merged_program"
                ? "Course Events (Merged by Program ID)"
                : "Individual Course Events (1 Row per Teacher & Course)"
            }
          />
        </>
      )}
    </div>
  );
}
