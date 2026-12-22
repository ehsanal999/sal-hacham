# Sal Hacham — Project Instructions

## What This Project Is

**Sal Hacham** (סל חכם, "Smart Basket") is a free, public website that compares supermarket basket prices across Shufersal, Rami Levy, and Yohananof in Beer Sheva, Israel. The user types a grocery list in free-form Hebrew, an LLM parses it into structured items, and the system compares the total basket price across branches.

**This is a portfolio project** for job interviews — not a startup. It must cost zero to build and maintain. Every service must be on a free tier. No credit card required anywhere.

Read the full design spec: **`docs/design.md`** — it contains the complete architecture, invariants, workflows, security model, data pipeline, and rollout plan. Follow it precisely.

## Tech Stack

| Layer | Technology | Notes |
|---|---|---|
| Frontend | React + TypeScript | Static hosting (e.g. Cloudflare Pages, Vercel, or Netlify free tier) |
| Backend | Python + FastAPI | Render free tier (750 hrs/month, ~30s cold start) |
| Database | Neon Postgres | 1 GB free tier, scale-to-zero |
| LLM (primary) | Groq API | Free tier, ~1,000 req/day, no credit card |
| LLM (backup) | Google Gemini API | Free tier, generous quota |
| Pipeline | GitHub Actions | Nightly cron, free for public repos |
| Data source | Kaggle — Open Israeli Supermarkets | CC BY-NC-SA 3.0 IGO license |

## Project Structure

```
sal-hacham/
├── CLAUDE.md              ← you are here
├── docs/
│   └── design.md          ← full design spec (READ THIS FIRST)
├── backend/
│   ├── app/
│   │   ├── main.py        ← FastAPI app entry point
│   │   ├── routers/
│   │   │   ├── parse.py   ← POST /api/parse-list (LLM)
│   │   │   ├── search.py  ← GET /api/search (DB)
│   │   │   ├── compare.py ← POST /api/compare (DB)
│   │   │   ├── branches.py← GET /api/branches (DB)
│   │   │   └── health.py  ← GET /api/health
│   │   ├── llm/
│   │   │   ├── provider.py    ← abstract LLM interface
│   │   │   ├── groq_provider.py
│   │   │   └── gemini_provider.py
│   │   ├── models/
│   │   │   └── schemas.py ← Pydantic models (GroceryItem, ParsedList, etc.)
│   │   ├── db/
│   │   │   └── connection.py
│   │   └── config.py      ← settings from env vars
│   ├── prompts/
│   │   └── parse_list_v1.txt ← system prompt (versioned, not hardcoded)
│   ├── requirements.txt
│   └── Dockerfile
├── pipeline/
│   ├── etl.py             ← download → parse → filter → load
│   └── sanity.py          ← sanity checks before swap
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── components/
│   │   ├── hooks/
│   │   └── types/
│   ├── package.json
│   └── tsconfig.json
├── evals/
│   ├── test_cases.json    ← 30 hand-written test cases
│   └── run_evals.py       ← eval runner
├── .github/
│   └── workflows/
│       ├── pipeline.yml   ← nightly cron
│       └── evals.yml      ← on push to main
└── .env.example           ← template (never commit real secrets)
```

## Build Order — Follow the 7-Day Rollout Plan

**Always follow the order in `docs/design.md` Section 14 (Rollout Plan).** Each day's work depends on the previous day being done.

### Day 1 — Pipeline
Build `pipeline/etl.py` and `pipeline/sanity.py`:
1. Download per-chain CSV from Kaggle API
2. Stream-read and forward-fill branch metadata (the CSV is flattened — see design doc Section 4)
3. Filter: Beer Sheva only, 2–3 central branches per chain, manufacturer barcodes only (`itemtype` field)
4. Pick newest record per (itemcode, branch_id) pair
5. Load to `prices_staging` table in Neon Postgres
6. Run sanity checks: ≤5% rows dropped, branch count consistent
7. If sanity passes → atomic swap (`ALTER TABLE RENAME`)
8. Log the run to `pipeline_runs` table

