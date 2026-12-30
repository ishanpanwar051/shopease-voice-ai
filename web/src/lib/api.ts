export interface UserProfile {
  user_id?: string;
  username: string;
  email: string;
  full_name: string;
  role: string;
  permissions?: string[];
  email_verified?: boolean;
  mfa_enabled?: boolean;
  session_id?: string;
  tenant_id: string;
  tenant_name: string;
  plan?: string;
}

export interface TokenResponse extends UserProfile {
  access_token?: string;
  token_type?: string;
  mfa_required?: boolean;
  mfa_challenge_token?: string;
  dev_verification_token?: string;
}

export interface AnalyticsSummary {
  tenant_name: string;
  voice_mode?: "live" | "demo";
  total_calls: number;
  inbound_calls: number;
  outbound_calls: number;
  successful_calls: number;
  answered_calls: number;
  missed_calls: number;
  average_duration_seconds: number;
  ai_resolution_rate: number;
  human_handoff_count: number;
  human_escalation_rate: number;
  customer_satisfaction: number | null;
  pending_refunds: number;
  total_customers: number;
  total_orders: number;
  total_tickets: number;
  status_breakdown: { name: string; value: number }[];
  language_breakdown: { name: string; value: number }[];
  daily_volume: { date: string; inbound: number; outbound: number; total: number }[];
  recent_activity: {
    call_sid: string;
    direction: string;
    status: string;
    summary: string;
    started_at: string | null;
  }[];
}

export function getCsrfToken(): string {
  if (typeof document === "undefined") return "";
  const match = document.cookie.match(/(?:^|;\s*)shopease_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

let _refreshInFlight: Promise<boolean> | null = null;

async function tryRefreshSession(): Promise<boolean> {
  if (_refreshInFlight) {
    return _refreshInFlight;
  }
  _refreshInFlight = (async () => {
    try {
      const csrf = getCsrfToken();
      const res = await fetch("/auth/refresh", {
        method: "POST",
        credentials: "include",
        headers: csrf ? { "X-CSRF-Token": csrf } : {},
      });
      return res.ok;
    } catch {
      return false;
    } finally {
      _refreshInFlight = null;
    }
  })();
  return _refreshInFlight;
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  _retried = false
): Promise<T> {
  const method = (options.method || "GET").toUpperCase();
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(isFormData ? {} : { "Content-Type": "application/json" }),
    ...(options.headers as Record<string, string> | undefined),
  };

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers["X-CSRF-Token"] = csrf;
    }
  }

  const res = await fetch(path, {
    ...options,
    credentials: "include",
    headers,
  });

  if (res.status === 401 && !_retried && !path.startsWith("/auth/login") && !path.startsWith("/auth/refresh")) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      return apiRequest<T>(path, options, true);
    }
    throw new Error("Your session has expired. Please sign in again.");
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d: { msg?: string }) => d.msg || JSON.stringify(d)).join(", ")
      : data.detail;
    if (res.status >= 500) {
      throw new Error(detail || "We couldn't connect to this service. Please try again.");
    }
    throw new Error(
      detail ||
        (res.status === 401
          ? "Your session has expired. Please sign in again."
          : res.status === 403
          ? "You don't have permission to perform this action."
          : "Unable to complete that request. Please try again.")
    );
  }
  return data as T;
}

export async function loginWorkspace(username: string, password: string): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ username, password }),
  });
}

export async function verifyMfaLogin(code: string, challengeToken: string): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/mfa/verify", {
    method: "POST",
    body: JSON.stringify({ code, challenge_token: challengeToken }),
  });
}

export async function signupWorkspace(payload: {
  business_name: string;
  full_name: string;
  email: string;
  username: string;
  password: string;
}): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/auth/signup", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function logoutWorkspace(): Promise<void> {
  await apiRequest("/auth/logout", { method: "POST" }).catch(() => {});
}

export async function logoutAllDevices(): Promise<void> {
  await apiRequest("/auth/logout-all", { method: "POST" });
}
