# Samity Khata runbook

Short, practical steps for running the service. Keep this file current when
anything below changes.

## Services

| Service | What it is | Health |
|---|---|---|
| API | FastAPI app (`start.sh`: `alembic upgrade head`, then uvicorn) | `GET /health` (alive), `GET /health/ready` (DB + embeddings) |
| MCP | `python -m app.mcp --transport http` | TCP on its port |
| DB | PostgreSQL 17 + pgvector | `pg_isready` |
| Embeddings | Hugging Face TEI, `intfloat/multilingual-e5-small` | `GET /health` on the TEI port |

Point the load balancer / Render health check at **`/health/ready`**, so an
instance that lost its database is taken out of rotation.

## Deploy

### Render
1. Web service from `backend/`, Docker runtime, start command `sh start.sh`.
2. Environment: every key in `.env.example`. In production set
   `APP_ENV=production`, `COOKIE_SECURE=true`, a 64-hex-char `JWT_SECRET`,
   `FRONTEND_URL`, and `CORS_ORIGINS` only if the frontend calls the API
   from another origin (not needed with the `/api` rewrite).
3. Health check path: `/health/ready`.
4. Migrations run on every start (`alembic upgrade head` is a no-op when current).
5. Cron Jobs (same image and environment as the web service):
   | Command | Schedule | Why |
   |---|---|---|
   | `python -m scripts.reconcile_payments` | every 5 minutes (`*/5 * * * *`) | settles bKash payments whose browser never came back; marks unapproved ones expired |
   | `python -m scripts.send_reminders` | daily 09:00 Asia/Dhaka (`0 3 * * *` UTC) | SMS for instalments due soon or overdue |
6. Frontend static site: add response headers `X-Frame-Options: DENY`,
   `Strict-Transport-Security: max-age=63072000; includeSubDomains`,
   `X-Content-Type-Options: nosniff` and `Referrer-Policy: strict-origin-when-cross-origin`.
   The build already carries a Content-Security-Policy `<meta>` tag
   (`vite.config.ts`), but a meta tag can't set `frame-ancestors` or HSTS.
   The API sets all of these itself (`app/core/security_headers.py`).

### A VPS
```bash
cp .env.example .env   # fill it in
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec api python -m scripts.seed            # demo data only
docker compose -f docker-compose.prod.yml exec api python -m scripts.create_user \
    --name "Platform" --email you@example.com --role superadmin
```

### Onboarding a new samity
1. Superadmin: `POST /api/v1/samities` (sets the plan).
2. Create its secretary: `python -m scripts.create_user --role admin --samity <id> ...`
   or `POST /api/v1/users` as superadmin with `samity_id`.
3. The secretary adds collectors (`POST /users`), imports members
   (`POST /imports/members`) and uploads the bylaw (`POST /bylaws/ingest`).

## Backups

Nightly, keep 14 days, and copy off the server:
```bash
DATABASE_URL=postgresql://user:pass@host:5432/samity_khata sh scripts/backup.sh
```
`backups/` is git-ignored. On Render, use a Cron Job with the same command, or
Render's managed Postgres backups plus this script for an off-site copy.

### Restore drill (do it once a month)
```bash
createdb restore_test
DATABASE_URL=postgresql://user:pass@host:5432/restore_test sh scripts/restore.sh backups/<latest>.dump
```
Check the row counts it prints against production, log in against a copy of
the API pointed at `restore_test`, open one member's balance, then drop
`restore_test`. A backup you have never restored is not a backup.

## Rotating secrets

| Secret | How | Effect |
|---|---|---|
| `JWT_SECRET` | Set a new value, redeploy | Every access token becomes invalid; users refresh (refresh tokens are DB rows, not signed with it) |
| A user's sessions | Disable then re-enable the user (`PATCH /users/{id}`), or they change password | All their refresh tokens are revoked |
| `LLM_API_KEY`, SMTP, SMS keys | Replace at the provider, update env, redeploy | None for users |
| DB password | Change in Postgres and env together, redeploy | Brief restart |

If a key was ever committed to git, rotate it: deleting the commit is not enough.

## Incident checklist

1. **What broke, for whom?** Ask for the `X-Request-ID` the app showed (every
   response carries one) and search the logs for it: every line of that request
   has `"request_id": "..."` and the `user_id`.
2. **Is it us or a dependency?** `GET /health/ready` shows `database` and
   `embeddings`. Chat returning 503 usually means the LLM key, quota, or provider.
3. **Money looks wrong?** The ledger is append-only (a DB trigger blocks UPDATE
   and DELETE on `transactions`). Fix with a reversal, never by editing rows.
   `GET /audit?entity=transaction` shows who reversed what.
4. **"Someone changed my record".** `GET /audit?entity=member&entity_id=<id>`
   shows each change with before/after, who, and the request id.
5. **Too many 429s?** Login is limited to 5/min/IP and chat to 10/min/user.
   Limits are per instance (in memory); with more than one instance, move
   them to Redis (`app/core/ratelimit.py`).
6. After fixing: write down cause, impact and the follow-up in the repo's issues.

## Logs

Production logs are one JSON object per line (`APP_ENV != development`), with
`time`, `level`, `logger`, `message`, `request_id`, `user_id`, and for each
request `method`, `path`, `status`, `duration_ms`. Set `SENTRY_DSN` to also
send unhandled errors to Sentry (no personal data is sent).

## Online payments that need attention
- **Refund due** (red alert on the dashboard; *Online payments* page): bKash
  took the money but it could not go on the loan (loan closed meanwhile, or a
  different amount came back). Refund it in the bKash merchant portal, then
  *Mark refunded* with the refund TrxID. Both steps are in the audit log.
- **Waiting** for more than a few minutes: the reconcile cron asks bKash
  ("query payment"). Approved but never executed -> executed and recorded;
  never approved for `PAYMENT_EXPIRE_MINUTES` (30) -> expired, nothing taken.
  *Check waiting payments now* on the same page runs it for one samity.
