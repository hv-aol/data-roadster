import { useEffect, useMemo, useRef, useState } from "react";
import { Search, UserCheck, X } from "lucide-react";
import { fetchTeacherDetails, searchTeachers } from "../api";
import type { MetaResponse, TeacherDetailsResponse, TeacherSearchItem } from "../types";
import { DataTable } from "./DataTable";

interface TeacherDetailsViewProps {
  meta: MetaResponse | null;
}

export function TeacherDetailsView({ meta }: TeacherDetailsViewProps) {
  const [teacherCode, setTeacherCode] = useState("");
  const [suggestions, setSuggestions] = useState<TeacherSearchItem[]>([]);
  const [searching, setSearching] = useState(false);
  const [showDropdown, setShowDropdown] = useState(false);
  const [data, setData] = useState<TeacherDetailsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const quickTeachers = useMemo(() => (meta?.teachers ?? []).slice(0, 8), [meta]);

  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setShowDropdown(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    const q = teacherCode.trim();
    if (q.length < 2) {
      setSuggestions([]);
      setSearching(false);
      return;
    }
    let cancelled = false;
    setSearching(true);
    const timer = window.setTimeout(async () => {
      try {
        const res = await searchTeachers(q, 20);
        if (!cancelled) {
          setSuggestions(res.items);
        }
      } catch {
        if (!cancelled) {
          setSuggestions([]);
        }
      } finally {
        if (!cancelled) {
          setSearching(false);
        }
      }
    }, 250);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [teacherCode]);

  const handleLookup = async (overrideCode?: string) => {
    const raw = (overrideCode ?? teacherCode).trim();
    if (!raw || loading) return;

    let code = raw;
    if (!overrideCode) {
      const exactMatch = suggestions.find(
        (s) => s.teacher_code.toLowerCase() === raw.toLowerCase()
      );
      if (exactMatch) {
        code = exactMatch.teacher_code;
      } else if (suggestions.length === 1) {
        code = suggestions[0].teacher_code;
        setTeacherCode(code);
      } else if (suggestions.length > 1) {
        setShowDropdown(true);
        setError("Multiple teachers match your search — please select one from the dropdown.");
        return;
      }
    }

    setShowDropdown(false);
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
          <div ref={containerRef} className="relative min-w-[240px] flex-1">
            <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={teacherCode}
              onFocus={() => {
                if (teacherCode.trim().length >= 2) setShowDropdown(true);
              }}
              onChange={(e) => {
                setTeacherCode(e.target.value);
                setShowDropdown(true);
                setError(null);
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape") setShowDropdown(false);
              }}
              placeholder="Search by teacher name or code (e.g. Priya or KR0098)..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-8 pr-8 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
            {teacherCode && (
              <button
                type="button"
                aria-label="Clear search"
                onClick={() => {
                  setTeacherCode("");
                  setSuggestions([]);
                  setShowDropdown(false);
                }}
                className="absolute right-2.5 top-2 rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}

            {showDropdown && teacherCode.trim().length >= 2 && (
              <div className="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-lg border border-slate-200 bg-white py-1 shadow-lg">
                {searching ? (
                  <div className="px-3 py-2 text-xs text-slate-500">Searching teachers...</div>
                ) : suggestions.length === 0 ? (
                  <div className="px-3 py-2 text-xs text-slate-500">No matching teachers found.</div>
                ) : (
                  suggestions.map((item) => (
                    <button
                      key={item.teacher_code}
                      type="button"
                      onClick={() => {
                        setTeacherCode(item.teacher_code);
                        setShowDropdown(false);
                        void handleLookup(item.teacher_code);
                      }}
                      className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-indigo-50"
                    >
                      <div className="min-w-0">
                        <span className="font-medium text-slate-900">{item.teacher_name}</span>
                        <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                          {item.teacher_code}
                        </span>
                      </div>
                      <span className="shrink-0 text-[11px] text-slate-500">
                        {[item.teacher_apex, item.teacher_state, item.employment_type]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </button>
                  ))
                )}
              </div>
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
                  setShowDropdown(false);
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
