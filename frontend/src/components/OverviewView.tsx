import { BookOpen, GraduationCap, Repeat, Users } from "lucide-react";
import type { OverviewResponse } from "../types";
import { GraphStudio } from "./GraphStudio";

interface OverviewViewProps {
  overview: OverviewResponse | null;
  loading: boolean;
  onNavigate: (tab: "teachers" | "courses" | "participants" | "nlp") => void;
}

export function OverviewView({ overview, loading, onNavigate }: OverviewViewProps) {
  if (loading || !overview) {
    return (
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-28 animate-pulse rounded-xl border border-slate-200 bg-white" />
        ))}
      </div>
    );
  }

  const { kpis } = overview;

  const cards = [
    {
      label: "Total Events",
      value: kpis.total_events,
      sub: `${kpis.ongoing_events} ongoing · ${kpis.upcoming_events} upcoming`,
      icon: BookOpen,
      color: "text-indigo-600 bg-indigo-50",
      target: "courses" as const,
    },
    {
      label: "Active Teachers",
      value: kpis.total_teachers,
      sub: `${kpis.part_time_or_volunteer_teachers} volunteer/part-time · ${kpis.full_time_teachers} full-time`,
      icon: GraduationCap,
      color: "text-emerald-600 bg-emerald-50",
      target: "teachers" as const,
    },
    {
      label: "Total Registrations",
      value: kpis.total_registrations,
      sub: `${kpis.total_new_participants} new participants`,
      icon: Users,
      color: "text-amber-600 bg-amber-50",
      target: "participants" as const,
    },
    {
      label: "Repeat Participants",
      value: kpis.total_repeat_participants,
      sub: "Explore with Ad-Hoc NLP",
      icon: Repeat,
      color: "text-violet-600 bg-violet-50",
      target: "nlp" as const,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <button
              key={card.label}
              type="button"
              onClick={() => onNavigate(card.target)}
              className="group rounded-xl border border-slate-200 bg-white p-4 text-left shadow-xs transition hover:border-indigo-300 hover:shadow-md"
            >
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-slate-500">{card.label}</p>
                  <p className="mt-1.5 text-2xl font-bold tracking-tight text-slate-900 tabular-nums">
                    {card.value}
                  </p>
                </div>
                <div className={`rounded-lg p-2 ${card.color}`}>
                  <Icon className="h-4 w-4" />
                </div>
              </div>
              <p className="mt-2 text-xs text-slate-500 group-hover:text-indigo-600">{card.sub} →</p>
            </button>
          );
        })}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <GraphStudio data={overview.desk_breakdown} height={310} compact />
        <GraphStudio data={overview.apex_distribution} height={310} compact />
      </div>

      <GraphStudio data={overview.monthly_trend} height={330} />
    </div>
  );
}
