// Mirrors backend/app/models/schemas.py. Decimal fields arrive as strings ("16.90")
// so prices are never rounded by JS floats on the way in.

export type Unit = "יח'" | 'ק"ג' | "גרם" | "ליטר" | 'מ"ל';

export interface GroceryItem {
  name: string;
  qty: number;
  unit: Unit;
  original: string | null; // what the user typed, when `name` corrects its spelling
}

export interface ParseListResponse {
  items: GroceryItem[];
  provider: string;
  prompt_version: string;
  cached: boolean;
}

export interface ProductSuggestion {
  itemcode: string;
  name: string;
  manufacturer: string | null;
  chain_count: number;
  branch_count: number;
  min_price: string;
  max_price: string;
  image_url: string | null;
}

export interface SearchResponse {
  query: string;
  results: ProductSuggestion[];
}

/** Body of every non-2xx answer: {"detail": {...}} */
export interface ApiErrorDetail {
  code: string;
  message: string;
  fallback?: "manual_search";
  retry_after_s?: number;
}

export interface Branch {
  branch_id: string;
  chain: string;
  chain_name: string;
  store_id: number;
  name: string | null;
  address: string | null;
  item_count: number;
}

export interface BranchesResponse {
  branches: Branch[];
}

export type FreshnessStatus = "ok" | "warning" | "blocked" | "unknown";

export interface Freshness {
  status: FreshnessStatus;
  last_update: string | null;
  last_pipeline_run: string | null;
  age_days: number | null;
  message: string | null;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  database: boolean;
  llm_providers: string[];
  freshness: Freshness;
}

export interface BasketItemRequest {
  itemcode: string;
  qty: number;
}

export interface BranchPrice {
  branch_id: string;
  unit_price: string;
  line_total: string;
  price_update_date: string;
  price_age_days: number;
}

export interface CompareRow {
  itemcode: string;
  name: string;
  qty: number;
  prices: BranchPrice[];
  missing_branch_ids: string[];
}

export interface BranchTotal {
  branch_id: string;
  total: string;
}

export interface CompareResponse {
  branches: Branch[];
  comparable: CompareRow[];
  not_comparable: CompareRow[];
  totals: BranchTotal[];
  cheapest_branch_id: string | null;
  freshness: Freshness;
}
