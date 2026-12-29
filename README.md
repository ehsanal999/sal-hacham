# סל חכם · Sal Hacham

[![CI](https://github.com/ehsanal999/sal-hacham/actions/workflows/ci.yml/badge.svg)](https://github.com/ehsanal999/sal-hacham/actions/workflows/ci.yml)

Write a grocery list the way you would text it to someone, and see which supermarket in Beer Sheva sells the whole basket for less.

### [Open the site → sal-hacham-8sn7.onrender.com](https://sal-hacham-8sn7.onrender.com)

The site is in Hebrew. It runs on a free server that goes to sleep when nobody uses it, so the first visit can take up to a minute.

![Comparison of a six-product basket across Beer Sheva branches](docs/images/results.png)

## How it works

1. You type a list in free Hebrew: `חלב, 2 לחם, חצי קילו גבינה לבנה`. A language model turns it into products and quantities, and fixes typos.
2. For each line you pick the exact product from up to five suggestions.
3. The site adds up the basket in eight branches of Shufersal, Rami Levy and Yohananof, and ranks them.

Only products sold in every branch you compare count toward the total. The rest are listed separately, so a branch never looks cheap just because it is missing something.

<img src="docs/images/choose-products.png" alt="Choosing a product. The typo in the list was corrected and the original spelling is shown" width="560">

## What turned out different from the plan

A few things only showed up once the project ran on real files and real lists:

- **An old price is not a wrong price.** Each row has an "updated" date, but it only says when the price last *changed*. More than half of them last changed before 2026 and are still valid. So the site shows the age as information, and blocks comparison only when the whole dataset is more than 7 days old.
- **The chains share fewer products than you'd think.** Only 24–39% of each chain's barcodes are sold in all three. That is why suggestions carried by more chains come first.
- **Files go missing.** One night the dataset arrived without Rami Levy's list of stores. The pipeline now falls back to saved branch details, but it still refuses to load a day with missing prices.
- **A test can pass for the wrong reason.** A friend typed `בצים` instead of `ביצים` (eggs) and the site didn't get it. On its own, the word was even read as onions. The tests had missed it because they compared names loosely. Typo cases now need the exact spelling.

## Built with

| | |
|---|---|
| Frontend | React, TypeScript, Vite |
| API | Python, FastAPI, Pydantic |
| Database | PostgreSQL on Neon |
| Language model | Groq, with Gemini as backup and manual search if both are down |
| Price pipeline | Python, runs every night on GitHub Actions |
| Hosting | Render |

Everything runs on free tiers. The project was built with Claude Code, starting from a [design document](docs/design.md) that covers the architecture, the rules the code must keep, and the trade-offs. Short codes in the code comments, such as `B1` or `W7`, refer to it.

A few decisions worth a look:

- New prices load into a separate table and replace the live one in a single transaction, only after sanity checks pass ([`pipeline/etl.py`](pipeline/etl.py), [`pipeline/sanity.py`](pipeline/sanity.py)).
- Whatever the model returns is treated as untrusted input and validated before use ([`backend/app/llm/provider.py`](backend/app/llm/provider.py)).
- Rate limits are per visitor, and a forged `X-Forwarded-For` header doesn't get around them ([`backend/app/services/rate_limit.py`](backend/app/services/rate_limit.py)).
- Changes to the prompt or the model code run against the real models on a set of hand-written lists, and fail below 90% ([`evals/`](evals)).

## Run it yourself

You need Python 3.12, Node 24, a Postgres database, and free API keys from Kaggle, Groq and Gemini.

```bash
cp .env.example .env          # fill in your keys
pip install -r backend/requirements-dev.txt -r pipeline/requirements.txt
python -m pipeline.etl        # load today's prices
```

Then start the API and the frontend in two terminals:

```bash
cd backend && uvicorn app.main:app --reload --no-proxy-headers
```

```bash
cd frontend && npm ci && npm run dev
```

Run the tests:

```bash
(cd backend && python -m pytest)
python -m pytest pipeline
(cd frontend && npm test)
```

## Where things are

```
backend/    API, language model providers, prompts
frontend/   the site
pipeline/   nightly prices, weekly product pictures
evals/      test lists for the language model
docs/       design document
```

## Data and credits

- Prices: [Open Israeli Supermarkets](https://www.kaggle.com/datasets/erlichsefi/israeli-supermarkets-2024) on Kaggle, CC BY-NC-SA 3.0 IGO. Shelf prices only, without promotions.
- Product pictures: [Open Food Facts](https://world.openfoodfacts.org) and its contributors, CC BY-SA 3.0.

This is a personal, non-commercial project and is not affiliated with any of the chains.
