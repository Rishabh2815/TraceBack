# Traceback on Vercel

Traceback is a FastAPI app and Vercel can serve it as a Python Function. The Vercel entry point is configured in `pyproject.toml`; dependencies are in `requirements.txt`.

## Deploy

1. Push this folder to a Git provider, then import it in Vercel, or install the Vercel CLI and run `vercel` from this directory.
2. For persistent incidents and telemetry, provision a PostgreSQL database (for example, a Neon database connected through the Vercel Marketplace) and add its PostgreSQL connection string as the `DATABASE_URL` environment variable in Vercel.
3. Deploy with `vercel --prod`, or trigger a production deployment from the Vercel dashboard.
4. Open the deployment URL. The dashboard is `/`; API documentation is `/docs`.

Set `DATABASE_URL` before deploying. The application requires PostgreSQL and will fail to start without a connection string. The app applies the checked-in versioned SQL migrations on startup; `vercel.json` includes those migration files in the function bundle. The analysis worker must be deployed separately and share the same database.

Optional environment variables:

| Name | Purpose |
|---|---|
| `DATABASE_URL` | Durable PostgreSQL connection string; recommended for all hosted use |
| `INVESTIGATOR_MODE` | `mock` (default) or `openai` |
| `OPENAI_API_KEY` | Optional model API key when using `openai` mode |
| `OPENAI_BASE_URL` | Optional OpenAI-compatible API base URL |
| `OPENAI_MODEL` | Model name; defaults to `gpt-4o-mini` |

Use a pooled PostgreSQL URL if your provider offers one. Keep secrets in Vercel Project Settings; never commit them. Local Docker Compose starts PostgreSQL by default. Existing SQLite records are not automatically transferred. Export and migrate any required data before switching traffic.

## Import an existing SQLite database

Stop writes to the SQLite database and create a consistent backup using SQLite's
`.backup` command. Set `DATABASE_URL` to the destination PostgreSQL database and run
the following from the repository root against the backup.

```bash
python -m scripts.import_sqlite path/to/backup.db
```

The import applies the schema and copies records in one transaction. Conflicting
records are skipped. Review the counts and verify the destination before
switching traffic. Keep the original backup until verification is complete.
Vercel's temporary SQLite files may already have disappeared and cannot be
recovered from the public deployment.

## Notes

- The FastAPI app is served as a Vercel Function; there is no persistent Uvicorn process on Vercel.
- Vercel handles HTTP routing to FastAPI. The app's `/static/*` assets, API endpoints, and `/docs` are served through the same application.
- The Vercel Function writes accepted work to PostgreSQL, but it does not run the long-lived queue worker. Run `python -m app.worker_runner` as a separate always-on service with the same `DATABASE_URL` and application version, or queued analyses will remain pending. A hosted Vercel-only deployment is not a complete async setup.
- The default deterministic investigator needs no external AI credentials.

See [Vercel's Python runtime documentation](https://vercel.com/docs/functions/runtimes/python) and [FastAPI deployment guide](https://vercel.com/kb/guide/ship-a-fastapi-app-on-vercel) for current platform behavior.
