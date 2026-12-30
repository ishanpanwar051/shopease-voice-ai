/** Shared human-readable formatting helpers for merchant-facing screens. */

const STATUS_LABELS: Record<string, string> = {
  in_progress: "In Progress",
  in_transit: "In Transit",
  out_for_delivery: "Out for Delivery",
  pending_approval: "Needs Manager Approval",
  pending_review: "Needs Review",
  waiting_customer: "Waiting on Customer",
  "no-answer": "No Answer",
  completed: "Completed",
  transferred: "Transferred to Team",
  delivered: "Delivered",
  processing: "Processing",
  cancelled: "Cancelled",
  canceled: "Cancelled",
  refunded: "Refunded",
  approved: "Approved",
  rejected: "Rejected",
  processed: "Processed",
  open: "Open",
  resolved: "Resolved",
  closed: "Closed",
  queued: "Scheduled",
  busy: "Line Busy",
  failed: "Could Not Connect",
  inbound: "Incoming",
  outbound: "Outgoing",
  active: "Active",
  suspended: "Paused",
  starter: "Starter",
  growth: "Growth",
  enterprise: "Enterprise",
};

const ROLE_LABELS: Record<string, string> = {
  super_admin: "Platform Admin",
  business_owner: "Business Owner",
  owner: "Business Owner",
  org_admin: "Store Administrator",
  admin: "Store Administrator",
  manager: "Manager",
  supervisor: "Manager",
  support_agent: "Support Agent",
  agent: "Support Agent",
  analyst: "Analytics Viewer",
  read_only: "Read-Only Viewer",
};

const LANGUAGE_LABELS: Record<string, string> = {
  "en-IN": "English (India)",
  "hi-IN": "Hindi / Hinglish",
  "en-US": "English",
  en: "English",
  hi: "Hindi / Hinglish",
};

const SPECIALIST_LABELS: Record<string, string> = {
  supervisor: "Virtual Receptionist",
  order_management: "Order Specialist",
  delivery_agent: "Delivery Specialist",
  refund_agent: "Returns Specialist",
  product_info: "Product Specialist",
  customer_support: "Support Specialist",
  human_handoff: "Team Escalation",
  stt_guard: "Voice Check",
};

const INTENT_LABELS: Record<string, string> = {
  order_management: "Order Support",
  delivery_tracking: "Delivery & Tracking",
  refund: "Return or Refund",
  product_info: "Product Question",
  customer_support: "General Help",
  human_handoff: "Speak with Team",
};

const CATEGORY_LABELS: Record<string, string> = {
  delivery_delay: "Delivery Delay",
  delivery: "Delivery Request",
  returns_refunds: "Returns & Refunds",
  refund: "Return or Refund",
  product_issue: "Product Quality",
  general: "General Support",
  order_management: "Order Questions",
  delivery_tracking: "Package Tracking",
  product_info: "Product Questions",
  customer_support: "Policy & Store Help",
  human_handoff: "Team Transfers",
  policy: "Store Policy",
  shipping: "Shipping Rules",
  warranty: "Warranty",
  manual: "Product Guide",
  faq: "FAQ",
};

const AUDIT_ACTION_LABELS: Record<string, string> = {
  "tenant.signup": "Created store workspace",
  "workspace.updated": "Updated business profile",
  "knowledge.uploaded": "Added policy document",
  "order.rescheduled": "Updated delivery schedule",
  "order.cancelled": "Cancelled order",
  "order.created": "Created customer order",
  "shipment.expedited": "Upgraded to express shipping",
  "refund.reviewed": "Reviewed refund request",
  "return.created": "Submitted return request",
  "team.invited": "Added team member",
  "team.updated": "Updated team availability",
  "agent_config.updated": "Updated phone assistant settings",
  "voice.livekit_token_requested": "Opened browser voice session",
};

