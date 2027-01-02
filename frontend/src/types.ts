export type ChartType = "bar" | "line" | "area" | "pie" | "scatter";

export interface ChartSuggestion {
  chart_type: ChartType;
  x_key: string;
  y_keys: string[];
  group_by?: string | null;
  title: string;
}

export type ColumnKind = "number" | "date" | "string" | "boolean";

export interface DataFrameResponse {
  columns: string[];
  column_types: Record<string, ColumnKind>;
  rows: Record<string, string | number | boolean | null>[];
  row_count: number;
  total_row_count?: number;
  truncated?: boolean;
  sql_query?: string | null;
  sql_params?: Record<string, unknown> | null;
  suggested_chart?: ChartSuggestion | null;
  summary?: Record<string, string | number | null> | null;
}

export interface NLPQueryResponse extends DataFrameResponse {
  answer: string;
  explanation?: string | null;
  mode: "external_llm" | "semantic_cache";
  intent: string;
  confidence_score?: number | null;
  cache_hit?: boolean;
  cache_id?: number | null;
  retries_used?: number;
}

export interface SemanticCacheEntry {
  id: number;
  normalized_intent: string;
  sample_question: string;
  sql_template: string;
  params: Record<string, unknown>;
  intent_label: string;
  answer_template?: string | null;
  explanation?: string | null;
  schema_hash: string;
  status: "active" | "pending_review" | "stale" | "flagged" | "invalid";
  hit_count: number;
  last_confidence?: number | null;
  created_by: string;
  review_note?: string | null;
  flagged_by?: string | null;
  created_at: string;
  updated_at: string;
}

export type UserRole = "admin" | "power_user" | "user";

export interface UserSession {
  user_name: string;
  desk_ids: number[];
  role: UserRole;
}

export interface DeskMeta {
  desk_id: number;
  desk_name: string;
}

export interface CourseOption {
  course_type_id: string;
  course_name: string;
  course_label: string;
  desk_id: number;
}

export interface TeacherReportResponse {
  summary_by_course_type: DataFrameResponse;
  summary_by_teacher?: DataFrameResponse;
  events: DataFrameResponse;
  merged_events?: DataFrameResponse;
  summary: Record<string, string | number | null>;
}

export interface ApexPerformanceResponse {
  teachers: DataFrameResponse;
  summary: Record<string, string | number | null>;
}

export interface IpMonthlyMatrixMonth {
  key: string;
  label: string;
}

export interface IpMonthlyMatrixCell {
  general_courses: number;
  general_pax: number;
  vacation_courses: number;
  vacation_pax: number;
  combined_courses: number;
  combined_pax: number;
  ip2_courses: number;
  ip2_pax: number;
}

export interface IpMonthlyMatrixRow {
  apex_name: string;
  zone: string;
  by_month: Record<string, IpMonthlyMatrixCell>;
  total_courses: number;
  total_pax: number;
  total_ip2_courses: number;
  total_ip2_pax: number;
}

export interface IpMonthlyMatrixResponse {
  months: IpMonthlyMatrixMonth[];
  rows: IpMonthlyMatrixRow[];
  grand_total: IpMonthlyMatrixRow;
  sql_query: string;
}

export interface TeacherDetailsResponse {
  personal_details: DataFrameResponse;
  ttc_journey: DataFrameResponse;
}

export interface TeacherSearchItem {
  teacher_code: string;
  teacher_name: string;
  teacher_apex?: string | null;
  teacher_state?: string | null;
  employment_type?: string | null;
  teacher_status?: string | null;
}

export interface TeacherSearchResponse {
  items: TeacherSearchItem[];
}

export interface TeacherInactiveResponse {
  summary_by_course_type: DataFrameResponse;
  teachers: DataFrameResponse;
  summary: Record<string, string | number | null>;
}

export interface TeacherMeta {
  teacher_code: string;
  teacher_name: string;
  employment_type: string;
}

export interface ParticipantSummary {
  global_contact_id: string;
  participant_name: string;
  participant_email: string;
  participant_district?: string;
  participant_state?: string;
  participant_age?: number | null;
  participant_gender?: string | null;
  participant_occupation?: string | null;
  total_courses?: number;
  first_course_date?: string | null;
  latest_course_date?: string | null;
}

export interface MetaResponse {
  backend_mode: "postgres" | "duckdb";
  read_only: boolean;
  user: UserSession;
  active_desk_ids: number[];
  desks: DeskMeta[];
  apex_names: string[];
  districts: string[];
  courses: CourseOption[];
  deleted_course_ids?: string[];
  statuses: string[];
  employment_types: string[];
  teachers: TeacherMeta[];
  sample_participants: ParticipantSummary[];
  schema: string;
}

export interface OverviewResponse {
  kpis: {
    ip_general_courses: number;
    ip_general_participants: number;
    ip_vacation_courses: number;
    ip_vacation_participants: number;
    ip_combined_courses: number;
    ip_combined_participants: number;
    hp_courses: number;
    hp_participants: number;
    desk_27_courses?: number;
    desk_27_participants?: number;
  };
  desk_breakdown: DataFrameResponse;
  apex_distribution: DataFrameResponse;
}

export interface ParticipantJourneyResponse {
  profile: ParticipantSummary;
  journey: DataFrameResponse;
}

export interface LlmConfig {
  endpoint: string;
  apiKey: string;
  model: string;
}
