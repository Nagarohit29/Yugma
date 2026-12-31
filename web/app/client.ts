export const languages = ["Match", "English", "Telugu", "Tamil", "Hindi"];
export type User = {
  first_name: string;
  last_name: string;
  email: string;
  language: string;
  theme: string;
  show_code: boolean;
  google_account: boolean;
};
export type Row = {
  label?: string;
  value: number | null;
  revenue?: number | null;
  sample_size?: number;
  ties_omitted?: number;
};
export type Part = {
  question: string;
  sql: Row[];
  python: Row[];
  sql_code: string;
  python_code: string;
  matched: boolean;
  measure: string;
  group: string;
  period?: string;
  order_status?: string;
};
export type Entry = {
  id: string;
  thread_id: string;
  question: string;
  flagged: boolean;
  result: {
    parts: Part[];
    status: string;
    explanation: string;
    choices?: string[];
    calendar?: { min: string; max: string };
    language: string;
    difference?: { sql: Row[]; python: Row[] };
  };
};
export type RecordItem = Omit<Entry, "result"> & {
  language: string;
  status: string;
  created_at: string;
};
export type Chat = {
  id: string;
  title: string;
  pinned: boolean;
  entry_id: string;
};
export type Overview = {
  chats: Chat[];
  history: RecordItem[];
  stats: {
    agreement: number | null;
    week: number;
    latency: number | null;
    flagged: number;
  };
  starters: string[];
  frontier: boolean;
};
export class ApiError extends Error {
  constructor(
    message: string,
    readonly field?: string,
    readonly retryAfter = 0,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  body?: unknown,
  method = body ? "POST" : "GET",
): Promise<T> {
  const response = await fetch("/api/" + path, {
    method,
    cache: "no-store",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (response.status === 401 && path !== "login")
    window.location.replace("/login");
  const data = await response.json().catch(() => ({}));
  if (!response.ok)
    throw new ApiError(
      data.detail || "Unable to complete the request.",
      data.field,
      response.status === 429 ? Number(response.headers.get("retry-after")) : 0,
    );
  return data;
}
