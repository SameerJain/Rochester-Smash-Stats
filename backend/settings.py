"""Where everything lives, and the two settings files a person edits: config.toml and people.toml."""

import json
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"  # what the scraper pulls from start.gg
EVENTS = DATA / "events"  # one file per bracket
SITE_DATA = ROOT / "site" / "data"  # what the site reads

CONFIG = tomllib.loads((ROOT / "config.toml").read_text(encoding="utf-8"))
PEOPLE = tomllib.loads((ROOT / "people.toml").read_text(encoding="utf-8"))


def read_json(file, fallback):
    return json.loads(file.read_text(encoding="utf-8")) if file.exists() else fallback


def write_json(file, data):
    file.write_text(json.dumps(data), encoding="utf-8")
