# Traceback on Vercel

Traceback is a FastAPI app served as a Vercel Python Function. The entry point is configured in `pyproject.toml`; dependencies are in `requirements.txt`.

## Connect PostgreSQL

1. Import the TraceBack repository into Vercel.
2. From the linked project directory, provision PostgreSQL with `vercel install neon`, or install a PostgreSQL provider from the Vercel Marketplace.
3. Connect the integration to the TraceBack project and enable its PostgreSQL environment variables for Production. TraceBack automatically detects `DATABASE_URL`, `POSTGRES_URL`, `POSTGRES_PRISMA_URL`, or `DATABASE_URL_UNPOOLED`.
4. Redeploy. On startup, TraceBack applies its checked-in SQL migrations; `vercel.json` includes those migrations in the function bundle.
5. Open the deployment URL. The dashboard is `/`; API documentation is `/docs`.

Set a persistent PostgreSQL URL before deploying. The application requires PostgreSQL on Vercel and fails startup without a connection string. Use the same database for TraceBack and its separately hosted analysis worker. Vercel's function filesystem is not persistent; `ALLOW_EPHEMERAL_SQLITE=true` is only for a disposable preview, whose records are not durable or shared across function instances.

## Optional environment variables

| Name | Purpose |
|---|---|
| `DATABASE_URL`, `POSTGRES_URL`, `POSTGRES_PRISMA_URL`, `DATABASE_URL_UNPOOLED` | PostgreSQL connection URL supplied by the Marketplace integration; any one is detected automatically |
| `ALLOW_EPHEMERAL_SQLITE` | Set to `true` only for a disposable Vercel preview without PostgreSQL |
| `INVESTIGATOR_MODE` | `mock` (default) or `openai` |
| `OPENAI_API_KEY` | Optional model key for `openai` mode |
| `OPENAI_BASE_URL` | Optional OpenAI-compatible API endpoint |
| `OPENAI_MODEL` | Model name for `openai` mode |

Keep database and model credentials in Vercel Project Settings; never commit secrets. Local Docker Compose starts PostgreSQL by default. SQLite remains available for non-Vercel development when `DATABASE_URL` is unset.

## Import an existing SQLite database

Stop writes to SQLite and create a consistent backup with SQLite's `.backup` command. Point `DATABASE_URL` at the PostgreSQL destination, then run this from the repository root:

```bash
python -m scripts.import_sqlite path/to/backup.db
```

The import applies the schema and copies records in one transaction. Conflicting records are skipped. Review counts and verify the destination before switching traffic; keep the original backup until verification completes. Vercel temporary SQLite files may already have disappeared and cannot be recovered.

## Notes

- Vercel serves FastAPI as a function; it does not run a persistent Uvicorn process.
- Static assets, API routes, and `/docs` are served through the same function.
- The function does not run the long-lived queue worker. The dashboard's demo scenario detects and investigates its seeded incident synchronously on Vercel, so its investigation workspace populates without a worker. Normal telemetry ingestion and explicit re-investigation still enqueue jobs; run `python -m app.worker_runner` as a separate always-on service using the same database and application version to process those jobs.
- The deterministic investigator requires no external model credentials.

See [Vercel PostgreSQL](https://vercel.com/docs/postgres), [Vercel storage](https://vercel.com/docs/storage), [Python runtime](https://vercel.com/docs/functions/runtimes/python), and the [FastAPI deployment guide](https://vercel.com/kb/guide/ship-a-fastapi-app-on-vercel).
