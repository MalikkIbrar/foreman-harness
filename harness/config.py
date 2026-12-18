"""Settings from environment variables only (see .env.example). No secrets in code."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


def data_dir() -> Path:
    p = Path(env("HARNESS_DATA", str(ROOT / "workspace")))
    p.mkdir(parents=True, exist_ok=True)
    return p


def db_path() -> str:
    return env("HARNESS_DB", str(data_dir() / "harness.db"))


def frames_dir() -> Path:
    p = data_dir() / "frames"
    p.mkdir(parents=True, exist_ok=True)
    return p


def goals_dir() -> Path:
    p = data_dir() / "goals"
    p.mkdir(parents=True, exist_ok=True)
    return p


def catalog_dir() -> Path:
    return Path(env("SKILLS_CATALOG", str(ROOT / "skills_catalog")))


def agents_dir() -> Path:
    p = data_dir() / "agents"
    p.mkdir(parents=True, exist_ok=True)
    return p


def allowed_hosts() -> set[str]:
    """Hosts agents may fetch/browse. Default: only the bundled demo site. Extend deliberately."""
    return {h.strip().lower() for h in env("ALLOW_HOSTS", "127.0.0.1,localhost").split(",") if h.strip()}


def skill_hosts() -> set[str]:
    """Hosts a SKILL.md may be downloaded from (https only)."""
    return {h.strip().lower() for h in env("SKILL_HOSTS", "raw.githubusercontent.com").split(",") if h.strip()}


def chromium_path() -> str:
    """Path to a Chromium/Chrome binary for the browsing tool (empty = Playwright's own)."""
    return env("CHROMIUM_PATH", "")
