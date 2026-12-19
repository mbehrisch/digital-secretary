// Typed access to the backend. Shapes mirror backend/app/domain and app/api.

export type ItemStatus = "new" | "processing" | "proposed" | "accepted" | "rejected" | "failed";
export type ItemSource = "upload" | "folder" | "gmail";
export type DeadlineKind = "payment" | "response" | "filing" | "objection" | "other";

export type ExtractedReference = { kind: string; value: string; label: string };
export type ExtractedAmount = { label: string; amount: number; currency: string };
export type ExtractedDeadline = {
  title: string;
  due: string;
  kind: DeadlineKind;
  source_quote: string;
};

export type CoverSheet = {
  title: string;
  module: string;
  doc_type: string;
  entity: string | null;
  sender_name: string | null;
  sender_organisation: string | null;
  doc_date: string | null;
  language: string;
  summary: string;
  action_needed: string | null;
  references: ExtractedReference[];
  amounts: ExtractedAmount[];
  deadlines: ExtractedDeadline[];
  thread_id: string | null;
  new_thread_title: string | null;
  confidence: number;
  warnings: string[];
  reader?: { model: string; prompt_version: string; read_at: string; notes: string[] };
};

export type Item = {
  id: string;
  source: ItemSource;
  title: string;
  status: ItemStatus;
  received_at: string;
  thread_id: string | null;
  sender: string | null;
  proposed_module: string | null;
  proposed_thread_id: string | null;
  proposed_thread_title: string | null;
  proposed_entity_id: string | null;
  cover_sheet: Partial<CoverSheet>;
  attempts: number;
  error: string | null;
};

export type Document = {
  id: string;
  filename: string;
  mime_type: string;
  doc_type: string | null;
  sender: string | null;
  doc_date: string | null;
  item_id: string | null;
  created_at: string;
};

export type ItemView = { item: Item; documents: Document[]; cost_usd: number };
export type UploadResult = { items: ItemView[]; duplicates: string[]; refused: string[] };

export type ThreadStatus = "open" | "waiting" | "closed";
export type Thread = {
  id: string;
  title: string;
  module: string;
  entity_id: string | null;
  status: ThreadStatus;
  summary: string;
  template: string | null;
  checklist: ChecklistItem[];
  created_at: string;
};
export type ThreadSummary = {
  thread: Thread;
  items: number;
  open_deadlines: number;
  next_due: string | null;
};

export type Deadline = {
  id: string;
  title: string;
  due: string;
  thread_id: string | null;
  status: "open" | "done" | "cancelled";
  source_document_id: string | null;
};
export type Contact = { id: string; name: string; organisation: string; email: string };
export type DraftStatus = "requested" | "draft" | "approved" | "exported" | "discarded";
export type Draft = {
  id: string;
  thread_id: string;
  subject: string;
  body: string;
  recipient: string;
  instructions: string;
  status: DraftStatus;
  model: string | null;
  prompt_version: string | null;
  approved_by: string | null;
  approved_at: string | null;
  notes: string;
  error: string | null;
  created_at: string;
  updated_at: string;
};
export type ChecklistItem = { text: string; done: boolean };
export type Fact = { id: string; statement: string; source_document_id: string | null };
export type Reference = { id: string; kind: string; value: string; label: string };

export type ThreadDetail = {
  thread: Thread;
  items: Item[];
  documents: Document[];
  deadlines: Deadline[];
  drafts: Draft[];
  facts: Fact[];
  contacts: Contact[];
  references: Reference[];
};

export type DeadlineView = { deadline: Deadline; thread_title: string | null };
export type DraftLine = { draft: Draft; thread_title: string | null };
export type Today = {
  overdue: DeadlineView[];
  due_soon: DeadlineView[];
  inbox: { to_check: number; being_read: number; failed: number };
  approvals: DraftLine[];
  to_export: DraftLine[];
  month_cost_usd: number;
  monthly_budget_usd: number | null;
  last_backup: string | null;
};

export type ChatMessage = {
  id: string;
  thread_id: string;
  role: "user" | "assistant";
  text: string;
  status: "pending" | "answered" | "failed" | "done";
  model: string | null;
  error: string | null;
  created_at: string;
};

export type ReadingStats = {
  received: number;
  accepted: number;
  accepted_unchanged: number;
  rejected: number;
  failed: number;
  waiting: number;
  corrections: Record<string, number>;
  cost_usd: number;
};

export type Entity = { id: string; name: string; kind: string; calendar_rules: string[] };
export type DocType = { id: string; name: string; description: string };
export type CalendarRule = {
  id: string;
  name: string;
  title: string;
  repeat: "monthly" | "quarterly" | "yearly";
  for_kinds: string[];
  description: string;
};
export type ThreadTemplate = {
  id: string;
  name: string;
  title: string;
  checklist: string[];
  doc_types: string[];
};
export type Module = {
  id: string;
  name: string;
  description: string;
  doc_types: DocType[];
  calendar_rules: CalendarRule[];
  thread_templates: ThreadTemplate[];
};

export type AcceptRequest = {
  thread_id?: string | null;
  new_thread_title?: string | null;
  module?: string;
  entity_id?: string | null;
  deadlines: { title: string; due: string; kind: DeadlineKind }[];
  references: { kind: string; value: string; label: string }[];
  sender_name?: string | null;
  sender_organisation?: string | null;
  doc_type?: string | null;
  doc_date?: string | null;
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method, credentials: "same-origin", headers: {} };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const r = await fetch(path, init);
  if (r.status === 204) return undefined as T;
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const detail = (data as { detail?: unknown }).detail;
    const msg =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg).join("; ")
          : `HTTP ${r.status}`;
    throw new ApiError(r.status, msg);
  }
  return data as T;
}

export const api = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, body),
  put: <T>(path: string, body: unknown) => request<T>("PUT", path, body),
  del: <T>(path: string) => request<T>("DELETE", path),

  upload(files: File[], fileUnder?: string): Promise<UploadResult> {
    const form = new FormData();
    files.forEach((f) => form.append("files", f, f.name));
    if (fileUnder) form.append("file_under", fileUnder);
    return request<UploadResult>("POST", "/api/items", form);
  },
};

export const exportUrl = (draftId: string, format: "eml" | "txt") =>
  `/api/drafts/${draftId}/export?format=${format}`;

export const originalUrl = (documentId: string, download = false) =>
  `/api/documents/${documentId}/original${download ? "?download=true" : ""}`;

export type LetterHit = {
  item_id: string;
  title: string;
  received_at: string;
  status: ItemStatus;
  sender: string | null;
  summary: string | null;
  thread_id: string | null;
  thread_title: string | null;
};
export type ThreadHit = { id: string; title: string; module: string | null; status: ThreadStatus };
export type SearchResult = { letters: LetterHit[]; threads: ThreadHit[]; more: boolean };
export type PasskeyView = {
  id: string;
  label: string;
  created_at: string;
  last_used_at: string | null;
};
