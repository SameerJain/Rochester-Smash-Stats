"""Where everything lives, and the two settings files a person edits: config.toml and people.toml."""

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"  # what the scraper pulls from start.gg
EVENTS = DATA / "events"  # one file per bracket
SITE_DATA = ROOT / "site" / "data"  # what the site reads

CONFIG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
PEOPLE = tomllib.loads((ROOT / "people.toml").read_text(encoding="utf-8"))


def slugify(name):
    """A name turned into a file-friendly slug: "Tech Chase Tuesday" becomes "tech-chase-tuesday"."""
    name = (
        name.lower().replace("+", " plus").replace("'", "").replace("’", "")
    )
    slug = re.sub(r"[^a-z0-9]+", "-", name)
    return slug.strip("-") or "series"


# The display name for the whole project. Older configs only have [area], so fall back to that.
PROJECT_NAME = (
    CONFIG.get("project", {}).get("name")
    or CONFIG.get("area", {}).get("name")
    or "Smash Bros Tournament Series Highlighter"
)
PROJECT_SLUG = slugify(PROJECT_NAME)

# Where to search, or None when this project only follows named series. Deleting the whole
# [area] section from config.toml turns the area search off.
AREA = CONFIG.get("area") or None

# The workbook with every table, for looking at in Excel. Its name follows the project name,
# so renaming the project renames this file.
TABLES_FILE = DATA / f"{PROJECT_SLUG}.xlsx"


def read_json(file, fallback):
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else fallback


def write_json(file, data):
    file.write_text(json.dumps(data), encoding="utf-8")
