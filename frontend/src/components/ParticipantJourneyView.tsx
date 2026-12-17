import { useState } from "react";
import { CheckCircle2, CreditCard, Mail, MapPin, Search, User } from "lucide-react";
import { fetchParticipantJourney, searchParticipants } from "../api";
import type { MetaResponse, ParticipantJourneyResponse, ParticipantSummary } from "../types";
import { DataTable } from "./DataTable";
import { GraphStudio } from "./GraphStudio";

interface ParticipantJourneyViewProps {
  meta: MetaResponse | null;
}

export function ParticipantJourneyView({ meta }: ParticipantJourneyViewProps) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<ParticipantSummary[]>([]);
  const [journeyData, setJourneyData] = useState<ParticipantJourneyResponse | null>(null);
  const [loadingSearch, setLoadingSearch] = useState(false);
  const [loadingJourney, setLoadingJourney] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadJourney = async (idOrEmail: string) => {
    setLoadingJourney(true);
    setError(null);
    try {
      const res = await fetchParticipantJourney(idOrEmail);
      setJourneyData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load participant journey.");
    } finally {
      setLoadingJourney(false);
    }
  };

  const handleSearch = async (searchTerm?: string) => {
    const term = (searchTerm ?? query).trim();
    if (/^[\d\s+\-]+$/.test(term)) {
      const digits = term.replace(/\D/g, "");
      if (digits.length !== 10 || term.startsWith("+")) {
        setError("Please enter a 10-digit phone number (without +91 country code).");
        return;
      }
    } else if (term.length < 2) {
      setError("Enter at least 2 characters (name, email, or 10-digit phone) to search participants.");
      return;
    }
    setLoadingSearch(true);
    setError(null);
    try {
      const res = await searchParticipants(term);
      setResults(res.participants);
      if (res.participants.length > 0 && !journeyData) {
        void loadJourney(res.participants[0].global_contact_id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Participant search failed.");
    } finally {
      setLoadingSearch(false);
    }
  };

  const quickSamples = meta?.sample_participants.slice(0, 6) ?? [];

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
        <div className="mb-3 flex items-center gap-2">
          <User className="h-4 w-4 text-indigo-600" />
          <h2 className="text-sm font-semibold text-slate-900">
            Participant Lookup & Course Journey
          </h2>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSearch();
          }}
          className="flex flex-wrap gap-2"
        >
          <div className="relative min-w-[240px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search by name, email, or 10-digit phone (without +91)..."
              className="w-full rounded-lg border border-slate-200 bg-slate-50 py-2 pl-9 pr-3 text-xs text-slate-900 focus:border-indigo-500 focus:bg-white focus:outline-none"
            />
          </div>
          <button
            type="submit"
            disabled={loadingSearch}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-indigo-700 disabled:opacity-60"
          >
            {loadingSearch ? "Searching..." : "Search"}
          </button>
        </form>

        {quickSamples.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
            <span className="text-[11px] font-medium text-slate-400">Sample participants:</span>
            {quickSamples.map((p) => (
              <button
                key={p.global_contact_id}
                type="button"
                onClick={() => void loadJourney(p.global_contact_id)}
                className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
                  journeyData?.profile.global_contact_id === p.global_contact_id
                    ? "bg-indigo-100 text-indigo-800 ring-1 ring-indigo-300"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {p.participant_name} ({p.participant_email})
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

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <div className="rounded-xl border border-slate-200 bg-white p-3 shadow-xs lg:col-span-4">
          <div className="mb-2 flex items-center justify-between px-1">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
              Matching Participants
            </h3>
            <span className="text-xs text-slate-400 tabular-nums">{results.length}</span>
          </div>
          <div className="max-h-[480px] space-y-1.5 overflow-y-auto pr-1">
            {results.map((p) => {
              const selected = journeyData?.profile.global_contact_id === p.global_contact_id;
              return (
                <button
                  key={p.global_contact_id}
                  type="button"
                  disabled={loadingJourney}
                  onClick={() => void loadJourney(p.global_contact_id)}
                  className={`w-full rounded-lg border p-2.5 text-left transition disabled:cursor-wait disabled:opacity-70 ${
                    selected
                      ? "border-indigo-300 bg-indigo-50/70"
                      : "border-slate-100 bg-slate-50/60 hover:border-slate-200 hover:bg-slate-100/70"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate text-xs font-semibold text-slate-900">
                      {p.participant_name}
                    </span>
                    <span className="shrink-0 rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold text-indigo-700 ring-1 ring-indigo-200 tabular-nums">
                      {p.total_courses ?? 0} courses
                    </span>
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-slate-500">{p.participant_email}</p>
                  <p className="mt-1 text-[10px] text-slate-400">
                    {p.participant_age ? `Age ${p.participant_age} · ` : ""}
                    {p.participant_district ?? "—"}
                  </p>
                </button>
              );
            })}
          </div>
        </div>

        <div className="space-y-5 lg:col-span-8">
          {loadingJourney ? (
            <div className="flex h-64 items-center justify-center rounded-xl border border-slate-200 bg-white text-xs font-medium text-slate-500">
              Loading participant journey...
            </div>
          ) : journeyData ? (
            <>
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-xs">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <h3 className="text-base font-bold text-slate-900">
                        {journeyData.profile.participant_name}
                      </h3>
                      <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                        {journeyData.profile.global_contact_id}
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1">
                        <Mail className="h-3.5 w-3.5" />
                        {journeyData.profile.participant_email}
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <MapPin className="h-3.5 w-3.5" />
                        {journeyData.profile.participant_district ?? "—"},{" "}
                        {journeyData.profile.participant_state ?? ""}
                      </span>
                      {journeyData.profile.participant_occupation && (
                        <span>{journeyData.profile.participant_occupation}</span>
                      )}
                    </div>
                  </div>

                  {journeyData.journey.summary && (
                    <div className="flex gap-4 rounded-lg bg-slate-50 px-3.5 py-2">
                      <div>
                        <p className="text-[10px] font-semibold uppercase text-slate-400">Courses</p>
                        <p className="text-sm font-bold text-slate-900 tabular-nums">
                          {journeyData.journey.summary.total_courses}
                        </p>
                      </div>
                      <div>
                        <p className="text-[10px] font-semibold uppercase text-slate-400">Attended</p>
                        <p className="text-sm font-bold text-emerald-700 tabular-nums">
                          {journeyData.journey.summary.attended_courses}
                        </p>
                      </div>
                      <div>
                        <p className="text-[10px] font-semibold uppercase text-slate-400">Paid</p>
                        <p className="text-sm font-bold text-indigo-700 tabular-nums">
                          {journeyData.journey.summary.paid_transactions}
                        </p>
                      </div>
                    </div>
                  )}
                </div>

                <div className="mt-5 border-t border-slate-100 pt-4">
                  <h4 className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Chronological Course Journey
                  </h4>
                  <div className="relative space-y-3 pl-5 before:absolute before:bottom-2 before:left-1.5 before:top-2 before:w-0.5 before:bg-indigo-100">
                    {journeyData.journey.rows.map((step, idx) => (
                      <div
                        key={String(step.global_participant_id ?? idx)}
                        className="relative rounded-lg border border-slate-100 bg-slate-50/70 p-3"
                      >
                        <span className="absolute -left-[19px] top-4 flex h-3 w-3 items-center justify-center rounded-full bg-indigo-600 ring-4 ring-white" />
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <p className="text-xs font-semibold text-slate-900">
                              {String(step.course_event_name ?? step.program_id)}
                            </p>
                            <p className="text-[11px] text-slate-500">
                              {String(step.course_type ?? "")} · {String(step.event_district ?? "")},{" "}
                              {String(step.apex_name ?? "")}
                            </p>
                          </div>
                          <div className="flex items-center gap-2">
                            <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 ring-1 ring-slate-200">
                              <CheckCircle2 className="h-3 w-3 text-emerald-600" />
                              {String(step.participant_status ?? "Registered")}
                            </span>
                            <span className="text-[11px] font-medium text-slate-500 tabular-nums">
                              {String(step.course_event_start_date ?? step.registration_date)}
                            </span>
                          </div>
                        </div>
                        <div className="mt-2 flex flex-wrap items-center gap-4 text-[11px] text-slate-500">
                          <span>Program: {String(step.program_id ?? "—")}</span>
                          <span>Registered: {String(step.registration_date ?? "—")}</span>
                          <span className="inline-flex items-center gap-1">
                            <CreditCard className="h-3 w-3" />
                            Payment: {String(step.transaction_status ?? "NA")}
                          </span>
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              <GraphStudio data={journeyData.journey} height={270} />
              <DataTable data={journeyData.journey} title="Course Journey Dataframe" />
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
