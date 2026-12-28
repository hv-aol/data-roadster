import { useCallback, useEffect, useState } from "react";
import { Check, DatabaseZap, Flag, Play, RefreshCw, Search, Trash2 } from "lucide-react";
import {
  deleteSemanticCache,
  fetchSemanticCache,
  flagSemanticCache,
  testSemanticCacheSql,
  updateSemanticCache,
} from "../api";
import type { DataFrameResponse, SemanticCacheEntry } from "../types";

const STATUS_BADGE: Record<SemanticCacheEntry["status"], string> = {
  active: "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200",
  pending_review: "bg-indigo-50 text-indigo-700 ring-1 ring-indigo-200",
  flagged: "bg-amber-50 text-amber-700 ring-1 ring-amber-200",
  stale: "bg-slate-100 text-slate-600 ring-1 ring-slate-200",
  invalid: "bg-rose-50 text-rose-700 ring-1 ring-rose-200",
};

function formatSqlForDisplay(sql: string): string {
  const trimmed = sql.trim();
  if (!trimmed) return "";
  if (trimmed.includes("\n")) return trimmed;
  return trimmed
    .replace(/\s+(FROM|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|UNION ALL|UNION)\b/gi, "\n$1")
    .replace(/\s+(LEFT OUTER JOIN|RIGHT OUTER JOIN|LEFT JOIN|RIGHT JOIN|INNER JOIN|CROSS JOIN|JOIN)\b/gi, "\n$1")
    .replace(/\s+(AND|OR)\s+(?![^()]*\))/gi, "\n  $1 ")
    .replace(/,\s+/g, ",\n  ");
}

const KEYWORD_FILTERS = [
  { label: "All", keyword: "" },
  { label: "Teachers", keyword: "teacher" },
  { label: "Courses", keyword: "course" },
  { label: "Events", keyword: "event" },
  { label: "Participants", keyword: "participant" },
  { label: "Program ID", keyword: "program_id" },
  { label: "Inactive", keyword: "inactive" },
];

