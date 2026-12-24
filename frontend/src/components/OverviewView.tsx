import { BookOpen, Users } from "lucide-react";
import type { DeskMeta, OverviewResponse } from "../types";
import { GraphStudio } from "./GraphStudio";

interface OverviewViewProps {
  overview: OverviewResponse | null;
  loading: boolean;
  deskIds: number[];
  desks?: DeskMeta[];
  onNavigate: (tab: "teachers" | "courses" | "participants" | "nlp") => void;
}

export function OverviewView({ overview, loading, deskIds, desks, onNavigate }: OverviewViewProps) {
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
  const hasIp = deskIds.includes(1);
  const hasHp = deskIds.includes(22);
  const hasDesk27 = deskIds.includes(27);
  const desk27Name = desks?.find((d) => d.desk_id === 27)?.desk_name ?? "Desk 27";

  type CardItem = {
    label: string;
    value: number;
    sub: string;
    icon: typeof BookOpen;
    color: string;
    target: "courses" | "participants";
  };

  const cards: CardItem[] = [];

  if (hasIp && hasHp) {
    cards.push(
      {
        label: "IP (General + Vacation) · Courses",
        value: Number(kpis.ip_combined_courses ?? 0),
        sub: "Child & Teen Desk · Last 3 months",
        icon: BookOpen,
        color: "text-indigo-600 bg-indigo-50",
        target: "courses",
      },
      {
        label: "IP (General + Vacation) · Participants",
        value: Number(kpis.ip_combined_participants ?? 0),
        sub: "Child & Teen Desk · Last 3 months",
        icon: Users,
        color: "text-emerald-600 bg-emerald-50",
        target: "participants",
      },
      {
        label: "HP (All Courses) · Courses",
        value: Number(kpis.hp_courses ?? 0),
        sub: "HP Desk · Last 3 months",
        icon: BookOpen,
        color: "text-amber-600 bg-amber-50",
        target: "courses",
      },
      {
        label: "HP (All Courses) · Participants",
        value: Number(kpis.hp_participants ?? 0),
        sub: "HP Desk · Last 3 months",
        icon: Users,
        color: "text-violet-600 bg-violet-50",
        target: "participants",
      },
    );
  } else if (hasIp) {
    cards.push(
      {
        label: "IP General · Courses",
        value: Number(kpis.ip_general_courses ?? 0),
        sub: "Child & Teen Desk · Last 3 months",
        icon: BookOpen,
        color: "text-indigo-600 bg-indigo-50",
        target: "courses",
      },
      {
        label: "IP General · Participants",
        value: Number(kpis.ip_general_participants ?? 0),
        sub: "Child & Teen Desk · Last 3 months",
        icon: Users,
        color: "text-emerald-600 bg-emerald-50",
        target: "participants",
      },
      {
        label: "IP Vacation · Courses",
        value: Number(kpis.ip_vacation_courses ?? 0),
        sub: "Child & Teen Desk · Last 3 months",
        icon: BookOpen,
        color: "text-amber-600 bg-amber-50",
        target: "courses",
      },
      {
        label: "IP Vacation · Participants",
        value: Number(kpis.ip_vacation_participants ?? 0),
        sub: "Child & Teen Desk · Last 3 months",
        icon: Users,
        color: "text-violet-600 bg-violet-50",
        target: "participants",
      },
    );
  } else if (hasHp) {
    cards.push(
      {
        label: "HP (All Courses) · Courses",
        value: Number(kpis.hp_courses ?? 0),
        sub: "HP Desk · Last 3 months",
        icon: BookOpen,
        color: "text-indigo-600 bg-indigo-50",
        target: "courses",
      },
      {
        label: "HP (All Courses) · Participants",
        value: Number(kpis.hp_participants ?? 0),
        sub: "HP Desk · Last 3 months",
        icon: Users,
        color: "text-emerald-600 bg-emerald-50",
        target: "participants",
      },
    );
  }

  if (hasDesk27) {
    cards.push(
      {
        label: `${desk27Name} (All Courses) · Courses`,
        value: Number(kpis.desk_27_courses ?? 0),
        sub: `${desk27Name} · Last 3 months`,
        icon: BookOpen,
        color: "text-indigo-600 bg-indigo-50",
        target: "courses",
      },
      {
        label: `${desk27Name} (All Courses) · Participants`,
        value: Number(kpis.desk_27_participants ?? 0),
        sub: `${desk27Name} · Last 3 months`,
        icon: Users,
        color: "text-emerald-600 bg-emerald-50",
        target: "participants",
      },
    );
  }

  return (
    <div className="space-y-6">
      <div className={`grid grid-cols-1 gap-4 sm:grid-cols-2 ${cards.length >= 4 ? "xl:grid-cols-4" : ""}`}>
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
                    {card.value.toLocaleString()}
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
    </div>
  );
}
