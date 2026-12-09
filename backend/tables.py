"""Turns what scrape.py saved into tables: tournaments, brackets, placings, sets, games and people.

    python backend/tables.py    saves them all to data/rochester-smash.xlsx, to open in Excel

stats.py works out the site's numbers from these same tables, with load().

How tournaments get sorted into series:
  - a tournament's series is its name without the number, week or subtitle: "Tech Chase Tuesday #142" and
    "TPG Off-Week 3 (Online)" go in "Tech Chase Tuesday" and "TPG". config.toml can name it instead
  - two series are one when one name is inside the other and the same TO ran both, like "AGN Roc City Run Back"
    and "Roc City Run Back"
  - a series with enough tournaments gets its own page. the rest are one-offs, on the "Misc. events" page
"""

import re
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

from people import find_people
from settings import CONFIG, DATA, EVENTS, read_json

TIME_ZONE = ZoneInfo("America/New_York")
OFF_WEEK = re.compile(r"\boff[\s-]?weeks?\b", re.IGNORECASE)


# ---- series


def series_name(tournament_name):
    for text, series in CONFIG.get("series_names", {}).items():
        if text.lower() in tournament_name.lower():
            return series

    name = re.sub(r"\(.*?\)|\[.*?\]", " ", tournament_name)  # (Online), [Ultimate]
    name = re.split(r"\s[-|–—]\s|:\s", name)[0]  # subtitles after " - ", " | " or ": "
    name = re.sub(
        r"\b(off[\s-]?weeks?|online|weekly|monthly)\b", " ", name, flags=re.IGNORECASE
    )
    name = re.sub(
        r"#\s*\d+|\b\d+(st|nd|rd|th)?\b", " ", name, flags=re.IGNORECASE
    )  # #12, 12, 12th
    name = re.sub(
        r"\s+[IVXLC]+(\.[IVXLC]+)*\s*$", " ", name
    )  # roman numerals at the end, like XXVIII or IV.V
    name = re.sub(r"[\s.,#!-]+$", "", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name or tournament_name


def series_key(name):
    """ "The Den" and "den" are the same series."""
    name = re.sub(r"^the\s", "", name.lower())
    return re.sub(r"[\W_]+", "", name)


def page_slug(name):
    name = (
        name.lower().replace("+", " plus").replace("'", "").replace("’", "")
    )  # Let's ROC is lets-roc
    slug = re.sub(r"[^a-z0-9]+", "-", name)
    return slug.strip("-") or "series"


def group_series(nights):
    """Returns the nights of each series."""
    groups = {}
    for night, name in nights.series.items():
        groups.setdefault(series_key(name), []).append(night)

    def tos(key):
        return set(nights.loc[groups[key], "to_id"].dropna())

    # longest names first, so "agnroccityrunback" joins "roccityrunback" before that one is looked at
    for key in sorted(groups, key=len, reverse=True):
        shorter = [
            k
            for k in groups
            if k != key and len(k) >= 3 and k in key and tos(k) & tos(key)
        ]
        if shorter:
            groups[min(shorter, key=len)] += groups.pop(key)
    return list(groups.values())


def make_pages(nights):
    """A page for each series with enough tournaments, one for all of them together, and one for the one-offs."""
    series_pages = []
    one_offs = []
    for members in group_series(nights):
        name = nights.loc[members, "series"].value_counts().index[0]
        nights.loc[members, "series"] = name

        if nights.loc[members, "tournament"].nunique() >= CONFIG["pages"]["series_min"]:
            page = {
                "title": name,
                "slug": page_slug(name),
                "kind": "series",
                "nights": nights.loc[members],
            }
            series_pages.append(page)
        else:
            one_offs += members

    series_pages.sort(key=lambda page: -page["nights"].tournament.nunique())
    title = f"All of {CONFIG['area']['name']}"
    everything = {
        "title": title,
        "slug": "all",
        "kind": "all",
        "nights": nights.drop(one_offs),
    }
    misc = {
        "title": "Misc. events",
        "slug": "misc",
        "kind": "misc",
        "nights": nights.loc[one_offs],
    }
    return [everything, *series_pages, misc]


# ---- reading the saved data


def read_brackets(tournaments):
    """Flattens the saved start.gg data into four lists: brackets, placings, sets and games."""
    brackets, placings, sets, games = [], [], [], []

    for t in tournaments:
        date = datetime.fromtimestamp(t["startAt"], TIME_ZONE).date().isoformat()
        owner = t["owner"] or {}
        to_name = (owner.get("player") or {}).get("gamerTag") or owner.get("slug")

        for event in t["events"]:
            saved = read_json(
                EVENTS / f"{event['id']}.json", {"standings": [], "sets": []}
            )
            team_size = (event.get("teamRosterSize") or {}).get("maxPlayers") or 1
            online = t["isOnline"] if event["isOnline"] is None else event["isOnline"]

            brackets.append(
                {
                    "event": event["id"],
                    "tournament": t["id"],
                    "name": t["name"],
                    "link": f"https://www.start.gg/{t['slug']}",
                    "date": date,
                    "found_by": t.get("found_by", "area"),
                    "game": event["videogame"]["displayName"],
                    "bracket": event["name"],
                    "entrants": event["numEntrants"],
                    "singles": team_size == 1
                    and all(len(s["players"]) == 1 for s in saved["standings"]),
                    "online": bool(online),
                    "off_week": bool(OFF_WEEK.search(t["name"])),
                    "venue": t.get("venueName")
                    or (t.get("venueAddress") or "").split(",")[0]
                    or None,
                    "address": t.get("venueAddress"),
                    "lat": t.get("lat"),
                    "lng": t.get("lng"),
                    "to_id": owner.get("id"),
                    "to": to_name,
                    "to_link": f"https://www.start.gg/{owner['slug']}"
                    if owner.get("slug")
                    else None,
                }
            )

            for standing in saved["standings"]:
                for player in standing["players"]:
                    if not player["id"]:
                        continue
                    placings.append(
                        {
                            "event": event["id"],
                            "entrant": str(standing["entrant"]),
                            "seed": standing["seed"],
                            "place": standing["place"],
                            "player": str(player["id"]),
                            "tag": player["tag"],
                            "user": player["user"],
                            "date": date,
                        }
                    )

            for n, played in enumerate(saved["sets"]):
                if len(played["entrants"]) != 2:  # free-for-alls
                    continue
                set_id = f"{event['id']}-{n}"
                winner, loser = played["entrants"]
                winner_score, loser_score = played["scores"]
                if str(played["winner"]) != str(winner):
                    winner, loser = loser, winner
                    winner_score, loser_score = loser_score, winner_score

                sets.append(
                    {
                        "event": event["id"],
                        "set": set_id,
                        "winner": str(winner),
                        "loser": str(loser),
                        "winner_score": winner_score,
                        "loser_score": loser_score,
                        "dq": -1 in played["scores"],
                    }
                )
                for g, game in enumerate(played["games"]):
                    for entrant, character in game["chars"].items():
                        games.append(
                            {
                                "event": event["id"],
                                "set": set_id,
                                "game": f"{set_id}-{g}",
                                "entrant": str(entrant),
                                "character": character,
                                "won": str(game["winner"]) == str(entrant),
                            }
                        )

    return brackets, placings, sets, games


def load():
    brackets, placings, sets, games = read_brackets(
        read_json(DATA / "tournaments.json", [])
    )
    person_of, people, merges = find_people(placings)

    brackets = pd.DataFrame(brackets)
    placings = pd.DataFrame(placings)
    placings["person"] = placings.player.map(person_of)
    people = pd.DataFrame(people).set_index("person")

    # sets and games only get tied to a person in singles. in doubles an entrant is two people
    singles = set(brackets.event[brackets.singles])
    seats = placings.drop_duplicates(["event", "entrant"]).set_index(
        ["event", "entrant"]
    )

    def who_sat(table, entrant_column):
        seat = seats.reindex(
            pd.MultiIndex.from_arrays([table.event, table[entrant_column]])
        )
        return seat.person.to_numpy(), seat.seed.to_numpy()

    sets = pd.DataFrame(
        sets,
        columns=[
            "event",
            "set",
            "winner",
            "loser",
            "winner_score",
            "loser_score",
            "dq",
        ],
    )
    sets = sets[sets.event.isin(singles)].copy()
    sets["winner_person"], sets["winner_seed"] = who_sat(sets, "winner")
    sets["loser_person"], sets["loser_seed"] = who_sat(sets, "loser")
    sets = sets.dropna(subset=["winner_person", "loser_person"])

    games = pd.DataFrame(
        games, columns=["event", "set", "game", "entrant", "character", "won"]
    )
    games = games[games.event.isin(singles)].copy()
    games["person"], _ = who_sat(games, "entrant")
    games = games.dropna(subset=["person"])

    # a night is one game at one tournament. its main bracket is its biggest one called singles. side events like
    # squad strike and redemption are one player each too, but never called that. a night without one uses its
    # biggest singles bracket
    brackets["night"] = brackets.tournament.astype(str) + "-" + brackets.game
    brackets["series"] = brackets.name.map(series_name)
    side_event = brackets.bracket.str.contains("redemption|amateur|ladder", case=False)
    brackets["called_singles"] = (
        brackets.bracket.str.contains("singles", case=False) & ~side_event
    )
    best_first = brackets[brackets.singles].sort_values(
        ["called_singles", "entrants"], ascending=False
    )
    main_brackets = best_first.drop_duplicates("night")
    brackets["main"] = brackets.event.isin(main_brackets.event)

    attendance = placings.merge(brackets[["event", "night"]], on="event")[
        ["night", "person"]
    ].drop_duplicates()
    winners = (
        placings[placings.place == 1].drop_duplicates("event").set_index("event").person
    )

    nights = brackets.drop_duplicates("night").set_index("night")
    nights = nights[
        [
            "tournament",
            "name",
            "link",
            "date",
            "found_by",
            "game",
            "off_week",
            "series",
            "venue",
            "address",
            "lat",
            "lng",
            "to_id",
            "to",
            "to_link",
            "online",
        ]
    ].copy()
    nights["main"] = main_brackets.set_index("night").event
    nights["online"] = (
        nights.main.map(brackets.set_index("event").online)
        .fillna(nights.online)
        .astype(bool)
    )
    # brackets not pulled yet count their entrants instead
    entrants = brackets.groupby("night").entrants.max()
    nights["players"] = (
        attendance.groupby("night")
        .size()
        .reindex(nights.index)
        .fillna(entrants)
        .astype(int)
    )
    nights["winner"] = nights.main.map(winners)

    pages = make_pages(nights)
    brackets["series"] = brackets.night.map(nights.series)
    nights["page"] = "Misc. events"
    for page in pages[1:-1]:
        nights.loc[page["nights"].index, "page"] = page["title"]

    return SimpleNamespace(
        brackets=brackets,
        placings=placings,
        sets=sets,
        games=games,
        nights=nights,
        attendance=attendance,
        winners=winners,
        people=people,
        merges=pd.DataFrame(merges),
        pages=pages,
        locations=read_json(DATA / "locations.json", {}),
        places=read_json(DATA / "places.json", {}),
        icons=read_json(DATA / "characters.json", {}),
    )


def save(t):
    """Every table, with plain column names, in data/rochester-smash.xlsx."""
    name = t.people.name

    tournaments = (
        t.nights.groupby("tournament")
        .agg(
            Tournament=("name", "first"),
            Link=("link", "first"),
            Date=("date", "first"),
            Found_by=("found_by", "first"),
            Series=("series", "first"),
            Page=("page", "first"),
            Games=("game", ", ".join),
            Online=("online", "any"),
            Venue=("venue", "first"),
            TO=("to", "first"),
        )
        .sort_values("Date", ascending=False)
        .rename(columns={"Found_by": "Found by"})
    )

    brackets = t.brackets.rename(
        columns={
            "event": "Event ID",
            "name": "Tournament",
            "date": "Date",
            "game": "Game",
            "bracket": "Bracket",
            "entrants": "Entrants",
            "singles": "Singles",
            "main": "Main bracket",
            "online": "Online",
            "off_week": "Off week",
        }
    )
    brackets = brackets[
        [
            "Event ID",
            "Tournament",
            "Date",
            "Game",
            "Bracket",
            "Entrants",
            "Singles",
            "Main bracket",
            "Online",
            "Off week",
        ]
    ]

    placings = t.placings.assign(Person=t.placings.person.map(name)).rename(
        columns={
            "event": "Event ID",
            "seed": "Seed",
            "place": "Place",
            "player": "Player ID",
            "tag": "Tag",
        }
    )[["Event ID", "Place", "Seed", "Tag", "Player ID", "Person"]]

    sets = t.sets.assign(
        Winner=t.sets.winner_person.map(name), Loser=t.sets.loser_person.map(name)
    ).rename(
        columns={
            "event": "Event ID",
            "winner_score": "Winner score",
            "loser_score": "Loser score",
            "dq": "DQ",
        }
    )[["Event ID", "Winner", "Winner score", "Loser", "Loser score", "DQ"]]

    games = t.games.assign(Player=t.games.person.map(name)).rename(
        columns={
            "event": "Event ID",
            "set": "Set",
            "character": "Character",
            "won": "Won",
        }
    )[["Event ID", "Set", "Player", "Character", "Won"]]

    people = t.people.rename(
        columns={"name": "Name", "link": "start.gg", "player_ids": "Player IDs"}
    )
    people = people[["Name", "start.gg", "Player IDs"]]

    sheets = {
        "Tournaments": tournaments,
        "Brackets": brackets,
        "Placings": placings,
        "Singles sets": sets,
        "Games": games,
        "People": people,
        "Merged accounts": t.merges,
    }
    with pd.ExcelWriter(DATA / "rochester-smash.xlsx") as book:
        for sheet, table in sheets.items():
            table.to_excel(
                book, sheet_name=sheet, index=sheet in ("Tournaments", "People")
            )
    print("Saved data/rochester-smash.xlsx")


if __name__ == "__main__":
    save(load())
