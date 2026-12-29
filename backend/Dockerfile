# Render free tier: one small container, one worker.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY prompts ./prompts

RUN useradd --create-home api
USER api

# Render injects $PORT. No --proxy-headers: with --forwarded-allow-ips='*' uvicorn trusts the
# *leftmost* X-Forwarded-For entry, which the client controls, so per-IP rate limits could be
# bypassed. The app resolves the client IP itself from TRUSTED_PROXY_HOPS (see rate_limit.py).
# On Render the header ends with "client, Cloudflare, Render-internal" (verified 2026-12-29).
ENV TRUSTED_PROXY_HOPS=3
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers --no-server-header"]
