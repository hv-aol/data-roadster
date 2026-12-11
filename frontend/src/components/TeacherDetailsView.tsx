import { useMemo, useState } from "react";
import { Search, UserCheck, X } from "lucide-react";
import { fetchTeacherDetails } from "../api";
import type { MetaResponse, TeacherDetailsResponse } from "../types";
import { DataTable } from "./DataTable";

interface TeacherDetailsViewProps {
  meta: MetaResponse | null;
}

export function TeacherDetailsView({ meta }: TeacherDetailsViewProps) {
  const [teacherCode, setTeacherCode] = useState("");
  const [data, setData] = useState<TeacherDetailsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const quickTeachers = useMemo(() => (meta?.teachers ?? []).slice(0, 8), [meta]);

  const handleLookup = async (overrideCode?: string) => {
    const code = (overrideCode ?? teacherCode).trim();
    if (!code || loading) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchTeacherDetails(code);
      setData(res);
    } catch (err) {
      setData(null);
      setError(err instanceof Error ? err.message : "Failed to load teacher details.");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center gap-2">
          <UserCheck className="h-4 w-4 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-900">Teacher Details & TTC Journey</h2>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleLookup();
          }}
          className="flex flex-wrap gap-2"
        >
          <div className="relative min-w-[240px] flex-1">
            <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={teacherCode}
              onChange={(e) => setTeacherCode(e.target.value)}
              placeholder="Enter teacher code (e.g. KR0098)..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-8 pr-8 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
            {teacherCode && (
              <button
                type="button"
                aria-label="Clear teacher code"
                onClick={() => setTeacherCode("")}
                className="absolute right-2.5 top-2 rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <button
            type="submit"
            disabled={loading || !teacherCode.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-50"
          >
            {loading ? "Loading..." : "Lookup Teacher"}
          </button>
        </form>

        {quickTeachers.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5">
            <span className="text-[11px] font-medium text-slate-400">Sample teachers:</span>
            {quickTeachers.map((t) => (
              <button
                key={t.teacher_code}
                type="button"
                onClick={() => {
                  setTeacherCode(t.teacher_code);
                  void handleLookup(t.teacher_code);
                }}
                className="rounded-md bg-slate-100 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-indigo-50 hover:text-indigo-700"
              >
                {t.teacher_code} · {t.teacher_name}
              </button>
            ))}
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {data && (
        <div className="space-y-5">
          <DataTable data={data.personal_details} title="Teacher Personal Details" />
          <DataTable data={data.ttc_journey} title="TTC Eligibility Journey (Course Type by Year)" />
        </div>
      )}
    </div>
  );
}