function titleCaseFallback(raw: string): string {
  return raw
    .replace(/[._-]+/g, " ")
    .trim()
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export function formatStatusLabel(value: string): string {
  const key = (value || "").trim().toLowerCase();
  return STATUS_LABELS[key] || titleCaseFallback(value || "Unknown");
}

export function formatRoleLabel(role: string): string {
  const key = (role || "").trim().toLowerCase();
  return ROLE_LABELS[key] || titleCaseFallback(role || "Member");
}

export function formatLanguageLabel(lang: string): string {
  const trimmed = (lang || "").trim();
  return LANGUAGE_LABELS[trimmed] || trimmed || "English";
}

export function formatSpecialistLabel(agent: string): string {
  const key = (agent || "").trim().toLowerCase();
  return SPECIALIST_LABELS[key] || titleCaseFallback(agent || "Assistant");
}

export function formatIntentLabel(intent: string): string {
  const key = (intent || "").trim().toLowerCase();
  return INTENT_LABELS[key] || titleCaseFallback(intent || "General Help");
}

export function formatCategoryLabel(category: string): string {
  const key = (category || "").trim().toLowerCase();
  return CATEGORY_LABELS[key] || titleCaseFallback(category || "General");
}

export function formatLoginReason(reason: string): string {
  const key = (reason || "").trim().toLowerCase();
  if (!key || key === "ok" || key === "success" || key === "password_ok") return "Signed in";
  if (key === "bad_password") return "Incorrect password";
  if (key === "locked") return "Temporarily locked";
  if (key === "mfa_required") return "Two-step check requested";
  return titleCaseFallback(reason);
}

const RESOURCE_TYPE_LABELS: Record<string, string> = {
  livekit_room: "Voice Session",
  tenant: "Workspace",
  agent_config: "Phone Assistant",
  knowledge_document: "Policy Document",
  team_member: "Team Member",
  refund: "Refund Request",
  return_request: "Return Request",
  order: "Order",
  shipment: "Shipment",
  ticket: "Support Ticket",
  call: "Call",
};

export function formatAuditEvent(
  action: string,
  resourceType: string,
  resourceId: string
): { label: string; target: string } {
  const lower = (action || "").trim().toLowerCase();
  let label = AUDIT_ACTION_LABELS[lower];
  if (!label) {
    if (lower.startsWith("campaign.")) {
      label = `Scheduled ${formatCategoryLabel(lower.slice(9))} call`;
    } else {
      label = titleCaseFallback(action || "Activity");
    }
  }
  const typeKey = (resourceType || "record").trim().toLowerCase();
  const cleanType = RESOURCE_TYPE_LABELS[typeKey] || titleCaseFallback(resourceType || "record");
  const isUuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(resourceId || "");
  const displayId = isUuid ? resourceId.slice(0, 8) : resourceId;
  const cleanId = displayId ? `#${displayId}` : "";
  return { label, target: cleanId ? `${cleanType} ${cleanId}` : cleanType };
}

export function isPlatformAdminUser(permissions?: string[], role?: string): boolean {
  if (permissions?.includes("platform:superadmin")) return true;
  return (role || "").trim().toLowerCase() === "super_admin";
}

export function formatDeviceLabel(raw: string): string {
  const ua = (raw || "").trim();
  if (!ua) return "Web Browser";
  if (!ua.includes("Mozilla/") && !ua.includes("AppleWebKit") && ua.length <= 40) {
    return ua;
  }
  const browser = ua.includes("Edg/")
    ? "Edge"
    : ua.includes("OPR/") || ua.includes("Opera")
    ? "Opera"
    : ua.includes("Firefox/")
    ? "Firefox"
    : ua.includes("HeadlessChrome") || ua.includes("Chrome/")
    ? "Chrome"
    : ua.includes("Safari/")
    ? "Safari"
    : "Web Browser";
  const os = ua.includes("Windows")
    ? "Windows"
    : ua.includes("Mac OS X") || ua.includes("Macintosh")
    ? "macOS"
    : ua.includes("Android")
    ? "Android"
    : ua.includes("iPhone") || ua.includes("iPad")
    ? "iOS"
    : ua.includes("Linux")
    ? "Linux"
    : "";
  return os ? `${browser} on ${os}` : browser;
}

export function toFriendlyError(err: unknown, fallback = "We couldn't connect to this service. Please try again."): string {
  const msg = err instanceof Error ? err.message : String(err || "");
  const clean = msg.trim();
  if (!clean) return fallback;
  const low = clean.toLowerCase();

  if (
    low.includes("failed to fetch") ||
    low.includes("networkerror") ||
    low.includes("load failed") ||
    low.includes("network request failed") ||
    low.startsWith("request failed (5") ||
    low.includes("econnrefused")
  ) {
    return "We couldn't connect to this service. Please try again.";
  }
  if (low === "unauthorized" || low.includes("not authenticated") || low.includes("session expired")) {
    return "Your session has expired. Please sign in again.";
  }
  if (low.includes("missing required permission") || low.includes("csrf verification failed")) {
    return "You don't have permission to perform this action in this workspace.";
  }
  if (low.includes("credentials missing") || low.includes("twilio_account_sid")) {
    return "Phone calling is not connected yet. Complete the setup to start receiving and making calls.";
  }
  return clean;
}
