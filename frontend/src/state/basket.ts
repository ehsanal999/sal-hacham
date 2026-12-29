// All app state lives here, in React memory only (A1): nothing is sent to the server
// except what each request needs, and nothing is written to localStorage or cookies.

import type { GroceryItem, ProductSuggestion, Unit } from "../types/api";

export const MAX_LIST_CHARS = 1000;   // matches backend ParseListRequest
export const MAX_BASKET_ITEMS = 50;   // matches backend CompareRequest
export const MAX_PACKAGES = 99;       // matches backend BasketItem.qty

export type Step = "write" | "select" | "compare";

export type Selection =
  | { kind: "pending" }
  | { kind: "chosen"; product: ProductSuggestion }
  | { kind: "skipped" };

/** One line of the user's list: what they asked for, and which product they picked for it. */
export interface ListItem {
  id: string;
  name: string;          // as parsed (or the product name, for manual additions)
  requestedQty: number;  // as parsed, in `unit`
  unit: Unit;
  packages: number;      // how many of the chosen product go in the basket (B2)
  source: "list" | "manual";
  typedAs: string | null; // the user's spelling, when the name was corrected
  selection: Selection;
}

/** A basket row after merging (B3): one per barcode. */
export interface BasketRow {
  itemcode: string;
  name: string;
  qty: number;
  product: ProductSuggestion;
  fromItemIds: string[]; // >1 means several list lines picked the same product
}

export type Notice = { tone: "info" | "warning" | "error"; text: string };

export interface State {
  step: Step;
  rawText: string;
  items: ListItem[];
  parsing: boolean;
  notice: Notice | null;   // shown above the current screen
}

export const initialState: State = {
  step: "write",
  rawText: "",
  items: [],
  parsing: false,
  notice: null,
};

let nextId = 0;
const newId = () => `item-${++nextId}`;

/**
 * Packages to start with. A count ("2 לחם") maps directly. A weight or volume
 * ("קילו עוף", "חצי קילו גבינה") can't be turned into a package count without
 * knowing the package size, so it starts at 1 and the user adjusts it.
 */
export function defaultPackages(item: Pick<GroceryItem, "qty" | "unit">): number {
  if (item.unit !== "יח'") return 1;
  return clampPackages(Math.round(item.qty));
}

/**
 * Units per package, read from the product name: "ביצים 12 יח", "טונה 4*160 גרם",
 * "שוקולד 100*4 גרם", "מארז קוקה קולה 6 פחי". Null when the name shows no pack.
 */
export function packSize(productName: string): number | null {
  const counted = productName.match(/(\d+)\s*(?:יח|פחי|פחיות|בקבוקים|שקיות)/);
  if (counted) return validPack(Number(counted[1]));
  const multiplied = productName.match(/(\d+(?:\.\d+)?)\s*\*\s*(\d+(?:\.\d+)?)/);
  if (multiplied) {
    // One side is the count, the other the size of each unit. Sizes can be decimals
    // (6*1.5 ליטר); when both are whole numbers the count is the smaller (4*160, 100*4).
    const ints = [multiplied[1], multiplied[2]].filter((s) => !s!.includes(".")).map(Number);
    if (ints.length) return validPack(Math.min(...ints));
  }
  return null;
}

function validPack(n: number): number | null {
  return Number.isInteger(n) && n >= 2 && n <= 60 ? n : null;
}

/**
 * Packages to put in the basket when a product is chosen. "6 ביצים" + a 12-egg pack
 * is one pack, not six; "2 לחם" + a single loaf is two.
 */
export function packagesFor(item: Pick<ListItem, "requestedQty" | "unit">, product: ProductSuggestion): number {
  const pack = packSize(product.name);
  if (item.unit === "יח'" && item.requestedQty > 1 && pack) {
    return clampPackages(Math.ceil(item.requestedQty / pack));
  }
  return defaultPackages({ qty: item.requestedQty, unit: item.unit });
}

export function clampPackages(n: number): number {
  if (!Number.isFinite(n)) return 1;
  return Math.min(MAX_PACKAGES, Math.max(1, Math.round(n)));
}

