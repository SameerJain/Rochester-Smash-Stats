"""Pulls tournaments from start.gg into the data folder. config.toml says which ones.

    python backend/scrape.py                    finds new tournaments and pulls their brackets
    python backend/scrape.py --only "The Den"   pulls every bracket of the tournaments with "The Den" in the name again
    python backend/scrape.py --redo             pulls every bracket again

Each tournament is saved with how it was found ("found_by"):
    area     it's within the area in config.toml. there is no area search in series-only mode
    TO       it's online, and run by a TO who runs tournaments in the area
    series   its name has one of the series names in config.toml
    added    its link is in config.toml
"""

import argparse
import time
from collections import Counter

import requests

import startgg
from settings import AREA, CONFIG, DATA, EVENTS, PROJECT_SLUG, read_json, write_json


def in_the_area(when="past"):
    print(f"Searching {AREA['radius']} around {AREA['name']}")
    area = {"distanceFrom": AREA["center"], "distance": AREA["radius"]}
    return startgg.search_tournaments({"location": area}, when)


def online_from_local_tos(tournaments, when="past"):
    """Online tournaments have no address, so they only turn up through the TOs who run them. The TOs asked about are
    the ones who ran enough of these tournaments."""
    online = []
    owners = Counter(str(t["owner"]["id"]) for t in tournaments if t["owner"])
    for owner, count in owners.items():
        if count < CONFIG["scraper"]["local_to"]:
            continue
        print(f"Online tournaments by TO {owner}")
        for t in startgg.tournaments_run_by(owner, when):
            ran_it = str((t["owner"] or {}).get("id")) == owner
            if ran_it and (t["isOnline"] or not t["city"]):
                online.append(t)
    return online


def with_name(name, when="past"):
    print(f"Searching for {name}")
    # start.gg's name search is loose, so only keep real matches
    matches = startgg.search_tournaments({"name": name}, when)
    return [t for t in matches if name.lower() in t["name"].lower()]


def skipped(tournament):
    slugs = [slug.removeprefix("tournament/") for slug in CONFIG["scraper"]["skip"]]
    return tournament["slug"].removeprefix("tournament/") in slugs


def find_tournaments():
    settings = CONFIG["scraper"]
    found = {}

    def add(tournaments, found_by):
        for t in tournaments:
            if t["id"] not in found:
                found[t["id"]] = {**t, "found_by": found_by}

    if AREA:
        nearby = in_the_area()
        add(nearby, "area")
        add(online_from_local_tos(nearby), "TO")
    elif not settings["series"] and not settings["add"]:
        print("No [area] and no series listed, so there is nothing to search for.")

    for name in settings["series"]:
        add(with_name(name), "series")

    added = [startgg.tournament(slug) for slug in settings["add"]]
    add([t for t in added if t], "added")  # a link that's wrong finds nothing

    tournaments = []
    for t in sorted(found.values(), key=lambda t: t["startAt"]):
        # a bracket with one entrant never ran
        t["events"] = [e for e in t["events"] if (e["numEntrants"] or 0) >= 2]
        if t["events"] and not skipped(t):
            tournaments.append(t)

    write_json(DATA / "tournaments.json", tournaments)
    print(f"{len(tournaments)} tournaments")
    return tournaments


def find_upcoming(past):
    """Saves the tournaments still to come, for the Next event card. past is every tournament already found.

    Anyone can make a tournament with any name at any venue, and this card sits at the top of the site, so only TOs who
    have run something here before count. A new TO's first event gets no card.
    """
    print("Looking for upcoming tournaments")
    coming = []
    if AREA:
        coming += in_the_area("upcoming")
        coming += online_from_local_tos(past, "upcoming")
    for name in CONFIG["scraper"]["series"]:
        coming += with_name(name, "upcoming")

    known_tos = {t["owner"]["id"] for t in past if t["owner"]}
    days = CONFIG.get("next_event", {}).get("days", 180)
    last_day = time.time() + days * 86400
    upcoming = {}
    for t in coming:
        known = t["owner"] and t["owner"]["id"] in known_tos
        # one with none of our games up yet waits for the next run
        if known and t["events"] and t["startAt"] < last_day and not skipped(t):
            upcoming[t["id"]] = t

    soonest_first = sorted(upcoming.values(), key=lambda t: t["startAt"])
    write_json(DATA / "upcoming.json", soonest_first)
    print(f"{len(soonest_first)} coming up")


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
        find_upcoming(tournaments)

    pull_brackets(tournaments, args.only, args.redo)
    pull_locations()
    pull_character_icons()
    print("Done")


if __name__ == "__main__":
    main()
