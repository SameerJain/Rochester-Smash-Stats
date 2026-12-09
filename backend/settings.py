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

# the name on the site and on the workbook in data/. older configs only have [area]
PROJECT_NAME = (
    CONFIG.get("project", {}).get("name")
    or CONFIG.get("area", {}).get("name")
    or "Smash Bros Tournament Series Highlighter"
)


def slugify(name):
    name = name.lower().replace("+", " plus").replace("'", "").replace("’", "")
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-") or "series"


PROJECT_SLUG = slugify(PROJECT_NAME)

# where to search, or nothing when this project only follows named series
AREA = CONFIG.get("area") or None

# the workbook with every table, for looking at in Excel
TABLES_FILE = DATA / f"{PROJECT_SLUG}.xlsx"


def read_json(file, fallback):
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else fallback


def write_json(file, data):
    file.write_text(json.dumps(data), encoding="utf-8")