export function AdminCacheView({
  isActive = true,
  isAdmin = false,
}: {
  isActive?: boolean;
  isAdmin?: boolean;
}) {
  const [entries, setEntries] = useState<SemanticCacheEntry[]>([]);
  const [schemaHash, setSchemaHash] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [draftIntent, setDraftIntent] = useState("");
  const [draftSql, setDraftSql] = useState("");
  const [draftStatus, setDraftStatus] = useState<SemanticCacheEntry["status"]>("active");
  const [testResult, setTestResult] = useState<DataFrameResponse | null>(null);
  const [testError, setTestError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [reviewingId, setReviewingId] = useState<number | null>(null);
  const [reviewNote, setReviewNote] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSemanticCache({ status: statusFilter, search });
      setEntries(res.entries);
      setSchemaHash(res.current_schema_hash);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load semantic cache.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, search]);

  useEffect(() => {
    if (isActive) {
      void load();
    }
  }, [load, isActive]);

  const startEdit = (entry: SemanticCacheEntry) => {
    setEditingId(entry.id);
    setDraftIntent(entry.normalized_intent);
    setDraftSql(formatSqlForDisplay(entry.sql_template));
    setDraftStatus(entry.status);
    setTestResult(null);
    setTestError(null);
  };

  const handleTest = async () => {
    setTestError(null);
    setTestResult(null);
    try {
      const res = await testSemanticCacheSql(draftSql);
      setTestResult(res);
    } catch (err) {
      setTestError(err instanceof Error ? err.message : "SQL test failed.");
    }
  };

  const handleSave = async (id: number) => {
    setSaving(true);
    setTestError(null);
    try {
      await updateSemanticCache(id, {
        normalized_intent: draftIntent,
        sql_template: draftSql,
        status: draftStatus,
      });
      setEditingId(null);
      await load();
    } catch (err) {
      setTestError(err instanceof Error ? err.message : "Failed to save cache entry.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (id: number) => {
    await deleteSemanticCache(id);
    if (editingId === id) setEditingId(null);
    await load();
  };

  const handleApprove = async (id: number) => {
    await updateSemanticCache(id, { status: "active" });
    await load();
  };

  const handleSuggestReview = async (id: number) => {
    await flagSemanticCache(id, reviewNote.trim() || undefined);
    setReviewingId(null);
    setReviewNote("");
    await load();
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <DatabaseZap className="h-4 w-4 text-indigo-600" />
            <h3 className="text-sm font-semibold text-slate-900">Semantic Cache Manager</h3>
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 ring-1 ring-amber-200">
              Experimental
            </span>
            {schemaHash && (
              <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[10px] text-slate-500">
                schema:{schemaHash}
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search utterance, label, or SQL..."
                className="rounded-lg border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
              />
            </div>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
            >
              <option value="all">All statuses</option>
              <option value="active">Active</option>
              <option value="pending_review">Pending Review</option>
              <option value="flagged">Flagged</option>
              <option value="stale">Stale</option>
              <option value="invalid">Invalid</option>
            </select>

            <button
              type="button"
              onClick={() => void load()}
              disabled={loading}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
          <span className="text-[11px] font-medium text-slate-400">Labels:</span>
          {KEYWORD_FILTERS.map((kf) => {
            const active = search.toLowerCase() === kf.keyword;
            return (
              <button
                key={kf.label}
                type="button"
                onClick={() => setSearch(kf.keyword)}
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium transition ${
                  active
                    ? "bg-indigo-100 text-indigo-800 ring-1 ring-indigo-300"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {kf.label}
              </button>
            );
          })}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {error}
        </div>
      )}

      {entries.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-xs text-slate-500">
          No cached NLP queries found for the selected filter.
        </div>
      ) : (
        <div className="space-y-3">
          {entries.map((entry) => {
            const isEditing = editingId === entry.id;
            return (
              <div key={entry.id} className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${STATUS_BADGE[entry.status]}`}>
                        {entry.status}
                      </span>
                      {entry.intent_label && (
                        <span className="rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[10px] font-medium text-slate-600">
                          {entry.intent_label}
                        </span>
                      )}
                      <span className="text-xs font-semibold text-slate-900">{entry.normalized_intent}</span>
                    </div>
                    <p className="text-[11px] text-slate-500">
                      Sample: <span className="italic">"{entry.sample_question}"</span> · Hits:{" "}
                      <span className="font-semibold text-slate-700">{entry.hit_count}</span> · By {entry.created_by}
                    </p>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {isAdmin && (entry.status === "pending_review" || entry.status === "flagged") && !isEditing && (
                      <button
                        type="button"
                        onClick={() => void handleApprove(entry.id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-emerald-700"
                      >
                        <Check className="h-3 w-3" />
                        Approve
                      </button>
                    )}
                    {isAdmin && !isEditing && (
                      <button
                        type="button"
                        onClick={() => startEdit(entry)}
                        className="rounded-lg border border-slate-200 px-2.5 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-50"
                      >
                        Edit / Test
                      </button>
                    )}
                    {isAdmin && (
                      <button
                        type="button"
                        onClick={() => void handleDelete(entry.id)}
                        title="Delete entry"
                        className="rounded-lg border border-rose-200 p-1.5 text-rose-600 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                    {!isAdmin && (
                      <button
                        type="button"
                        onClick={() => {
                          setReviewingId(reviewingId === entry.id ? null : entry.id);
                          setReviewNote(entry.review_note || "");
                        }}
                        className="inline-flex items-center gap-1 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-medium text-amber-800 hover:bg-amber-100"
                      >
                        <Flag className="h-3 w-3" />
                        Suggest Review
                      </button>
                    )}
                  </div>
                </div>

                {entry.explanation && (
                  <div className="mt-2 rounded-lg border border-stone-200 bg-stone-50 px-3 py-1.5 text-xs text-stone-700">
                    <span className="font-semibold text-stone-800">What this query does:</span>{" "}
                    {entry.explanation}
                  </div>
                )}

                {entry.review_note && (
                  <div className="mt-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-1.5 text-[11px] text-amber-900">
                    Review note{entry.flagged_by ? ` (${entry.flagged_by})` : ""}: {entry.review_note}
                  </div>
                )}

                {reviewingId === entry.id && !isAdmin && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                    <input
                      type="text"
                      value={reviewNote}
                      onChange={(e) => setReviewNote(e.target.value)}
                      placeholder="Describe what should be updated in this query..."
                      className="min-w-[220px] flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                    />
                    <button
                      type="button"
                      onClick={() => void handleSuggestReview(entry.id)}
                      className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
                    >
                      Submit Note
                    </button>
                  </div>
                )}

                {!isEditing ? (
                  <pre className="mt-2.5 whitespace-pre-wrap break-words rounded-lg bg-slate-900 p-3 font-mono text-[11px] leading-relaxed text-slate-100">
                    {formatSqlForDisplay(entry.sql_template)}
                  </pre>
                ) : (
                  <div className="mt-3 space-y-3 border-t border-slate-100 pt-3">
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                      <div className="sm:col-span-2">
                        <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                          Normalized Intent
                        </label>
                        <input
                          type="text"
                          value={draftIntent}
                          onChange={(e) => setDraftIntent(e.target.value)}
                          className="w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-[11px] font-semibold text-slate-600">Status</label>
                        <select
                          value={draftStatus}
                          onChange={(e) => setDraftStatus(e.target.value as SemanticCacheEntry["status"])}
                          className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900"
                        >
                          <option value="active">active</option>
                          <option value="pending_review">pending_review</option>
                          <option value="flagged">flagged</option>
                          <option value="stale">stale</option>
                          <option value="invalid">invalid</option>
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="mb-1 block text-[11px] font-semibold text-slate-600">SQL Template</label>
                      <textarea
                        rows={4}
                        value={draftSql}
                        onChange={(e) => setDraftSql(e.target.value)}
                        className="w-full rounded-lg border border-slate-200 bg-slate-900 p-2.5 font-mono text-[11px] text-slate-100 focus:border-indigo-500 focus:outline-none"
                      />
                    </div>

                    {testError && (
                      <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">
                        {testError}
                      </div>
                    )}
                    {testResult && (
                      <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] text-emerald-800">
                        Test passed: returned {testResult.total_row_count} rows ({testResult.columns.join(", ")}).
                      </div>
                    )}

                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => void handleTest()}
                        className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100"
                      >
                        <Play className="h-3.5 w-3.5" />
                        Test SQL
                      </button>
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => void handleSave(entry.id)}
                        className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Save Changes
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                      >
                        Cancel
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
