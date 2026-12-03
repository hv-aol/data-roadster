import type {
  DataFrameResponse,
  MetaResponse,
  NLPQueryResponse,
  OverviewResponse,
  ParticipantJourneyResponse,
  ParticipantSummary,
  TeacherReportResponse,
  UserSession,
} from "./types";

const REPORT_CACHE = new Map<string, unknown>();
const IN_FLIGHT = new Map<string, Promise<unknown>>();

export function clearClientCache(): void {
  REPORT_CACHE.clear();
  IN_FLIGHT.clear();
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers as Record<string, string> | undefined),
    },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

export function login(username: string, password: string): Promise<{ user: UserSession; token: string }> {
  return requestJson<{ user: UserSession; token: string }>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export function logout(): Promise<{ status: string }> {
  clearClientCache();
  return requestJson<{ status: string }>("/api/auth/logout", { method: "POST" });
}

export function fetchMe(): Promise<UserSession> {
  return requestJson<UserSession>("/api/auth/me");
}

export function fetchMeta(): Promise<MetaResponse> {
  return requestJson<MetaResponse>("/api/meta");
}

export function fetchOverview(): Promise<OverviewResponse> {
  return requestJson<OverviewResponse>("/api/overview");
}

export async function fetchTeacherReport(payload: {
  teacher_codes: string[];
  course_type_ids: string[];
  employment_type: string;
  desk_id: number | null;
  date_from: string | null;
  date_to: string | null;
}): Promise<TeacherReportResponse> {
  const key = `teachers:${JSON.stringify(payload)}`;
  const cached = REPORT_CACHE.get(key) as TeacherReportResponse | undefined;
  if (cached) return cached;
  const res = await requestJson<TeacherReportResponse>("/api/reports/teachers", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  REPORT_CACHE.set(key, res);
  return res;
}

export async function fetchCoursesReport(filters: {
  apex_name?: string;
  district?: string;
  desk_id?: string;
  course_type_ids?: string[];
  status?: string;
  date_from?: string;
  date_to?: string;
  search?: string;
}): Promise<DataFrameResponse> {
  const params = new URLSearchParams();
  Object.entries(filters).forEach(([k, v]) => {
    if (Array.isArray(v)) {
      v.forEach((item) => {
        if (item.trim()) params.append(k, item.trim());
      });
    } else if (v && v.trim()) {
      params.set(k, v.trim());
    }
  });
  const qs = params.toString();
  const key = `courses:${qs}`;
  const cached = REPORT_CACHE.get(key) as DataFrameResponse | undefined;
  if (cached) return cached;
  const res = await requestJson<DataFrameResponse>(`/api/reports/courses${qs ? `?${qs}` : ""}`);
  REPORT_CACHE.set(key, res);
  return res;
}

export function searchParticipants(q: string): Promise<{ participants: ParticipantSummary[] }> {
  const trimmed = q.trim();
  const key = `participant_search:${trimmed.toLowerCase()}`;
  const cached = REPORT_CACHE.get(key) as { participants: ParticipantSummary[] } | undefined;
  if (cached) return Promise.resolve(cached);

  const pending = IN_FLIGHT.get(key) as Promise<{ participants: ParticipantSummary[] }> | undefined;
  if (pending) return pending;

  const params = new URLSearchParams();
  if (trimmed) params.set("q", trimmed);
  const req = requestJson<{ participants: ParticipantSummary[] }>(
    `/api/reports/participants/search?${params.toString()}`
  )
    .then((res) => {
      REPORT_CACHE.set(key, res);
      return res;
    })
    .finally(() => {
      IN_FLIGHT.delete(key);
    });
  IN_FLIGHT.set(key, req);
  return req;
}

export function fetchParticipantJourney(idOrEmail: string): Promise<ParticipantJourneyResponse> {
  const trimmed = idOrEmail.trim();
  const key = `participant_journey:${trimmed.toLowerCase()}`;
  const cached = REPORT_CACHE.get(key) as ParticipantJourneyResponse | undefined;
  if (cached) return Promise.resolve(cached);

  const pending = IN_FLIGHT.get(key) as Promise<ParticipantJourneyResponse> | undefined;
  if (pending) return pending;

  const req = requestJson<ParticipantJourneyResponse>(
    `/api/reports/participants/${encodeURIComponent(trimmed)}/journey`
  )
    .then((res) => {
      REPORT_CACHE.set(key, res);
      return res;
    })
    .finally(() => {
      IN_FLIGHT.delete(key);
    });
  IN_FLIGHT.set(key, req);
  return req;
}

export function runNlpQuery(payload: {
  question: string;
  llm_endpoint?: string | null;
  llm_api_key?: string | null;
  llm_model?: string | null;
}): Promise<NLPQueryResponse> {
  return requestJson<NLPQueryResponse>("/api/nlp/query", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function downloadFullCsv(
  sqlQuery: string,
  sqlParams?: Record<string, unknown> | null
): Promise<void> {
  const res = await fetch("/api/export/csv", {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sql_query: sqlQuery, sql_params: sqlParams ?? null }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `CSV export failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "dataframe-export.csv";
  a.click();
  URL.revokeObjectURL(url);
}