**Critical Day 1 validations:**
- Verify Kaggle single-file download works
- Check actual barcode overlap between chains (expect 60–80%)
- Confirm filtered data fits in 1 GB
- If Kaggle API fails → fall back to manual CSV download

### Day 2 — Backend Core
Build FastAPI app with all 5 endpoints. Key points:
- LLM provider abstraction: Groq (primary) → Gemini (backup) → manual fallback (W7)
- System prompt in `prompts/parse_list_v1.txt`, NOT hardcoded
- Pydantic validation on ALL LLM output
- Parameterized SQL queries only — NEVER string concatenation

### Day 3 — Backend Hardening
- Rate limiting by IP (in-memory counter)
- LLM response cache (in-memory, cleared on restart)
- Input validation: max 1,000 chars for list, max 50 basket items
- CORS: frontend domain only
- Freshness check on every /api/compare (see W6 in design doc)

### Day 4 — Frontend: List + Selection
- Free-text Hebrew input → POST /api/parse-list → display parsed items
- Product selection: search DB, show up to 5 suggestions per item
- Duplicate merging (B3): same barcode → sum quantities
- All state in React state only — nothing on server, no localStorage

### Day 5 — Frontend: Compare + Results
- Branch selection (2–3 per chain)
- POST /api/compare → display results
- Split: comparable vs non-comparable items (B1)
- Price × quantity (B2)
- Price age indicator on every price (B4)
- Cold start screen (W10)

### Day 6 — Deploy + Evals
- Deploy backend to Render, frontend to static host
- Set up GitHub Actions: nightly pipeline + evals on push
- Write 30 eval test cases in `evals/test_cases.json`
- Bug fixes

### Day 7 — Stretch Goals
- MCP server (optional)
- UI polish
- README

## Critical Invariants (Must Never Break)

These are the non-negotiable rules from the design spec. If any of these break, the system is broken:

1. **B1** — Compare only products found in ALL selected branches. Split into comparable/non-comparable sets.
2. **B2** — Always multiply: price × quantity. Never show unit price when user asked for N items.
3. **B3** — Same barcode = one basket row. Merge duplicates by summing quantity.
4. **B4** — Every price shows its age. Block comparison if data is >7 days old.
5. **D1** — UNIQUE(itemcode, branch_id) in the DB. One price per product per branch.
6. **D2** — Every price row must have chain + branch metadata. Forward-fill from CSV headers.
7. **D3** — Only manufacturer barcodes (EAN-13) enter the DB. Filter on `itemtype`.
8. **D4** — Atomic table swap. Users never see partial data.

## Security Rules

1. **Prompt injection defense**: user input goes in the `user` message only, never in the system prompt. Validate output with Pydantic. If LLM returns garbage → graceful failure → manual search (W4).
2. **SQL injection**: parameterized queries ONLY.
3. **Secrets**: all in env vars / GitHub secrets. Never in git. Use `.env.example` as template.
4. **CORS**: allow only the frontend domain.
5. **No personal data**: the system is fully anonymous. No cookies, no user table, no PII.

## Constraints

- **Zero cost** — every service on free tier, no credit card
- **Hebrew RTL UI** — full right-to-left support, Heebo/Rubik fonts
- **Responsive** — works on mobile and desktop
- **CC BY-NC-SA 3.0 IGO** — attribution in footer, non-commercial, public repo
- **No real personal documents** during development

## Environment Variables (.env.example)

```
GROQ_API_KEY=
GEMINI_API_KEY=
DATABASE_URL=postgresql://...@...neon.tech/...
KAGGLE_USERNAME=
KAGGLE_KEY=
FRONTEND_ORIGIN=https://...
ALERT_EMAIL=
```

## When In Doubt

1. Re-read `docs/design.md` — the answer is almost certainly there
2. Follow the invariants — they are the system's contract
3. Prefer simplicity — this is a one-week portfolio project, not a production system at scale
4. If something fails → graceful degradation → manual search (W4) is always available
