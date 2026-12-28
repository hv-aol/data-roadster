import { useState } from "react";
import { ChevronDown, ChevronRight, Cpu, Flag, History, Send, Settings2, Sparkles, X } from "lucide-react";
import { flagSemanticCache, runNlpQuery } from "../api";
import type { LlmConfig, NLPQueryResponse } from "../types";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

const SAMPLE_PROMPTS = [
  "Compare employment types across courses and attendance",
  "Show monthly registration trends by Desk",
  "Which districts have the highest registrations?",
  "Top teachers ranked by participants attended",
];

interface NlpQueryViewProps {
  llmConfig: LlmConfig;
  onUpdateLlmConfig: (next: LlmConfig) => void;
}

export function NlpQueryView({ llmConfig, onUpdateLlmConfig }: NlpQueryViewProps) {
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<string[]>([]);
  const [showConfig, setShowConfig] = useState(false);
  const [showSql, setShowSql] = useState(false);
  const [result, setResult] = useState<NLPQueryResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const executeQuestion = async (overrideQ?: string, forceRefresh = false) => {
    const q = (overrideQ ?? question).trim();
    if (q.length < 2) {
      setError("Please enter at least 2 characters for your question.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await runNlpQuery({
        question: q,
        llm_endpoint: llmConfig.endpoint.trim() || null,
        llm_api_key: llmConfig.apiKey.trim() || null,
        llm_model: llmConfig.model.trim() || null,
        force_refresh: forceRefresh,
      });
      setResult(res);
      setHistory((prev) => [q, ...prev.filter((item) => item !== q)].slice(0, 6));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to run NLP query.");
    } finally {
      setLoading(false);
    }
  };

  const handleFlagAndRegenerate = async () => {
    if (!result?.cache_id) return;
    await flagSemanticCache(result.cache_id).catch(() => undefined);
    await executeQuestion(question, true);
  };

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">
              Ad-Hoc NLP Query & Interactive Graph Studio
            </h2>
            <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 ring-1 ring-amber-200">
              Experimental
            </span>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${
                llmConfig.endpoint.trim()
                  ? "bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200"
                  : "bg-slate-100 text-slate-600"
              }`}
            >
              <Cpu className="h-3 w-3" />
              {llmConfig.endpoint.trim() ? "External LLM Endpoint" : "Semantic Cache + Server LLM"}
            </span>
          </div>

          <button
            type="button"
            onClick={() => setShowConfig((v) => !v)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            <Settings2 className="h-3.5 w-3.5" />
            Configure LLM/SLM Endpoint
          </button>
        </div>

        {showConfig && (
          <div className="mb-4 grid grid-cols-1 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 sm:grid-cols-3">
            <div>
              <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                External LLM / SLM API Endpoint
              </label>
              <input
                type="url"
                value={llmConfig.endpoint}
                onChange={(e) => onUpdateLlmConfig({ ...llmConfig, endpoint: e.target.value })}
                placeholder="https://your-slm.internal/v1/chat/completions"
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                Model Name (optional)
              </label>
              <input
                type="text"
                value={llmConfig.model}
                onChange={(e) => onUpdateLlmConfig({ ...llmConfig, model: e.target.value })}
                placeholder="e.g. qwen2.5-coder-7b"
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                Bearer API Key (optional)
              </label>
              <input
                type="password"
                value={llmConfig.apiKey}
                onChange={(e) => onUpdateLlmConfig({ ...llmConfig, apiKey: e.target.value })}
                placeholder="Leave blank to use server LLM_API_URL"
                className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void executeQuestion();
          }}
          className="flex flex-wrap gap-2"
        >
          <div className="relative min-w-[260px] flex-1">
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask any question (e.g. 'Upcoming courses in Karnataka', 'Courses taught by Ananya', 'Completion rate by desk')..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2.5 pl-3.5 pr-9 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
            {question && (
              <button
                type="button"
                aria-label="Clear question"
                onClick={() => setQuestion("")}
                className="absolute right-2.5 top-2.5 rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
          <button
            type="submit"
            disabled={loading || question.trim().length < 2}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-50"
          >
            <Send className="h-3.5 w-3.5" />
            {loading ? "Querying..." : "Run Query"}
          </button>
        </form>

        <div className="mt-3 flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-slate-400">Try asking:</span>
          {SAMPLE_PROMPTS.map((sample) => (
            <button
              key={sample}
              type="button"
              onClick={() => {
                setQuestion(sample);
                void executeQuestion(sample);
              }}
              className="rounded-md bg-slate-100 px-2 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-indigo-50 hover:text-indigo-700"
            >
              {sample}
            </button>
          ))}
        </div>

        {history.length > 1 && (
          <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-2.5">
            <span className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400">
              <History className="h-3 w-3" />
              Recent:
            </span>
            {history.map((item) => (
              <button
                key={item}
                type="button"
                onClick={() => {
                  setQuestion(item);
                  void executeQuestion(item);
                }}
                className="max-w-[240px] truncate rounded-md border border-slate-200 bg-white px-2 py-0.5 text-[11px] text-slate-600 hover:border-indigo-300 hover:text-indigo-700"
              >
                {item}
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

      {result && (
        <div className="space-y-5">
          <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-medium text-slate-800">{result.answer}</p>
              <div className="flex flex-wrap items-center gap-1.5">
                {result.confidence_score !== null && result.confidence_score !== undefined ? (
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[11px] font-medium ring-1 tabular-nums ${
                      result.confidence_score >= 0.9
                        ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                        : "bg-amber-50 text-amber-800 ring-amber-200"
                    }`}
                  >
                    {result.confidence_score >= 0.9 ? "High Confidence" : "Low Confidence"} ·{" "}
                    {(result.confidence_score * 100).toFixed(0)}%
                    {result.confidence_score < 0.9 ? " · Verify Result" : ""}
                  </span>
                ) : (
                  <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-amber-200">
                    Unqualified Confidence · Verify Result
                  </span>
                )}
                {result.retries_used !== undefined && result.retries_used > 0 && (
                  <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-700 ring-1 ring-amber-200">
                    {result.retries_used} {result.retries_used === 1 ? "retry" : "retries"}
                  </span>
                )}
                <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-medium text-indigo-700 ring-1 ring-indigo-200">
                  {result.mode === "semantic_cache"
                    ? "Semantic Cache"
                    : "External LLM"}{" "}
                  · {result.intent}
                </span>
                {result.cache_hit && result.cache_id && (
                  <button
                    type="button"
                    disabled={loading}
                    onClick={() => void handleFlagAndRegenerate()}
                    title="Flag this cached match as inaccurate and regenerate via LLM"
                    className="inline-flex items-center gap-1 rounded-full border border-amber-200 bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 hover:bg-amber-100 disabled:opacity-50"
                  >
                    <Flag className="h-3 w-3" />
                    Flag & Regenerate
                  </button>
                )}
              </div>
            </div>

            {(result.sql_query || result.explanation) && (
              <div className="mt-2">
                <button
                  type="button"
                  onClick={() => setShowSql((v) => !v)}
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-700 hover:underline"
                >
                  {showSql ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                  {showSql
                    ? "Hide query details"
                    : result.explanation
                      ? "Inspect explanation & generated SQL"
                      : "Inspect generated SQL"}
                </button>
                {showSql && (
                  <div className="mt-2 space-y-2">
                    {result.explanation && (
                      <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700">
                        <span className="font-semibold text-slate-900">What this query does: </span>
                        {result.explanation}
                      </div>
                    )}
                    {result.sql_query && (
                      <pre className="overflow-x-auto rounded-lg bg-slate-900 p-3 text-[11px] text-slate-100">
                        {result.sql_query}
                      </pre>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          <GraphStudio data={result} height={350} />
          <DataTable data={result} title="NLP Query Dataframe" />
        </div>
      )}
    </div>
  );
}
