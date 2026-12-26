import os
from pathlib import Path


def _role_keys(prefix: str) -> dict[str, str]:
    return {role: os.getenv(f"{prefix}_{role.upper()}_KEY", "").strip() for role in ("viewer", "operator", "admin")}


RBAC_DEFAULT = "false" if os.getenv("VERCEL") else "true"
RBAC_ENABLED = False if os.getenv("VERCEL") else os.getenv("RBAC_ENABLED", RBAC_DEFAULT).strip().lower() not in {"0", "false", "no", "off"}
RBAC_KEYS = {"api": _role_keys("RBAC_API")}
RBAC_BOOTSTRAP_REQUIRED = os.getenv("RBAC_BOOTSTRAP_REQUIRED", "false").strip().lower() in {"1", "true", "yes", "on"}


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
# Vercel's writable filesystem is ephemeral. Use /tmp for a no-setup preview;
# set DATABASE_URL to PostgreSQL for shared, durable deployment state.
DATABASE_PATH = Path(os.getenv(
    "DATABASE_PATH",
    "/tmp/traceback.db" if os.getenv("VERCEL") else str(DATA_DIR / "traceback.db"),
))
RUNBOOK_DIR = DATA_DIR / "runbooks"
MODE = os.getenv("INVESTIGATOR_MODE", "mock").lower()
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
