"""What changes when the app is on the internet instead of only on this computer."""
import os

# Render fills these in by itself. SITE_HOST is for a custom domain or another host.
HOSTS = [h for h in (os.environ.get("SITE_HOST", "").strip(), os.environ.get("RENDER_EXTERNAL_HOSTNAME", "").strip()) if h]
PUBLIC = bool(HOSTS)
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()  # optional: GitHub allows far more lookups with one

_repo = os.environ.get("RENDER_GIT_REPO_SLUG", "").strip()
SOURCE = os.environ.get("SOURCE_URL", "").strip() or (f"https://github.com/{_repo}" if _repo else "")

MAX_FILE = 10_000_000


def problem() -> str:
    """Why the app mustn't start online yet, if anything."""
    if PUBLIC and not DATABASE_URL:
        return "Set DATABASE_URL to your Neon connection string. Without it, every account would be lost when the site sleeps."
    return ""
