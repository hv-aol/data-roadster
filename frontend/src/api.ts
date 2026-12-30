import type {
  ApexPerformanceResponse,
  DataFrameResponse,
  IpMonthlyMatrixResponse,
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

export function changePassword(current_password: string, new_password: string): Promise<{ status: string }> {
  return requestJson<{ status: string }>("/api/auth/change-password", {
    method: "POST",
    body: JSON.stringify({ current_password, new_password }),
  });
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
  apex_name?: string | null;
  state?: string | null;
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

export async function fetchApexPerformance(payload: {
  apex_name: string | null;
  course_type_ids: string[];
  date_from: string | null;
  date_to: string | null;
}): Promise<ApexPerformanceResponse> {
  const key = `apex_perf:${JSON.stringify(payload)}`;
  const cached = REPORT_CACHE.get(key) as ApexPerformanceResponse | undefined;
  if (cached) return cached;
  const res = await requestJson<ApexPerformanceResponse>("/api/reports/apex", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  REPORT_CACHE.set(key, res);
  return res;
}

export async function fetchIpMonthlyMatrix(payload: {
  month_from: string;
  month_to: string;
}): Promise<IpMonthlyMatrixResponse> {
  const key = `ip_monthly_matrix:${payload.month_from}:${payload.month_to}`;
  const cached = REPORT_CACHE.get(key) as IpMonthlyMatrixResponse | undefined;
  if (cached) return cached;
  const res = await requestJson<IpMonthlyMatrixResponse>("/api/reports/desk/ip-monthly-matrix", {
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
  program_id?: string;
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

export function searchTeachers(
  query: string,
  limit = 20
): Promise<import("./types").TeacherSearchResponse> {
  const trimmed = query.trim();
  return requestJson<import("./types").TeacherSearchResponse>(
    `/api/reports/teachers/search?q=${encodeURIComponent(trimmed)}&limit=${limit}`
  );
}

export function fetchTeacherDetails(
  teacherCode: string
): Promise<import("./types").TeacherDetailsResponse> {
  const trimmed = teacherCode.trim();
  const key = `teacher_details:${trimmed.toUpperCase()}`;
  const cached = REPORT_CACHE.get(key) as import("./types").TeacherDetailsResponse | undefined;
  if (cached) return Promise.resolve(cached);

  const pending = IN_FLIGHT.get(key) as Promise<import("./types").TeacherDetailsResponse> | undefined;
  if (pending) return pending;

  const req = requestJson<import("./types").TeacherDetailsResponse>(
    `/api/reports/teachers/${encodeURIComponent(trimmed)}/details`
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

export function fetchInactiveTeachers(payload: {
  course_type_ids: string[];
  employment_type?: string;
  teacher_status?: string;
  desk_id?: number | null;
  apex_name?: string | null;
  state?: string | null;
  district?: string | null;
  city?: string | null;
  date_from?: string | null;
  date_to?: string | null;
}): Promise<import("./types").TeacherInactiveResponse> {
  const normalized = {
    ...payload,
    course_type_ids: [...payload.course_type_ids].sort(),
  };
  const key = `inactive_teachers:${JSON.stringify(normalized)}`;
  const cached = REPORT_CACHE.get(key) as import("./types").TeacherInactiveResponse | undefined;
  if (cached) return Promise.resolve(cached);

  const pending = IN_FLIGHT.get(key) as Promise<import("./types").TeacherInactiveResponse> | undefined;
  if (pending) return pending;

  const req = requestJson<import("./types").TeacherInactiveResponse>("/api/reports/teachers/inactive", {
    method: "POST",
    body: JSON.stringify(normalized),
  })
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
  force_refresh?: boolean;
}): Promise<NLPQueryResponse> {
  return requestJson<NLPQueryResponse>("/api/nlp/query", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function flagSemanticCache(
  cacheId: number,
  note?: string
): Promise<{ status: string; cache_id: number; review_note?: string | null }> {
  return requestJson(`/api/nlp/cache/${cacheId}/flag`, {
    method: "POST",
    body: JSON.stringify(note ? { note } : {}),
  });
}

export function fetchSemanticCache(params?: {
  status?: string;
  search?: string;
}): Promise<{ current_schema_hash: string; entries: import("./types").SemanticCacheEntry[] }> {
  const qs = new URLSearchParams();
  if (params?.status && params.status !== "all") qs.set("status", params.status);
  if (params?.search) qs.set("search", params.search);
  const query = qs.toString();
  return requestJson(`/api/nlp/cache${query ? `?${query}` : ""}`);
}

export function updateSemanticCache(
  cacheId: number,
  payload: {
    normalized_intent?: string;
    sql_template?: string;
    answer_template?: string;
    status?: "active" | "pending_review" | "stale" | "flagged" | "invalid";
  }
): Promise<{ entry: import("./types").SemanticCacheEntry }> {
  return requestJson(`/api/nlp/cache/${cacheId}`, {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function testSemanticCacheSql(sql_template: string): Promise<import("./types").DataFrameResponse> {
  return requestJson("/api/nlp/cache/test", {
    method: "POST",
    body: JSON.stringify({ sql_template }),
  });
}

export function deleteSemanticCache(cacheId: number): Promise<{ deleted: boolean; cache_id: number }> {
  return requestJson(`/api/nlp/cache/${cacheId}`, { method: "DELETE" });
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
