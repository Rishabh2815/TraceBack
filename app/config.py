import os
from pathlib import Path


def _role_keys(prefix: str) -> dict[str, str]:
    return {role: os.getenv(f"{prefix}_{role.upper()}_KEY", "").strip() for role in ("viewer", "operator", "admin")}


RBAC_DEFAULT = "false" if os.getenv("VERCEL") else "true"
RBAC_ENABLED = False if os.getenv("VERCEL") else os.getenv("RBAC_ENABLED", RBAC_DEFAULT).strip().lower() not in {"0", "false", "no", "off"}
RBAC_KEYS = {"api": _role_keys("RBAC_API")}
RBAC_BOOTSTRAP_REQUIRED = os.getenv("RBAC_BOOTSTRAP_REQUIRED", "false").strip().lower() in {"1", "true", "yes", "on"}


def _database_url() -> str:
    """Read Vercel Marketplace PostgreSQL URLs or the explicit local setting."""
    for name in ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL", "DATABASE_URL_UNPOOLED"):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATABASE_URL = _database_url()
VERCEL = bool(os.getenv("VERCEL"))
if VERCEL and not DATABASE_URL and os.getenv("ALLOW_EPHEMERAL_SQLITE", "").strip().lower() not in {"1", "true", "yes", "on"}:
    raise RuntimeError("Vercel requires a persistent PostgreSQL Marketplace connection. Connect PostgreSQL and expose DATABASE_URL, POSTGRES_URL, POSTGRES_PRISMA_URL, or DATABASE_URL_UNPOOLED. Set ALLOW_EPHEMERAL_SQLITE=true only for a disposable preview.")
# The Vercel filesystem is ephemeral; SQLite is only an explicit disposable preview.
DATABASE_PATH = Path(os.getenv(
    "DATABASE_PATH",
    "/tmp/traceback.db" if VERCEL else str(DATA_DIR / "traceback.db"),
))
RUNBOOK_DIR = DATA_DIR / "runbooks"
MODE = os.getenv("INVESTIGATOR_MODE", "mock").lower()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
