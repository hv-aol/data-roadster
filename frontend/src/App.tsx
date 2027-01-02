import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BarChart2,
  BookOpen,
  Database,
  DatabaseZap,
  GraduationCap,
  KeyRound,
  LogOut,
  MapPin,
  ShieldCheck,
  Sparkles,
  Table2,
  UserCheck,
  UserX,
  Users,
} from "lucide-react";
import { changePassword, fetchMe, fetchMeta, fetchOverview, logout } from "./api";
import { AdminCacheView } from "./components/AdminCacheView";
import { ApexPerformanceView } from "./components/ApexPerformanceView";
import { CourseExplorerView } from "./components/CourseExplorerView";
import { DeskReportsView } from "./components/DeskReportsView";
import { InactiveTeachersView } from "./components/InactiveTeachersView";
import { LoginView } from "./components/LoginView";
import { NlpQueryView } from "./components/NlpQueryView";
import { OverviewView } from "./components/OverviewView";
import { ParticipantJourneyView } from "./components/ParticipantJourneyView";
import { TeacherDetailsView } from "./components/TeacherDetailsView";
import { TeacherPerformanceView } from "./components/TeacherPerformanceView";
import type { LlmConfig, MetaResponse, OverviewResponse, UserRole, UserSession } from "./types";

type TabId =
  | "overview"
  | "teachers"
  | "teacher_details"
  | "apex_performance"
  | "inactive_teachers"
  | "courses"
  | "desk_reports"
  | "participants"
  | "nlp"
  | "admin_cache";

const ROLE_RANK: Record<UserRole, number> = {
  user: 1,
  power_user: 2,
  admin: 3,
};

const ROLE_LABELS: Record<UserRole, string> = {
  admin: "Admin",
  power_user: "Power User",
  user: "User",
};

function hasMinRole(userRole: UserRole | undefined, minRole: UserRole = "user"): boolean {
  return ROLE_RANK[userRole ?? "user"] >= ROLE_RANK[minRole];
}

const NAV_ITEMS: { id: TabId; label: string; subtitle: string; icon: typeof BarChart2; minRole?: UserRole; experimental?: boolean }[] = [
  { id: "overview", label: "Overview", subtitle: "Organization KPIs", icon: BarChart2, minRole: "user" },
  { id: "teachers", label: "Course & Teacher Activity", subtitle: "By Course Location & Pax", icon: GraduationCap, minRole: "user" },
  { id: "teacher_details", label: "Teacher Details", subtitle: "Profile & TTC Journey", icon: UserCheck, minRole: "user" },
  { id: "apex_performance", label: "Teacher Performance", subtitle: "By Teacher Base Apex", icon: MapPin, minRole: "user" },
  { id: "inactive_teachers", label: "Inactive Teachers", subtitle: "Eligible · Not Taught", icon: UserX, minRole: "power_user" },
  { id: "courses", label: "Course Explorer", subtitle: "Apex, District & Desk", icon: BookOpen, minRole: "user" },
  { id: "desk_reports", label: "Desk Reports", subtitle: "Desk-Specific Matrices", icon: Table2, minRole: "user" },
  { id: "participants", label: "Participant Journey", subtitle: "Course History", icon: Users, minRole: "user" },
  { id: "nlp", label: "Ad-Hoc AI & Graphs", subtitle: "LLM + Semantic Cache", icon: Sparkles, minRole: "user", experimental: true },
  { id: "admin_cache", label: "Semantic Cache", subtitle: "Query Library & Review", icon: DatabaseZap, minRole: "user", experimental: true },
];