/** B3 — same barcode → one row, quantities summed. Order: first time each product was picked. */
export function buildBasket(items: ListItem[]): BasketRow[] {
  const rows = new Map<string, BasketRow>();
  for (const it of items) {
    if (it.selection.kind !== "chosen") continue;
    const p = it.selection.product;
    const row = rows.get(p.itemcode);
    if (row) {
      row.qty = Math.min(MAX_PACKAGES, row.qty + it.packages);
      row.fromItemIds.push(it.id);
    } else {
      rows.set(p.itemcode, { itemcode: p.itemcode, name: p.name, qty: it.packages, product: p, fromItemIds: [it.id] });
    }
  }
  return [...rows.values()];
}

export function pendingCount(items: ListItem[]): number {
  return items.filter((i) => i.selection.kind === "pending").length;
}

export type Action =
  | { type: "setText"; text: string }
  | { type: "parseStart" }
  | { type: "parseSuccess"; items: GroceryItem[] }
  | { type: "parseEmpty" }
  | { type: "parseFailed"; notice: Notice; manual: boolean }
  | { type: "choose"; id: string; product: ProductSuggestion }
  | { type: "unchoose"; id: string }
  | { type: "skip"; id: string }
  | { type: "setPackages"; id: string; packages: number }
  | { type: "remove"; id: string }
  | { type: "addManual"; product: ProductSuggestion }
  | { type: "goTo"; step: Step }
  | { type: "dismissNotice" }
  | { type: "reset" };

export function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "setText":
      return { ...state, rawText: action.text.slice(0, MAX_LIST_CHARS) };

    case "parseStart":
      return { ...state, parsing: true, notice: null };

    case "parseSuccess":
      return {
        ...state,
        parsing: false,
        step: "select",
        notice: null,
        // Re-parsing replaces earlier list lines but keeps products added by hand.
        items: [
          ...action.items.map<ListItem>((g) => ({
            id: newId(),
            name: g.name,
            requestedQty: g.qty,
            unit: g.unit,
            packages: defaultPackages(g),
            source: "list",
            typedAs: g.original ?? null,
            selection: { kind: "pending" },
          })),
          ...state.items.filter((i) => i.source === "manual"),
        ].slice(0, MAX_BASKET_ITEMS),
      };

    case "parseEmpty":
      return {
        ...state,
        parsing: false,
        notice: { tone: "warning", text: "לא זיהינו מוצרים ברשימה. נסו לכתוב שמות של מוצרים, למשל: חלב, 2 לחם, קפה." },
      };

    case "parseFailed":
      // W4 — when the LLM path is closed, go straight to manual search instead of a dead end.
      return { ...state, parsing: false, notice: action.notice, step: action.manual ? "select" : state.step };

    case "choose":
      return mapItem(state, action.id, (i) => ({
        ...i,
        packages: i.source === "list" ? packagesFor(i, action.product) : i.packages,
        selection: { kind: "chosen", product: action.product },
      }));

    case "unchoose":
      return mapItem(state, action.id, (i) => ({ ...i, selection: { kind: "pending" } }));

    case "skip":
      return mapItem(state, action.id, (i) => ({ ...i, selection: { kind: "skipped" } }));

    case "setPackages":
      return mapItem(state, action.id, (i) => ({ ...i, packages: clampPackages(action.packages) }));

    case "remove":
      return { ...state, items: state.items.filter((i) => i.id !== action.id) };

    case "addManual": {
      if (state.items.length >= MAX_BASKET_ITEMS) return state;
      const item: ListItem = {
        id: newId(),
        name: action.product.name,
        requestedQty: 1,
        unit: "יח'",
        packages: 1,
        source: "manual",
        typedAs: null,
        selection: { kind: "chosen", product: action.product },
      };
      return { ...state, items: [...state.items, item] };
    }

    case "goTo":
      return { ...state, step: action.step, notice: null };

    case "dismissNotice":
      return { ...state, notice: null };

    case "reset":
      return initialState;
  }
}

function mapItem(state: State, id: string, f: (i: ListItem) => ListItem): State {
  return { ...state, items: state.items.map((i) => (i.id === id ? f(i) : i)) };
}

/** "1.5 ק"ג", "2 יח'" — for showing what the user originally asked for. */
export function formatRequested(qty: number, unit: Unit): string {
  const n = Number.isInteger(qty) ? String(qty) : qty.toLocaleString("he-IL", { maximumFractionDigits: 2 });
  return `${n} ${unit}`;
}

export function formatPrice(value: string): string {
  return `₪${Number(value).toFixed(2)}`;
}

export function formatPriceRange(min: string, max: string): string {
  return min === max ? formatPrice(min) : `${formatPrice(min)}–${formatPrice(max)}`;
}
