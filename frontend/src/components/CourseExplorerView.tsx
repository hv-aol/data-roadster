import { useEffect, useRef, useState } from "react";
import { Filter, MapPin, RotateCcw } from "lucide-react";
import { fetchCoursesReport } from "../api";
import type { DataFrameResponse, MetaResponse } from "../types";
import { CourseMultiSelect } from "./CourseMultiSelect";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

interface CourseExplorerViewProps {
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

export function CourseExplorerView({ meta, isActive = true }: CourseExplorerViewProps) {
  const defaults = getDefaultDates();
  const hasLoadedRef = useRef(false);
  const [apexName, setApexName] = useState("");
  const [district, setDistrict] = useState("");
  const [deskId, setDeskId] = useState("");
  const [selectedCourseIds, setSelectedCourseIds] = useState<string[]>([]);
  const [status, setStatus] = useState("");
  const [dateFrom, setDateFrom] = useState(defaults.from);
  const [dateTo, setDateTo] = useState(defaults.to);
  const [search, setSearch] = useState("");
  const [programId, setProgramId] = useState("");
  const [data, setData] = useState<DataFrameResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadCourses = async (overrides?: {
    apexName?: string;
    district?: string;
    deskId?: string;
    courseIds?: string[];
    status?: string;
    dateFrom?: string;
    dateTo?: string;
    search?: string;
    programId?: string;
  }) => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchCoursesReport({
        apex_name: overrides?.apexName ?? apexName,
        district: overrides?.district ?? district,
        desk_id: overrides?.deskId ?? deskId,
        course_type_ids: overrides?.courseIds ?? selectedCourseIds,
        status: overrides?.status ?? status,
        date_from: overrides?.dateFrom ?? dateFrom,
        date_to: overrides?.dateTo ?? dateTo,
        search: overrides?.search ?? search,
        program_id: overrides?.programId ?? programId,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load events.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (isActive && !hasLoadedRef.current) {
      hasLoadedRef.current = true;
      void loadCourses();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActive]);

  const resetFilters = () => {
    const d = getDefaultDates();
    setApexName("");
    setDistrict("");
    setDeskId("");
    setSelectedCourseIds([]);
    setStatus("");
    setDateFrom(d.from);
    setDateTo(d.to);
    setSearch("");
    setProgramId("");
    void loadCourses({
      apexName: "",
      district: "",
      deskId: "",
      courseIds: [],
      status: "",
      dateFrom: d.from,
      dateTo: d.to,
      search: "",
      programId: "",
    });
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <MapPin className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">Course Explorer</h2>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={resetFilters}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
            <button
              type="button"
              onClick={() => void loadCourses()}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-60"
            >
              <Filter className="h-3.5 w-3.5" />
              {loading ? "Filtering..." : "Apply Filters"}
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="sm:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Program ID <span className="font-normal text-slate-400">(ignores other filters)</span>
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={programId}
                onChange={(e) => setProgramId(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void loadCourses();
                  }
                }}
                placeholder="Exact Program ID (e.g. PRG-2026-001)"
                className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
              />
              <button
                type="button"
                onClick={() => void loadCourses()}
                disabled={loading || !programId.trim()}
                className="shrink-0 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-50"
              >
                Lookup
              </button>
            </div>
          </div>
        </div>

        <div
          className={`mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4 transition ${
            programId.trim() ? "pointer-events-none opacity-45" : ""
          }`}
        >
          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Apex Name</label>
            <select
              value={apexName}
              onChange={(e) => setApexName(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              <option value="">All Apexes</option>
              {meta?.apex_names.map((sa) => (
                <option key={sa} value={sa}>
                  {sa}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Event District</label>
            <select
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              <option value="">All Districts</option>
              {meta?.districts.map((dist) => (
                <option key={dist} value={dist}>
                  {dist}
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
            <CourseMultiSelect
              courses={meta?.courses ?? []}
              deletedIds={meta?.deleted_course_ids}
              deskId={deskId}
              selectedIds={selectedCourseIds}
              onChange={setSelectedCourseIds}
              label="Courses (by ID)"
            />
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Event Status</label>
            <select
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            >
              <option value="">Not Cancelled (Default)</option>
              <option value="ALL">All Statuses (Incl. Cancelled)</option>
              {meta?.statuses
                .filter((st) => st.toLowerCase() !== "not cancelled")
                .map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
            </select>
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

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-600">Search Event Name</label>
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void loadCourses();
                }
              }}
              placeholder="Search by event name..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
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
          {data.summary && (() => {
            const matched = Number(data.summary.total_events ?? 0);
            const participants = Number(data.summary.total_registrations ?? 0);
            const avgPerCourse = matched > 0 ? (participants / matched).toFixed(1) : "—";
            return (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                  <p className="text-[11px] font-medium text-slate-500">Courses Matched</p>
                  <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                    {matched.toLocaleString()}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-400">
                    {selectedCourseIds.length > 0
                      ? `${selectedCourseIds.length} selected course type(s)`
                      : "All selected filters"}
                  </p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                  <p className="text-[11px] font-medium text-slate-500">Total Participants</p>
                  <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                    {participants.toLocaleString()}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-400">Sum across matched courses</p>
                </div>
                <div className="rounded-xl border border-slate-200 bg-white px-4 py-3">
                  <p className="text-[11px] font-medium text-slate-500">Avg Participants / Course</p>
                  <p className="mt-1 text-xl font-bold text-slate-900 tabular-nums">
                    {avgPerCourse}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-400">Matched courses average</p>
                </div>
              </div>
            );
          })()}

          <GraphStudio data={data} height={330} />
          <DataTable data={data} title="Events Summary Dataframe" />
        </>
      )}
    </div>
  );
}
