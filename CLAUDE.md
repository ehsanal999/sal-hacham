# Sal Hacham: working notes

A free Hebrew website that compares grocery basket prices across Shufersal, Rami Levy and Yohananof branches in Beer Sheva. Live at https://sal-hacham-8sn7.onrender.com

Read `docs/design.md` before changing behavior. The codes in comments (B1, D4, W7...) come from there.

## Layout

- `backend/`: FastAPI app. SQL lives in `app/db/queries.py`, business logic in `app/services/`, prompts in `prompts/` (one file per version, never edit an old one)
- `frontend/`: React + TypeScript, plain CSS, right-to-left. All state is in memory
- `pipeline/`: `etl.py` loads prices every night, `images.py` loads picture URLs every week
- `evals/`: lists that run against the real language models

## Commands

```bash
(cd backend && python -m pytest)
python -m pytest pipeline
(cd frontend && npm test && npm run build)
(cd backend && uvicorn app.main:app --reload --no-proxy-headers)
```

## Rules that must not break

1. **B1**: totals include only products found in all selected branches
2. **B2**: always price × quantity
3. **B3**: one basket row per barcode
4. **B4**: every price shows its age; comparison is blocked when the dataset is over 7 days old
5. **D1–D3**: one price per product and branch, every row has a branch, manufacturer barcodes only
6. **D4**: prices are replaced in one transaction, after the sanity checks
7. User text goes only in the user message, never in the system prompt, and model output is always validated
8. Parameterized SQL only
9. No secrets in git, and no personal data stored anywhere

## Constraints

- Every service stays on a free tier
- Credit the data sources in the footer; non-commercial use only
- Pushing to `main` deploys to Render
