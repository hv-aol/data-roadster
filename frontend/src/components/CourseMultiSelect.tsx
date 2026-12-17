import { useEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, Search, X } from "lucide-react";
import type { CourseOption } from "../types";

interface CourseMultiSelectProps {
  courses: CourseOption[];
  deletedIds?: string[];
  /** Desk chosen in the page's Desk filter ("" = all desks): only that desk's courses are listed. */
  deskId?: string;
  selectedIds: string[];
  onChange: (ids: string[]) => void;
  label?: string;
}

export function CourseMultiSelect({
  courses,
  deletedIds = [],
  deskId = "",
  selectedIds,
  onChange,
  label = "Courses",
}: CourseMultiSelectProps) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, []);

  // Courses of the chosen desk (all desks when none), one row per course id, sorted by label
  const deskCourses = useMemo(() => {
    const seen = new Set<string>();
    return courses
      .filter((c) => !deskId || String(c.desk_id) === deskId)
      .filter((c) => {
        if (seen.has(c.course_type_id)) return false;
        seen.add(c.course_type_id);
        return true;
      })
      .sort((a, b) => a.course_label.localeCompare(b.course_label));
  }, [courses, deskId]);

  // Switching desk drops selected courses that the new desk does not offer
  useEffect(() => {
    if (courses.length === 0 || selectedIds.length === 0) return;
    const available = new Set(deskCourses.map((c) => c.course_type_id));
    const kept = selectedIds.filter((id) => available.has(id));
    if (kept.length !== selectedIds.length) onChange(kept);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [deskCourses]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return deskCourses;
    const wantsDeleted = q.length >= 3 && "deleted".startsWith(q);
    return deskCourses.filter(
      (c) =>
        (wantsDeleted && deletedIds.includes(c.course_type_id)) ||
        c.course_name.toLowerCase().includes(q) ||
        c.course_type_id.toLowerCase().includes(q) ||
        c.course_label.toLowerCase().includes(q)
    );
  }, [deskCourses, search, deletedIds]);

  const selectedSet = useMemo(() => new Set(selectedIds), [selectedIds]);
  const deletedSet = useMemo(() => new Set(deletedIds), [deletedIds]);
  const activeCourses = useMemo(() => filtered.filter((c) => !deletedSet.has(c.course_type_id)), [filtered, deletedSet]);
  const deletedCourses = useMemo(() => filtered.filter((c) => deletedSet.has(c.course_type_id)), [filtered, deletedSet]);

  const toggleId = (id: string) => {
    if (selectedSet.has(id)) {
      onChange(selectedIds.filter((item) => item !== id));
    } else {
      onChange([...selectedIds, id]);
    }
  };

  const buttonText = useMemo(() => {
    if (selectedIds.length === 0) return "All Courses";
    if (selectedIds.length === 1) {
      const found = courses.find((c) => c.course_type_id === selectedIds[0]);
      return found ? `${found.course_label} (${found.course_type_id})` : selectedIds[0];
    }
    return `${selectedIds.length} courses selected`;
  }, [selectedIds, courses]);

  return (
    <div ref={containerRef} className="relative">
      <label className="mb-1 block text-xs font-medium text-slate-600">{label}</label>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-2 text-left text-xs text-slate-900 transition hover:bg-white focus:border-indigo-500 focus:bg-white focus:outline-none"
      >
        <span className="truncate">{buttonText}</span>
        <div className="flex shrink-0 items-center gap-1">
          {selectedIds.length > 0 && (
            <span
              role="button"
              tabIndex={0}
              onClick={(e) => {
                e.stopPropagation();
                onChange([]);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.stopPropagation();
                  onChange([]);
                }
              }}
              title="Clear selected courses"
              className="rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
            >
              <X className="h-3 w-3" />
            </span>
          )}
          <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
        </div>
      </button>

      {open && (
        <div className="absolute left-0 z-30 mt-1.5 w-80 max-w-[90vw] rounded-xl border border-slate-200 bg-white p-2.5 shadow-lg">
          <div className="relative mb-2">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search course name or ID..."
              autoFocus
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>

          <div className="mb-2 flex items-center justify-between border-b border-slate-100 pb-1.5 text-[11px]">
            <button
              type="button"
              onClick={() => {
                const merged = new Set(selectedIds);
                filtered.forEach((c) => merged.add(c.course_type_id));
                onChange(Array.from(merged));
              }}
              className="font-medium text-indigo-600 hover:underline"
            >
              Select visible ({filtered.length})
            </button>
            <button
              type="button"
              onClick={() => onChange([])}
              className="font-medium text-slate-500 hover:text-slate-800"
            >
              Clear all
            </button>
          </div>

          <div className="max-h-60 space-y-0.5 overflow-y-auto pr-1">
            {filtered.length === 0 ? (
              <p className="py-4 text-center text-xs text-slate-400">No matching courses.</p>
            ) : (
              [
                ...activeCourses.map((course) => ({ course, deleted: false })),
                ...deletedCourses.map((course) => ({ course, deleted: true })),
              ].map(({ course, deleted }, idx) => {
                const checked = selectedSet.has(course.course_type_id);
                return (
                  <div key={course.course_type_id}>
                  {deleted && idx === activeCourses.length && (
                    <p className="mt-1.5 border-t border-slate-100 px-2 pb-0.5 pt-1.5 text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      Deleted ({deletedCourses.length})
                    </p>
                  )}
                  <button
                    type="button"
                    onClick={() => toggleId(course.course_type_id)}
                    className={`flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-xs transition ${
                      checked ? "bg-indigo-50 text-indigo-900" : "text-slate-700 hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <span
                        className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${
                          checked
                            ? "border-indigo-600 bg-indigo-600 text-white"
                            : "border-slate-300 bg-white"
                        }`}
                      >
                        {checked && <Check className="h-3 w-3" />}
                      </span>
                      <span className="truncate font-medium" title={course.course_name}>{course.course_label}</span>
                    </div>
                    <span className="shrink-0 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500 tabular-nums">
                      #{course.course_type_id}
                    </span>
                  </button>
                  </div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
