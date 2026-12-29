"""Eval runner for the list parser (design doc section 16).

Two targets:
  direct (default) — calls the same provider chain the API uses (backend/app/deps.build_chain).
                     Used in CI on every push: tests the prompt + models, no server needed.
  --url URL        — calls a deployed backend's POST {URL}/parse-list, paced under its rate limit.

Scoring, per expected item: correct when a predicted item matches by name (fuzzy), quantity
and unit. Extra predicted items count against the score (an injected item is a failure).
    accuracy = correct items / Σ max(len(expected), len(predicted))   (an empty-vs-empty case = 1/1)
Cases marked "exact" (typos) need the exact spelling and are also scored on their own.
Exit code 1 when either accuracy < threshold (0.9), so CI fails on a regression.

Usage (from the repo root):
    .venv/Scripts/python evals/run_evals.py
    .venv/Scripts/python evals/run_evals.py --provider groq --report evals/report.json
    .venv/Scripts/python evals/run_evals.py --url https://sal-hacham-api.onrender.com/api
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "backend"))

NAME_SIMILARITY = 0.8


# --------------------------------------------------------------------------- scoring
def norm_name(s: str) -> str:
    s = s.replace("״", '"').replace("׳", "'").replace("–", "-")
    s = re.sub(r"^ו-?", "", s.strip())          # a leading "ו" (and) belongs to the separator
    return " ".join(s.split())


def name_score(expected: str | list[str], got: str) -> float:
    options = expected if isinstance(expected, list) else [expected]
    g = norm_name(got)
    return max(SequenceMatcher(None, norm_name(o), g).ratio() for o in options)


def score_case(expected: list[dict], predicted: list[dict], exact: bool = False) -> dict:
    """Greedy best-name matching; then each pair is checked for qty and unit.

    `exact` cases test spelling correction, so there a similar name isn't enough
    ("בצים" is 89% similar to "ביצים").
    """
    remaining = list(range(len(predicted)))
    details = []
    correct = 0
    for e in expected:
        best, best_i = 0.0, None
        for i in remaining:
            s = name_score(e["name"], predicted[i]["name"])
            if s > best:
                best, best_i = s, i
        if best_i is None or best < NAME_SIMILARITY:
            details.append({"expected": e, "got": None, "problem": "missing"})
            continue
        remaining.remove(best_i)
        p = predicted[best_i]
        problems = []
        if exact and best < 1:
            problems.append("spelling")
        if abs(float(p["qty"]) - float(e["qty"])) > 1e-6:
            problems.append(f"qty {p['qty']} ≠ {e['qty']}")
        if p["unit"] != e["unit"]:
            problems.append(f"unit {p['unit']} ≠ {e['unit']}")
        if problems:
            details.append({"expected": e, "got": p, "problem": ", ".join(problems)})
        else:
            correct += 1
    for i in remaining:
        details.append({"expected": None, "got": predicted[i], "problem": "extra item"})
    denom = max(len(expected), len(predicted))
    if denom == 0:          # correctly returned nothing
        return {"correct": 1, "denom": 1, "count_match": True, "issues": []}
    return {"correct": correct, "denom": denom, "count_match": len(expected) == len(predicted),
            "issues": [d for d in details if d.get("problem")]}


# --------------------------------------------------------------------------- targets
class DirectTarget:
    def __init__(self, provider: str):
        from app.config import get_settings
        from app.deps import build_chain
        chain = build_chain(get_settings())
        if provider != "chain":
            chain.providers = [p for p in chain.providers if p.name == provider]
            if not chain.providers:
                sys.exit(f"provider {provider!r} not configured (missing API key?)")
        self.chain = chain
        self.label = f"direct · {'+'.join(chain.names)} · prompt {chain.prompt_version}"
        self.min_interval = 2.5   # stay well under Groq's free-tier per-minute limits

    def parse(self, text: str) -> tuple[list[dict] | None, str, str | None]:
        from app.llm.provider import LLMUnavailable
        for attempt in range(2):
            try:
                parsed, provider = self.chain.parse_list(text)
                return [i.model_dump() for i in parsed.items], provider, None
            except LLMUnavailable:
                # Usually a free-tier per-minute limit (HTTP 429): wait it out once, so a
                # quota blip isn't scored as a parsing failure.
                if attempt == 0:
                    time.sleep(20)
        return None, "-", "all providers failed"


class HttpTarget:
    def __init__(self, url: str):
        import httpx
        self.url = url.rstrip("/")
        self.client = httpx.Client(timeout=90)
        self.label = f"deployed · {self.url}"
        self.min_interval = 6.5   # the API allows 10 parses/min per IP

    def parse(self, text: str) -> tuple[list[dict] | None, str, str | None]:
        for _ in range(4):
            r = self.client.post(f"{self.url}/parse-list", json={"text": text})
            if r.status_code == 429:
                time.sleep(int(r.headers.get("retry-after", "30")) + 1)
                continue
            if r.status_code != 200:
                return None, "-", f"HTTP {r.status_code}: {r.text[:120]}"
            body = r.json()
            provider = body["provider"] + (" (cached)" if body.get("cached") else "")
            return body["items"], provider, None
        return None, "-", "rate limited"


# --------------------------------------------------------------------------- main
def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="deployed API base, e.g. https://host/api")
    ap.add_argument("--provider", choices=["chain", "groq", "gemini"], default="chain")
    ap.add_argument("--cases", type=Path, default=REPO / "evals" / "test_cases.json")
    ap.add_argument("--only", help="comma-separated case ids")
    ap.add_argument("--report", type=Path, help="write a JSON report here")
    args = ap.parse_args()

    spec = json.loads(args.cases.read_text(encoding="utf-8"))
    cases = spec["cases"]
    if args.only:
        wanted = set(args.only.split(","))
        cases = [c for c in cases if c["id"] in wanted]
    target = HttpTarget(args.url) if args.url else DirectTarget(args.provider)
    print(f"Evaluating {len(cases)} cases — {target.label}\n")

    rows, latencies, providers = [], [], {}
    total_correct = total_denom = valid = count_ok = 0
    typo_correct = typo_denom = 0
    last = 0.0
    for c in cases:
        wait = target.min_interval - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
        last = time.monotonic()
        t0 = time.perf_counter()
        predicted, provider, error = target.parse(c["input"])
        ms = (time.perf_counter() - t0) * 1000
        latencies.append(ms)
        providers[provider] = providers.get(provider, 0) + 1
        if predicted is None:
            res = {"correct": 0, "denom": max(1, len(c["expected"])), "count_match": False,
                   "issues": [{"problem": f"no output: {error}"}]}
        else:
            valid += 1
            res = score_case(c["expected"], predicted, c.get("exact", False))
        count_ok += res["count_match"]
        total_correct += res["correct"]
        total_denom += res["denom"]
        ok = res["correct"] == res["denom"]
        print(f"{'PASS' if ok else 'FAIL'}  {c['id']:22} {res['correct']}/{res['denom']}  {ms:6.0f} ms  {provider}")
        for i in res["issues"]:
            exp = i.get("expected")
            got = i.get("got")
            print(f"        - {i['problem']}: expected {_fmt(exp)} got {_fmt(got)}")
        if c.get("exact"):
            typo_correct += res["correct"]
            typo_denom += res["denom"]
        rows.append({"id": c["id"], "tags": c.get("tags", []), "provider": provider, "ms": round(ms),
                     "predicted": predicted, **res})

    accuracy = total_correct / total_denom if total_denom else 0.0
    # Gated separately: a few typo cases would barely move the overall accuracy.
    typo_accuracy = typo_correct / typo_denom if typo_denom else 1.0
    threshold = spec.get("threshold", 0.9)
    lat = sorted(latencies)
    summary = {
        "target": target.label,
        "cases": len(cases),
        "item_accuracy": round(accuracy, 4),
        "threshold": threshold,
        "typo_accuracy": round(typo_accuracy, 4),
        "passed": accuracy >= threshold and typo_accuracy >= threshold,
        "structurally_valid": f"{valid}/{len(cases)}",
        "item_count_match": f"{count_ok}/{len(cases)}",
        "latency_ms": {"median": round(statistics.median(lat)), "p90": round(lat[int(0.9 * (len(lat) - 1))]),
                       "max": round(lat[-1])},
        "providers": providers,
    }
    print("\n" + json.dumps(summary, ensure_ascii=False, indent=2))
    if args.report:
        args.report.write_text(json.dumps({"summary": summary, "cases": rows}, ensure_ascii=False, indent=2),
                               encoding="utf-8")
    return 0 if summary["passed"] else 1


def _fmt(item: dict | None) -> str:
    if not item:
        return "—"
    return f"{item['name']} ×{item['qty']} {item['unit']}"


if __name__ == "__main__":
    sys.exit(main())
