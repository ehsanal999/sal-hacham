import { describe, expect, it } from "vitest";
import type { ProductSuggestion } from "../types/api";
import {
  MAX_BASKET_ITEMS,
  MAX_LIST_CHARS,
  buildBasket,
  defaultPackages,
  formatPriceRange,
  initialState,
  packSize,
  packagesFor,
  pendingCount,
  reducer,
  type State,
} from "./basket";
import { toApiError } from "../api/client";

const product = (itemcode: string, name = `מוצר ${itemcode.slice(-1)}`): ProductSuggestion => ({
  itemcode,
  name,
  manufacturer: null,
  chain_count: 3,
  branch_count: 8,
  min_price: "5.90",
  max_price: "6.90",
  image_url: null,
});

const MILK = product("7290000000001", "חלב");
const BREAD = product("7290000000002", "לחם");

function parsed(...items: [string, number, "יח'" | 'ק"ג'][]): State {
  return reducer({ ...initialState, parsing: true }, {
    type: "parseSuccess",
    items: items.map(([name, qty, unit]) => ({ name, qty, unit, original: null })),
  });
}

describe("defaultPackages (B2)", () => {
  it("uses the count for units", () => {
    expect(defaultPackages({ qty: 2, unit: "יח'" })).toBe(2);
  });
  it("starts weights and volumes at one package", () => {
    expect(defaultPackages({ qty: 0.5, unit: 'ק"ג' })).toBe(1);
    expect(defaultPackages({ qty: 3, unit: "ליטר" })).toBe(1);
  });
  it("clamps to the backend's limits", () => {
    expect(defaultPackages({ qty: 500, unit: "יח'" })).toBe(99);
    expect(defaultPackages({ qty: 0.2, unit: "יח'" })).toBe(1);
  });
});

describe("packSize / packagesFor", () => {
  it.each([
    ["ביצים 12 יח בינוני M", 12],
    ["ריטר חלב/אג 10 יח'", 10],
    ["ביצים 18יח בנוני M", 18],
    ["טונה בשמן צמחי 4*160 גרם", 4],
    ["שוקולד חלב פרה 100*4 גרם", 4],
    ["קוקה קולה 6*1.5 ליטר", 6],
    ["מארז קוקה קולה 6 פחי", 6],
    ["לחם פשוט מלא 750 גרם", null],
    ["חלב 3% 1 יח'", null],
  ])("%s → %s", (name, size) => {
    expect(packSize(name)).toBe(size);
  });

  it("6 eggs + a 12-pack = one pack, 2 loaves = two", () => {
    expect(packagesFor({ requestedQty: 6, unit: "יח'" }, product("1", "ביצים 12 יח בינוני M"))).toBe(1);
    expect(packagesFor({ requestedQty: 30, unit: "יח'" }, product("1", "ביצים 12 יח בינוני M"))).toBe(3);
    expect(packagesFor({ requestedQty: 2, unit: "יח'" }, product("1", "לחם פשוט מלא 750 גרם"))).toBe(2);
    expect(packagesFor({ requestedQty: 1, unit: "יח'" }, product("1", "ביצים 12 יח"))).toBe(1);
  });

  it("choosing a product sets the package count", () => {
    let s = parsed(["ביצים", 6, "יח'"]);
    s = reducer(s, { type: "choose", id: s.items[0]!.id, product: product("7290000000009", "ביצים 12 יח בינוני M") });
    expect(s.items[0]!.packages).toBe(1);
  });
});

