import { useState } from "react";
import { Play, RotateCcw, UserX } from "lucide-react";
import { fetchInactiveTeachers } from "../api";
import type { MetaResponse, TeacherInactiveResponse } from "../types";
import { CourseMultiSelect } from "./CourseMultiSelect";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

interface InactiveTeachersViewProps {
  meta: MetaResponse | null;
}

function getDatesMonthsAgo(months: number) {
  const today = new Date();
  const from = new Date(today);
  from.setMonth(today.getMonth() - months);
  const fmt = (d: Date) => d.toISOString().slice(0, 10);
  return { from: fmt(from), to: fmt(today) };
}

export function InactiveTeachersView({ meta }: InactiveTeachersViewProps) {
  const [selectedCourseIds, setSelectedCourseIds] = useState<string[]>([]);
  const [employmentType, setEmploymentType] = useState("all");
  const [lookbackMonths, setLookbackMonths] = useState<number>(3);
  const [deskId, setDeskId] = useState("");
  const [apexName, setApexName] = useState("");
  const [district, setDistrict] = useState("");
  const [stateFilter, setStateFilter] = useState("");
  const [cityFilter, setCityFilter] = useState("");
  const [data, setData] = useState<TeacherInactiveResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const runSearch = async () => {
    if (selectedCourseIds.length === 0) {
      setError("Please select at least one course to check teacher eligibility.");
      return;
    }
    setLoading(true);
    setError(null);
    const range = getDatesMonthsAgo(lookbackMonths);
    try {
      const res = await fetchInactiveTeachers({
        course_type_ids: selectedCourseIds,
        employment_type: employmentType,
        teacher_status: "Active",
        desk_id: deskId ? Number(deskId) : null,
        apex_name: apexName || null,
        district: district || null,
        state: stateFilter.trim() || null,
        city: cityFilter.trim() || null,
        date_from: range.from,
        date_to: range.to,
      });
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load inactive teachers.");
    } finally {
      setLoading(false);
    }
  };

  const resetFilters = () => {
    setSelectedCourseIds([]);
    setEmploymentType("all");
    setLookbackMonths(3);
    setDeskId("");
    setApexName("");
    setDistrict("");
    setStateFilter("");
    setCityFilter("");
    setError(null);
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <UserX className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Inactive Eligible Teachers (Not Taught in Window)
            </h2>
          </div>

          <button
            type="button"
            onClick={resetFilters}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <CourseMultiSelect
            courses={meta?.courses ?? []}
            deskId={deskId}
            selectedIds={selectedCourseIds}
            onChange={setSelectedCourseIds}
            label="Eligible Courses (Required)"
          />

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Employment Type
            </label>
            <select
              value={employmentType}
              onChange={(e) => setEmploymentType(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
            >
              <option value="all">All Types</option>
              <option value="FullTime">FullTime</option>
              <option value="PartTime">PartTime</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Not Taught In
            </label>
            <select
              value={lookbackMonths}
              onChange={(e) => setLookbackMonths(Number(e.target.value))}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
            >
              <option value={3}>Last 3 months</option>
              <option value={6}>Last 6 months</option>
              <option value={12}>Last one year</option>
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Desk
            </label>
            <select
              value={deskId}
              onChange={(e) => setDeskId(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
            >
              <option value="">All Assigned Desks</option>
              {(meta?.desks ?? []).map((d) => (
                <option key={d.desk_id} value={d.desk_id}>
                  {d.desk_name} (ID {d.desk_id})
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Base Apex
            </label>
            <select
              value={apexName}
              onChange={(e) => setApexName(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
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
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Base District
            </label>
            <select
              value={district}
              onChange={(e) => setDistrict(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
            >
              <option value="">All Districts</option>
              {(meta?.districts ?? []).map((dist) => (
                <option key={dist} value={dist}>
                  {dist}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Base State
            </label>
            <input
              type="text"
              value={stateFilter}
              onChange={(e) => setStateFilter(e.target.value)}
              placeholder="e.g. Karnataka"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div>
            <label className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">
              Base City
            </label>
            <input
              type="text"
              value={cityFilter}
              onChange={(e) => setCityFilter(e.target.value)}
              placeholder="e.g. Bengaluru"
              className="w-full rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div className="flex items-end">
            <button
              type="button"
              onClick={() => void runSearch()}
              disabled={loading || selectedCourseIds.length === 0}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {loading ? "Searching..." : "Find Inactive Teachers"}
            </button>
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
          <GraphStudio data={data.summary_by_course_type} height={320} />

          <DataTable
            data={data.summary_by_course_type}
            title="Summary by Course Type (Eligible vs Not Taught)"
          />

          <DataTable
            data={data.teachers}
            title="Inactive Eligible Teachers (1 Row per Teacher)"
          />
        </>
      )}
    </div>
  );
}
