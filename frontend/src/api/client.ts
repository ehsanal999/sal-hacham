import type {
  ApiErrorDetail,
  BasketItemRequest,
  BranchesResponse,
  CompareResponse,
  HealthResponse,
  ParseListResponse,
  SearchResponse,
} from "../types/api";

export const API_URL: string = (import.meta.env.VITE_API_URL || "http://localhost:8000/api").replace(/\/$/, "");

/** Generous: on Render's free tier the first request after idling waits for a ~30s cold start (W10). */
const PARSE_TIMEOUT_MS = 60_000;
const DEFAULT_TIMEOUT_MS = 45_000;

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fallback?: "manual_search";
  readonly retryAfterS?: number;

  constructor(status: number, detail: ApiErrorDetail) {
    super(detail.message);
    this.status = status;
    this.code = detail.code;
    this.fallback = detail.fallback;
    this.retryAfterS = detail.retry_after_s;
  }

  /** The LLM path is closed for now, but manual search works (W4 / W7 / W9). */
  get suggestsManualSearch(): boolean {
    return this.fallback === "manual_search" || this.code === "llm_unavailable" || this.code === "rate_limited";
  }
}

const NETWORK_ERROR: ApiErrorDetail = {
  code: "network",
  message: "אין חיבור לשרת. בדקו את החיבור לאינטרנט ונסו שוב.",
};
const TIMEOUT_ERROR: ApiErrorDetail = {
  code: "timeout",
  message: "השרת לא הגיב בזמן. נסו שוב בעוד רגע.",
};

/** Turn any error body into an ApiError, even when it isn't our {"detail": {...}} shape. */
export function toApiError(status: number, body: unknown): ApiError {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === "object" && "message" in detail && "code" in detail) {
    return new ApiError(status, detail as ApiErrorDetail);
  }
  return new ApiError(status, { code: `http_${status}`, message: "אירעה שגיאה בשרת. נסו שוב." });
}

async function request<T>(path: string, init: RequestInit & { timeoutMs?: number; signal?: AbortSignal } = {}): Promise<T> {
  const { timeoutMs = DEFAULT_TIMEOUT_MS, signal, ...rest } = init;
  const timeout = AbortSignal.timeout(timeoutMs);
  const combined = signal ? AbortSignal.any([signal, timeout]) : timeout;

  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, { ...rest, signal: combined });
  } catch (e) {
    if (signal?.aborted) throw e; // caller cancelled — not an error to show
    if (timeout.aborted) throw new ApiError(0, TIMEOUT_ERROR);
    throw new ApiError(0, NETWORK_ERROR);
  }
  const body: unknown = await res.json().catch(() => null);
  if (!res.ok) throw toApiError(res.status, body);
  return body as T;
}

export function parseList(text: string, signal?: AbortSignal): Promise<ParseListResponse> {
  return request("/parse-list", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
    timeoutMs: PARSE_TIMEOUT_MS,
    signal,
  });
}

export function searchProducts(q: string, signal?: AbortSignal): Promise<SearchResponse> {
  return request(`/search?${new URLSearchParams({ q })}`, { signal });
}

export function isAbort(e: unknown): boolean {
  return e instanceof DOMException && e.name === "AbortError";
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return request("/health", { signal });
}

export function getBranches(signal?: AbortSignal): Promise<BranchesResponse> {
  return request("/branches", { signal });
}

export function compareBasket(items: BasketItemRequest[], branchIds: string[], signal?: AbortSignal): Promise<CompareResponse> {
  return request("/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items, branch_ids: branchIds }),
    signal,
  });
}