describe("buildBasket (B3)", () => {
  it("merges list lines that picked the same product, summing quantities", () => {
    let s = parsed(["חלב", 2, "יח'"], ["חלב 3%", 1, "יח'"], ["לחם", 1, "יח'"]);
    const [a, b, c] = s.items;
    s = reducer(s, { type: "choose", id: a!.id, product: MILK });
    s = reducer(s, { type: "choose", id: b!.id, product: MILK });
    s = reducer(s, { type: "choose", id: c!.id, product: BREAD });
    const basket = buildBasket(s.items);
    expect(basket.map((r) => [r.itemcode, r.qty])).toEqual([[MILK.itemcode, 3], [BREAD.itemcode, 1]]);
    expect(basket[0]!.fromItemIds).toEqual([a!.id, b!.id]);
  });

  it("a manual addition of a product already in the basket merges too", () => {
    let s = parsed(["חלב", 1, "יח'"]);
    s = reducer(s, { type: "choose", id: s.items[0]!.id, product: MILK });
    s = reducer(s, { type: "addManual", product: MILK });
    expect(buildBasket(s.items)).toHaveLength(1);
    expect(buildBasket(s.items)[0]!.qty).toBe(2);
  });

  it("ignores pending and skipped lines", () => {
    let s = parsed(["חלב", 1, "יח'"], ["לחם", 1, "יח'"]);
    s = reducer(s, { type: "skip", id: s.items[1]!.id });
    expect(buildBasket(s.items)).toEqual([]);
    expect(pendingCount(s.items)).toBe(1);
  });
});

describe("reducer", () => {
  it("parse success moves to selection with pending items", () => {
    const s = parsed(["חלב", 1, "יח'"], ["עוף", 1, 'ק"ג']);
    expect(s.step).toBe("select");
    expect(s.parsing).toBe(false);
    expect(s.items.map((i) => i.selection.kind)).toEqual(["pending", "pending"]);
  });

  it("re-parsing keeps manually added products", () => {
    let s = parsed(["חלב", 1, "יח'"]);
    s = reducer(s, { type: "addManual", product: BREAD });
    s = reducer(s, { type: "parseSuccess", items: [{ name: "קפה", qty: 1, unit: "יח'", original: null }] });
    expect(s.items.map((i) => i.name)).toEqual(["קפה", "לחם"]);
  });

  it("an LLM failure that allows manual search moves to the selection screen (W4)", () => {
    const s = reducer({ ...initialState, parsing: true }, {
      type: "parseFailed",
      manual: true,
      notice: { tone: "warning", text: "x" },
    });
    expect(s.step).toBe("select");
    expect(s.parsing).toBe(false);
  });

  it("other failures keep the user on the list screen", () => {
    const s = reducer({ ...initialState, parsing: true }, {
      type: "parseFailed",
      manual: false,
      notice: { tone: "error", text: "x" },
    });
    expect(s.step).toBe("write");
  });

  it("caps text and basket size at the backend's limits", () => {
    expect(reducer(initialState, { type: "setText", text: "א".repeat(2000) }).rawText).toHaveLength(MAX_LIST_CHARS);
    let s = initialState;
    for (let i = 0; i < MAX_BASKET_ITEMS + 5; i++) {
      s = reducer(s, { type: "addManual", product: product(String(7290000000000 + i)) });
    }
    expect(s.items).toHaveLength(MAX_BASKET_ITEMS);
  });

  it("package count is clamped", () => {
    let s = parsed(["חלב", 1, "יח'"]);
    const id = s.items[0]!.id;
    expect(reducer(s, { type: "setPackages", id, packages: 0 }).items[0]!.packages).toBe(1);
    s = reducer(s, { type: "setPackages", id, packages: 1000 });
    expect(s.items[0]!.packages).toBe(99);
  });
});

describe("helpers", () => {
  it("formats a price range", () => {
    expect(formatPriceRange("14.4", "14.7")).toBe("₪14.40–₪14.70");
    expect(formatPriceRange("5.90", "5.90")).toBe("₪5.90");
  });

  it("reads the backend's error shape and survives other shapes", () => {
    const e = toApiError(429, { detail: { code: "rate_limited", message: "לאט", fallback: "manual_search" } });
    expect(e.code).toBe("rate_limited");
    expect(e.suggestsManualSearch).toBe(true);
    const other = toApiError(502, "<html>Bad gateway</html>");
    expect(other.code).toBe("http_502");
    expect(other.suggestsManualSearch).toBe(false);
  });
});

describe("spelling corrections", () => {
  it("keeps what the user typed next to the corrected name", () => {
    const s = reducer(initialState, {
      type: "parseSuccess",
      items: [
        { name: "ביצים", qty: 1, unit: "יח'", original: "בצים" },
        { name: "חלב", qty: 1, unit: "יח'", original: null },
      ],
    });
    expect(s.items.map((i) => [i.name, i.typedAs])).toEqual([["ביצים", "בצים"], ["חלב", null]]);
  });
});
