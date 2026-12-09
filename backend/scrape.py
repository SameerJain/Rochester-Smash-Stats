"""Pulls tournaments from start.gg into the data folder. config.toml says which ones.

    python backend/scrape.py                    finds new tournaments and pulls their brackets
    python backend/scrape.py --only "The Den"   pulls every bracket of the tournaments with "The Den" in the name again
    python backend/scrape.py --redo             pulls every bracket again

Each tournament is saved with how it was found ("found_by"):
    area     it is inside the area in config.toml. There is no area search in series-only mode.
    TO       it is online, and run by a TO who runs tournaments in the area
    series   its name holds one of the series names in config.toml. This is the whole search in series-only mode.
    added    its link is in config.toml
"""

import argparse
import time
from collections import Counter

import requests

import startgg
from settings import AREA, CONFIG, DATA, EVENTS, PROJECT_SLUG, read_json, write_json


def find_tournaments():
    settings = CONFIG["scraper"]
    found = {}

    def add(tournaments, found_by):
        for tournament in tournaments:
            if tournament["id"] not in found:
                found[tournament["id"]] = {**tournament, "found_by": found_by}

    nearby = []
    if AREA:
        print(f"Searching {AREA['radius']} around {AREA['name']}")
        nearby = startgg.search_tournaments(
            {"location": {"distanceFrom": AREA["center"], "distance": AREA["radius"]}}
        )
        add(nearby, "area")

        # online tournaments have no address, so they only turn up through the TOs who run them
        tournaments_by_owner = Counter(str(t["owner"]["id"]) for t in nearby if t["owner"])
        for owner, count in tournaments_by_owner.items():
            if count < settings["local_to"]:
                continue
            print(f"Online tournaments by TO {owner}")
            online = []
            for tournament in startgg.tournaments_run_by(owner):
                ran_it = str((tournament["owner"] or {}).get("id")) == owner
                if ran_it and (tournament["isOnline"] or not tournament["city"]):
                    online.append(tournament)
            add(online, "TO")
    elif not settings["series"] and not settings["add"]:
        print("No [area] and no series listed, so there is nothing to search for.")
        print("List series names under scraper.series in config.toml, or add an [area] section back.")

    for name in settings["series"]:
        print(f"Searching for {name}")
        # start.gg's name search is loose, so only keep real matches
        matches = [
            t
            for t in startgg.search_tournaments({"name": name})
            if name.lower() in t["name"].lower()
        ]
        add(matches, "series")

    added = [startgg.tournament(slug) for slug in settings["add"]]
    add([t for t in added if t], "added")  # a link that's wrong finds nothing

    skipped = {slug.removeprefix("tournament/") for slug in settings["skip"]}
    tournaments = []
    for t in sorted(found.values(), key=lambda t: t["startAt"]):
        # a bracket with one entrant never ran
        t["events"] = [e for e in t["events"] if (e["numEntrants"] or 0) >= 2]
        if t["events"] and t["slug"].removeprefix("tournament/") not in skipped:
            tournaments.append(t)

    write_json(DATA / "tournaments.json", tournaments)
    print(f"{len(tournaments)} tournaments")
    return tournaments


def needs_pulling(tournament, event, only, redo):
    if only:
        return only.lower() in tournament["name"].lower()
    if redo or not (EVENTS / f"{event['id']}.json").exists():
        return True
    # a TO can still fix a new bracket's results, so those get pulled again
    days_old = (time.time() - tournament["startAt"]) / 86400
    return days_old < CONFIG["scraper"]["recheck_days"]


def pull_brackets(tournaments, only=None, redo=False):
    todo = []
    for t in tournaments:
        for event in t["events"]:
            if needs_pulling(t, event, only, redo):
                todo.append((t, event))

    for i, (t, event) in enumerate(todo, 1):
        print(f"Bracket {i} of {len(todo)}: {t['name']}, {event['name']}")
        try:
            bracket = {
                "standings": startgg.standings(event["id"]),
                "sets": startgg.sets(event["id"]),
            }
        except RuntimeError as error:
            print(f"  skipped, will try again next run: {error}")
            continue
        write_json(EVENTS / f"{event['id']}.json", bracket)


def place_names(location):
    """A hometown, then its state, then its country, as names a map can look up."""
    city = location.get("city")
    state = location.get("state")
    country = location.get("country")
    if not country:
        return []

    names = []
    if city:
        names.append(", ".join(part for part in (city, state, country) if part))
    if state:
        names.append(f"{state}, {country}")
    names.append(country)
    return names


def pull_locations():
    """The location on each player's start.gg profile, and where each of those places is, from OpenStreetMap."""
    locations = read_json(DATA / "locations.json", {})

    users = set()
    for file in EVENTS.glob("*.json"):
        for entrant in read_json(file, {})["standings"]:
            for player in entrant["players"]:
                if player["user"]:
                    users.add(player["user"])

    new_users = sorted(users - locations.keys())
    for start in range(0, len(new_users), 50):
        print(f"Locations {start + 1} of {len(new_users)}")
        locations.update(startgg.locations(new_users[start : start + 50]))
        write_json(DATA / "locations.json", locations)

    places = read_json(DATA / "places.json", {})
    names = set()
    for location in locations.values():
        names.update(place_names(location))
    missing = sorted(names - places.keys())

    for i, name in enumerate(missing):
        if i % 50 == 0:
            print(f"Places {i + 1} of {len(missing)}")
        time.sleep(1)  # OpenStreetMap allows one request a second
        try:
            response = requests.get(
                "https://nominatim.openstreetmap.org/search",
                params={"q": name, "format": "json", "limit": 1},
                headers={"User-Agent": PROJECT_SLUG},
                timeout=30,
            )
            response.raise_for_status()
            answer = response.json()
        except (requests.RequestException, ValueError):
            # usually OpenStreetMap asking us to slow down, so stop here. the next run looks up the rest
            print(
                f"  OpenStreetMap stopped answering, {len(missing) - i} places are left for the next run"
            )
            break
        places[name] = (
            {"lat": float(answer[0]["lat"]), "lng": float(answer[0]["lon"])}
            if answer
            else None
        )
        write_json(DATA / "places.json", places)


def pull_character_icons():
    icons = {}
    for game_id in startgg.GAMES:
        name, game_icons = startgg.character_icons(game_id)
        icons[name] = game_icons
    write_json(DATA / "characters.json", icons)


def main(args=None):
    parser = argparse.ArgumentParser(
        description="Pull tournaments from start.gg into the data folder."
    )
    parser.add_argument(
        "--only",
        metavar="NAME",
        help="pull the brackets of tournaments with this in the name again",
    )
    parser.add_argument("--redo", action="store_true", help="pull every bracket again")
    args = parser.parse_args(args)

    startgg.log_in()
    EVENTS.mkdir(parents=True, exist_ok=True)
    if args.only:
        tournaments = read_json(DATA / "tournaments.json", [])
    else:
        tournaments = find_tournaments()

    pull_brackets(tournaments, args.only, args.redo)
    pull_locations()
    pull_character_icons()
    print("Done")


if __name__ == "__main__":
    main()
