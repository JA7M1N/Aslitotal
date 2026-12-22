"use client";

/** Admin API client. The admin JWT lives in sessionStorage, so closing the tab signs out. */

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
const TOKEN_KEY = "asli.admin.session";

export type Role = "admin" | "editor";
export type AdminSession = { token: string; email: string; role: Role };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export function getSession(): AdminSession | null {
  if (typeof window === "undefined") return null;
  const raw = window.sessionStorage.getItem(TOKEN_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as AdminSession;
  } catch {
    return null;
  }
}

export function setSession(s: AdminSession | null): void {
  if (s) window.sessionStorage.setItem(TOKEN_KEY, JSON.stringify(s));
  else window.sessionStorage.removeItem(TOKEN_KEY);
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const session = getSession();
  const headers: Record<string, string> = { Accept: "application/json" };
  if (init.body !== undefined) headers["Content-Type"] = "application/json";
  if (session) headers.Authorization = `Bearer ${session.token}`;
  const res = await fetch(`${API_BASE}/v1${path}`, {
    method: init.method ?? (init.body !== undefined ? "POST" : "GET"),
    headers,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
  });
  const text = await res.text();
  const data: unknown = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const err = (data as { error?: { code?: string; message?: string } } | null)?.error;
    if (res.status === 401 && path !== "/admin/auth/login") setSession(null);
    throw new ApiError(res.status, err?.code ?? "http_error", err?.message ?? res.statusText);
  }
  return data as T;
}

export function rupees(paise: number | null | undefined): string {
  if (paise === null || paise === undefined) return "–";
  const r = paise / 100;
  return `₹${Number.isInteger(r) ? r.toLocaleString("en-IN") : r.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

// --- response types (mirrors the FastAPI models) ---------------------------------------------

export type RuleSet = {
  id: string;
  platform_id: string;
  version: string;
  scope_city: string;
  scope_pincodes: string[];
  status: "draft" | "active" | "retired";
  effective_from: string;
  effective_to: string | null;
  author: string;
  source_note: string | null;
};
export type RuleSetDetail = RuleSet & { config: Record<string, unknown> };

export type FeeLine = {
  fee_id: string;
  label: string;
  category: string;
  min: number;
  expected: number;
  max: number;
  reason: string;
  assumed: boolean;
};
export type SimSide = {
  rule_set_id: string;
  version: string;
  status: string;
  lines: FeeLine[];
  total_min: number;
  total_expected: number;
  total_max: number;
  meets_min_order: boolean;
  min_order_paise: number;
  threshold_gap_paise: number | null;
};
export type Simulation = { candidate: SimSide; active: SimSide | null };

export type DriftAlert = {
  id: string;
  platform_id: string;
  city: string;
  fee_type: string;
  sample_count: number;
  outside_count: number;
  example_ids: string[];
  rule_set_version: string | null;
  created_at: string;
};
export type DriftDetail = Omit<DriftAlert, "example_ids" | "created_at"> & {
  observations: {
    id: string;
    pincode: string;
    amount_paise: number;
    cart_subtotal_paise: number | null;
    observed_local_time: string | null;
    condition_tags: string[];
    observed_at: string;
  }[];
  suggested_amount_paise: number | null;
  suggested_draft: Record<string, unknown> | null;
};

export type Kpi = { value: number | null; n: number; target?: number };
export type Kpis = Record<string, Kpi | number | null | string>;

export type SourceFlags = {
  adapter_id: string;
  tos_reviewed: boolean;
  legal_opinion_ref: string | null;
  max_rps: number;
  allowed_uses: string[];
  enabled: boolean;
  updated_by: string;
  updated_at: string;
};

export type MatchReviewItem = {
  listing_id: string;
  platform_id: string;
  platform_title: string;
  pack_desc: string | null;
  match_score: number | null;
  proposed: {
    id: string;
    brand: string;
    name: string;
    variant: string | null;
    net_qty: number;
    unit: string;
    pack_count: number;
  } | null;
};
export type ParseReviewItem = {
  verification_id: string;
  platform_id: string | null;
  pincode: string | null;
  parse_confidence: number | null;
  lines: string[];
  parsed: Record<string, unknown> | null;
  created_at: string;
};