export function App() {
  const [user, setUser] = useState<UserSession | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [activeTab, setActiveTab] = useState<TabId>("overview");
  const [meta, setMeta] = useState<MetaResponse | null>(null);
  const [overview, setOverview] = useState<OverviewResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [apiError, setApiError] = useState<string | null>(null);
  const [showPwdModal, setShowPwdModal] = useState(false);
  const [currentPwd, setCurrentPwd] = useState("");
  const [newPwd, setNewPwd] = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [pwdLoading, setPwdLoading] = useState(false);
  const [pwdError, setPwdError] = useState<string | null>(null);
  const [pwdSuccess, setPwdSuccess] = useState<string | null>(null);
  const [llmConfig, setLlmConfig] = useState<LlmConfig>({
    endpoint: "",
    apiKey: "",
    model: "",
  });

  const loadPortalData = useCallback(() => {
    setLoading(true);
    setApiError(null);
    void fetchMeta()
      .then((metaRes) => setMeta(metaRes))
      .catch((err) => {
        setApiError((prev) => prev ?? (err instanceof Error ? err.message : "Unable to load metadata."));
      });
    void fetchOverview()
      .then((overviewRes) => setOverview(overviewRes))
      .catch((err) => {
        setApiError(err instanceof Error ? err.message : "Unable to connect to analytics API.");
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function checkSession() {
      try {
        const me = await fetchMe();
        if (!cancelled) {
          setUser(me);
          void loadPortalData();
        }
      } catch {
        if (!cancelled) setUser(null);
      } finally {
        if (!cancelled) setAuthChecked(true);
      }
    }
    void checkSession();
    return () => {
      cancelled = true;
    };
  }, [loadPortalData]);

  const handleLogout = async () => {
    await logout().catch(() => undefined);
    setUser(null);
    setMeta(null);
    setOverview(null);
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwdError(null);
    setPwdSuccess(null);
    if (newPwd.length < 6) {
      setPwdError("New password must be at least 6 characters.");
      return;
    }
    if (newPwd !== confirmPwd) {
      setPwdError("New password and confirmation do not match.");
      return;
    }
    setPwdLoading(true);
    try {
      await changePassword(currentPwd, newPwd);
      setPwdSuccess("Password updated successfully.");
      setCurrentPwd("");
      setNewPwd("");
      setConfirmPwd("");
    } catch (err) {
      setPwdError(err instanceof Error ? err.message : "Failed to update password.");
    } finally {
      setPwdLoading(false);
    }
  };

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-xs text-slate-500">
        Checking session...
      </div>
    );
  }

  if (!user) {
    return (
      <LoginView
        onSuccess={(loggedInUser) => {
          setUser(loggedInUser);
          void loadPortalData();
        }}
      />
    );
  }

  const visibleNavItems = NAV_ITEMS.filter(
    (item) =>
      hasMinRole(user.role, item.minRole) &&
      (item.id !== "desk_reports" || user.role === "admin" || user.desk_ids.includes(1))
  );
  const safeActiveTab = visibleNavItems.some((item) => item.id === activeTab) ? activeTab : "overview";
  const currentNav = visibleNavItems.find((n) => n.id === safeActiveTab) ?? visibleNavItems[0];

  return (
    <div className="min-h-screen bg-slate-50 text-slate-900 lg:flex">
      <aside className="border-b border-slate-200 bg-white lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-64 lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-r">
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-xs">
              <Activity className="h-4 w-4" />
            </div>
            <div>
              <h1 className="text-sm font-bold tracking-tight text-slate-900">Data Pulse</h1>
              <p className="text-[11px] text-slate-400">Analytics Portal</p>
            </div>
          </div>
        </div>

        <nav className="flex gap-1 overflow-x-auto p-3 lg:flex-1 lg:flex-col lg:gap-1">
          {visibleNavItems.map((item) => {
            const Icon = item.icon;
            const active = safeActiveTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setActiveTab(item.id)}
                className={`flex shrink-0 items-center gap-3 rounded-lg px-3 py-2.5 text-left transition ${
                  active
                    ? "bg-indigo-50 text-indigo-700"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
                }`}
              >
                <Icon className={`h-4 w-4 shrink-0 ${active ? "text-indigo-600" : "text-slate-400"}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <p className="text-xs font-semibold leading-none">{item.label}</p>
                    {item.experimental && (
                      <span className="rounded-full bg-amber-50 px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide text-amber-700 ring-1 ring-amber-200">
                        Experimental
                      </span>
                    )}
                  </div>
                  <p className="mt-1 hidden text-[10px] text-slate-400 lg:block">{item.subtitle}</p>
                </div>
              </button>
            );
          })}
        </nav>

        <div className="hidden space-y-3 border-t border-slate-100 p-4 lg:block">
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
                <ShieldCheck className="h-3.5 w-3.5 text-indigo-600" />
                <span>{user.user_name}</span>
                <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-medium text-indigo-700">
                  {ROLE_LABELS[user.role ?? "user"]}
                </span>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    setPwdError(null);
                    setPwdSuccess(null);
                    setShowPwdModal(true);
                  }}
                  title="Change password"
                  className="rounded p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
                >
                  <KeyRound className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => void handleLogout()}
                  title="Sign out"
                  className="rounded p-1 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
                >
                  <LogOut className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <p className="mt-1 text-[11px] text-slate-500">
              Assigned Desk IDs: <span className="font-semibold text-slate-700">{user.desk_ids.join(", ")}</span>
            </p>
          </div>

          <div className="rounded-lg bg-slate-50 p-3">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-700">
              <Database className="h-3.5 w-3.5 text-emerald-600" />
              {meta?.backend_mode === "postgres" ? "PostgreSQL (Read-Only)" : "Local DuckDB (Read-Only)"}
            </div>
            <p className="mt-1 text-[11px] leading-relaxed text-slate-500">
              {meta
                ? `${meta.desks.length} Desks · ${meta.apex_names.length} Apexes · ${meta.teachers.length} Teachers`
                : "Connecting to database..."}
            </p>
          </div>
        </div>
      </aside>

      <main className="min-w-0 flex-1">
        <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 px-6 py-4 backdrop-blur-sm">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-bold text-slate-900">{currentNav.label}</h2>
              <p className="text-xs text-slate-500">
                Organizational analytics across Desks, Teachers, Events, Participants & AI Queries
              </p>
            </div>
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-[11px] font-medium text-emerald-700 ring-1 ring-emerald-200">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              {meta?.backend_mode === "postgres" ? "PostgreSQL Read-Only" : "DuckDB Read-Only"}
            </span>
          </div>
        </header>

        <div className="mx-auto max-w-7xl p-6">
          {apiError && (
            <div className="mb-5 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
              {apiError}
            </div>
          )}

          <div className={safeActiveTab === "overview" ? "block" : "hidden"}>
            <OverviewView overview={overview} loading={loading} deskIds={user.desk_ids} desks={meta?.desks} onNavigate={setActiveTab} />
          </div>
          <div className={safeActiveTab === "teachers" ? "block" : "hidden"}>
            <TeacherPerformanceView meta={meta} isActive={safeActiveTab === "teachers"} deskIds={user.desk_ids} />
          </div>
          <div className={safeActiveTab === "teacher_details" ? "block" : "hidden"}>
            <TeacherDetailsView meta={meta} />
          </div>
          <div className={safeActiveTab === "apex_performance" ? "block" : "hidden"}>
            <ApexPerformanceView meta={meta} isActive={safeActiveTab === "apex_performance"} />
          </div>
          {hasMinRole(user.role, "power_user") && (
            <div className={safeActiveTab === "inactive_teachers" ? "block" : "hidden"}>
              <InactiveTeachersView meta={meta} />
            </div>
          )}
          <div className={safeActiveTab === "courses" ? "block" : "hidden"}>
            <CourseExplorerView meta={meta} isActive={safeActiveTab === "courses"} />
          </div>
          {(user.role === "admin" || user.desk_ids.includes(1)) && (
            <div className={safeActiveTab === "desk_reports" ? "block" : "hidden"}>
              <DeskReportsView user={user} isActive={safeActiveTab === "desk_reports"} />
            </div>
          )}
          <div className={safeActiveTab === "participants" ? "block" : "hidden"}>
            <ParticipantJourneyView meta={meta} />
          </div>
          <div className={safeActiveTab === "nlp" ? "block" : "hidden"}>
            <NlpQueryView llmConfig={llmConfig} onUpdateLlmConfig={setLlmConfig} />
          </div>
          <div className={safeActiveTab === "admin_cache" ? "block" : "hidden"}>
            <AdminCacheView isActive={safeActiveTab === "admin_cache"} isAdmin={user.role === "admin"} />
          </div>
        </div>
      </main>

      {showPwdModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4 backdrop-blur-xs">
          <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-5 shadow-xl">
            <h3 className="text-sm font-bold text-slate-900">Change Password</h3>
            <p className="mt-0.5 text-[11px] text-slate-500">Signed in as {user.user_name}</p>
            <form onSubmit={(e) => void handleChangePassword(e)} className="mt-4 space-y-3">
              <div>
                <label className="block text-[11px] font-medium text-slate-600">Current Password</label>
                <input
                  type="password"
                  required
                  value={currentPwd}
                  onChange={(e) => setCurrentPwd(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-600">New Password (min 6 chars)</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={newPwd}
                  onChange={(e) => setNewPwd(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              <div>
                <label className="block text-[11px] font-medium text-slate-600">Confirm New Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={confirmPwd}
                  onChange={(e) => setConfirmPwd(e.target.value)}
                  className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
                />
              </div>
              {pwdError && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">
                  {pwdError}
                </div>
              )}
              {pwdSuccess && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-[11px] text-emerald-700">
                  {pwdSuccess}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-1">
                <button
                  type="button"
                  onClick={() => setShowPwdModal(false)}
                  className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                >
                  Close
                </button>
                <button
                  type="submit"
                  disabled={pwdLoading}
                  className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                >
                  {pwdLoading ? "Updating..." : "Update Password"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;
