# Sal Hacham (סל חכם) – Smart Basket

[![CI](https://github.com/ehsanal999/sal-hacham/actions/workflows/ci.yml/badge.svg)](https://github.com/ehsanal999/sal-hacham/actions/workflows/ci.yml)

Type a grocery list in free-form Hebrew and compare the price of the whole basket across supermarket branches in Beer Sheva (Shufersal, Rami Levy, Yohananof).

A personal project, built with **Claude Code** from a full [design spec](docs/design.md).

**Live site: [sal-hacham-8sn7.onrender.com](https://sal-hacham-8sn7.onrender.com)** (in Hebrew)

It runs on free hosting, so the first visit can take about a minute while the server wakes up. Prices are refreshed nightly.

## How it works

1. An **LLM** turns the free-text list into structured items (product, quantity).
2. The user picks the exact product for each item, and the branches to compare.
3. The API compares only products that exist in *all* the chosen branches, and shows how old every price is.

If the LLM is unavailable, the app falls back to manual product search.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | React, TypeScript, Vite (Hebrew RTL, responsive) |
| Backend | Python, FastAPI, Pydantic |
| Database | PostgreSQL (Neon) |
| LLM | Groq, with Gemini as automatic backup |
| Data pipeline | Python: download, filter, staging table, sanity checks, atomic swap |
| CI and nightly data refresh | GitHub Actions |
| Hosting | Render (Docker API + static site) |

## Engineering highlights

- **LLM output is untrusted:** user text never enters the system prompt, and every response must pass schema validation.
- **Provider failover:** if Groq fails or returns invalid output, Gemini is tried, then manual search.
- **Safe data updates:** new prices are loaded to a staging table and swapped in only if the sanity checks pass. If the data is more than 7 days old, comparison is blocked instead of showing outdated prices.
- **Cost and abuse control:** per-IP rate limiting and a cache for LLM responses.
- **Tests:** backend, pipeline and frontend unit tests, plus 30 evaluation cases for the LLM parsing.

## Run locally

Copy `.env.example` to `.env` and fill in your own keys. Load the price data first, then start the API and the frontend.

```bash
pip install -r backend/requirements-dev.txt -r pipeline/requirements.txt
python -m pipeline.etl

cd backend
uvicorn app.main:app --reload --no-proxy-headers
```

```bash
cd frontend
npm ci
npm run dev
```

Tests:

```bash
(cd backend && python -m pytest)
python -m pytest pipeline
(cd frontend && npm test)
```

## Data

Prices come from the [Israeli Supermarkets dataset on Kaggle](https://www.kaggle.com/datasets/erlichsefi/israeli-supermarkets-2024) (CC BY-NC-SA 3.0 IGO). Shelf prices only, promotions are not included. Non-commercial use.

Product pictures come from [Open Food Facts](https://world.openfoodfacts.org) and its contributors (CC BY-SA 3.0), refreshed weekly by `pipeline/images.py`.
