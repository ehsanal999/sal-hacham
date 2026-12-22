import { useEffect, useState } from "react";
import { ApiError, isAbort, searchProducts } from "../api/client";
import type { ProductSuggestion } from "../types/api";

export interface SearchState {
  results: ProductSuggestion[];
  loading: boolean;
  error: string | null;
  /** The query these results belong to (results can lag behind typing). */
  query: string;
}

// Results for the same query within one visit are reused. This is public catalogue
// data, not user data, and it lives only in memory for the life of the tab.
const memo = new Map<string, ProductSuggestion[]>();

/**
 * Debounced product search. Each new query cancels the previous request, so a slow
 * answer for an old query can never overwrite results for the current one.
 */
export function useProductSearch(query: string, debounceMs = 300): SearchState {
  const q = query.trim().replace(/\s+/g, " ");
  const [state, setState] = useState<SearchState>({ results: [], loading: false, error: null, query: "" });

  useEffect(() => {
    if (q.length < 2) {
      setState({ results: [], loading: false, error: null, query: q });
      return;
    }
    const cached = memo.get(q);
    if (cached) {
      setState({ results: cached, loading: false, error: null, query: q });
      return;
    }
    setState((s) => ({ ...s, loading: true, error: null }));
    const controller = new AbortController();
    const timer = setTimeout(() => {
      searchProducts(q, controller.signal)
        .then((res) => {
          memo.set(q, res.results);
          setState({ results: res.results, loading: false, error: null, query: q });
        })
        .catch((e: unknown) => {
          if (isAbort(e)) return;
          const message = e instanceof ApiError ? e.message : "החיפוש נכשל. נסו שוב.";
          setState({ results: [], loading: false, error: message, query: q });
        });
    }, debounceMs);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [q, debounceMs]);

  return state;
}
