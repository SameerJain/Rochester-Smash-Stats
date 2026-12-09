"""Turns what scrape.py saved into tables: tournaments, brackets, placings, sets, games and people.

    python backend/tables.py    saves them all to the workbook in data/, to open in Excel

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
from settings import (
    AREA,
    CONFIG,
    DATA,
    EVENTS,
    PROJECT_NAME,
    PROJECT_SLUG,
    TABLES_FILE,
    read_json,
    slugify,
)


TIME_ZONE = ZoneInfo("America/New_York")
OFF_WEEK = re.compile(r"\boff[\s-]?weeks?\b", re.IGNORECASE)


# ---- series


def series_name(tournament_name):
    """The series a tournament belongs to, from its name."""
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
    """Two spellings of one series share a key: "The Den" and "den" are the same."""
    name = re.sub(r"^the\s", "", name.lower())
    return re.sub(r"[\W_]+", "", name)


def page_slug(name):
    """A series name turned into a file-friendly slug."""
    return slugify(name)


def group_series(events):
    """The events of each series, grouped by similar names from the same TO."""
    groups = {}
    for event_id, name in events.series.items():
        groups.setdefault(series_key(name), []).append(event_id)

    def organizers(key):
        return set(events.loc[groups[key], "to_id"].dropna())

    # longest names first, so "agnroccityrunback" joins "roccityrunback" before that one is looked at
    for key in sorted(groups, key=len, reverse=True):
        shorter = [
            other
            for other in groups
            if other != key and len(other) >= 3 and other in key and organizers(key) & organizers(other)
        ]
        if shorter:
            groups[min(shorter, key=len)] += groups.pop(key)
    return list(groups.values())


def all_events_title():
    """The title of the page that holds everything."""
    if AREA and AREA.get("name"):
        return f"All of {AREA['name']}"
    return PROJECT_NAME


def make_pages(events):
    """A page for each series with enough tournaments, one for all of them together, and one for the one-offs."""
    series_pages = []
    one_offs = []
    for members in group_series(events):
        name = events.loc[members, "series"].value_counts().index[0]
        events.loc[members, "series"] = name

        if events.loc[members, "tournament_id"].nunique() >= CONFIG["pages"]["series_min"]:
            page = {
                "title": name,
                "slug": page_slug(name),
                "kind": "series",
                "events": events.loc[members],
            }
            series_pages.append(page)
        else:
            one_offs += members

    series_pages.sort(key=lambda page: -page["events"].tournament_id.nunique())
    everything = {
        "title": all_events_title(),
        "slug": "all",
        "kind": "all",
        "events": events.drop(one_offs),
    }
    misc = {
        "title": "Misc. events",
        "slug": "misc",
        "kind": "misc",
        "events": events.loc[one_offs],
    }
    return [everything, *series_pages, misc]


# ---- reading the saved data


def read_brackets(tournaments):
    """The saved start.gg data flattened into four lists: brackets, placings, sets and games.

    An event is one game at one tournament. A bracket is one start.gg bracket inside an event,
    like Ultimate Singles inside Ultimate at Tech Chase Tuesday #142.
    """
    brackets, placings, sets, games = [], [], [], []

    for tournament in tournaments:
        date = datetime.fromtimestamp(tournament["startAt"], TIME_ZONE).date().isoformat()
        owner = tournament["owner"] or {}
        to_name = (owner.get("player") or {}).get("gamerTag") or owner.get("slug")

        for bracket in tournament["events"]:
            saved = read_json(
                EVENTS / f"{bracket['id']}.json", {"standings": [], "sets": []}
            )
            team_size = (bracket.get("teamRosterSize") or {}).get("maxPlayers") or 1
            online = tournament["isOnline"] if bracket["isOnline"] is None else bracket["isOnline"]

            brackets.append(
                {
                    "bracket_id": bracket["id"],
                    "tournament_id": tournament["id"],
                    "tournament_name": tournament["name"],
                    "link": f"https://www.start.gg/{tournament['slug']}",
                    "date": date,
                    "found_by": tournament.get("found_by", "area"),
                    "game": bracket["videogame"]["displayName"],
                    "bracket_name": bracket["name"],
                    "entrants": bracket["numEntrants"],
                    "singles": team_size == 1
                    and all(len(s["players"]) == 1 for s in saved["standings"]),
                    "online": bool(online),
                    "off_week": bool(OFF_WEEK.search(tournament["name"])),
                    "venue": tournament.get("venueName")
                    or (tournament.get("venueAddress") or "").split(",")[0]
                    or None,
                    "address": tournament.get("venueAddress"),
                    "lat": tournament.get("lat"),
                    "lng": tournament.get("lng"),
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
                            "bracket_id": bracket["id"],
                            "entrant": str(standing["entrant"]),
                            "seed": standing["seed"],
                            "place": standing["place"],
                            "player": str(player["id"]),
                            "tag": player["tag"],
                            "user": player["user"],
                            "date": date,
                        }
                    )

            for number, played in enumerate(saved["sets"]):
                if len(played["entrants"]) != 2:  # free-for-alls
                    continue
                set_id = f"{bracket['id']}-{number}"
                winner, loser = played["entrants"]
                winner_score, loser_score = played["scores"]
                if str(played["winner"]) != str(winner):
                    winner, loser = loser, winner
                    winner_score, loser_score = loser_score, winner_score

                sets.append(
                    {
                        "bracket_id": bracket["id"],
                        "set": set_id,
                        "winner": str(winner),
                        "loser": str(loser),
                        "winner_score": winner_score,
                        "loser_score": loser_score,
                        "dq": -1 in played["scores"],
                    }
                )
                for game_number, game in enumerate(played["games"]):
                    for entrant, character in game["chars"].items():
                        games.append(
                            {
                                "bracket_id": bracket["id"],
                                "set": set_id,
                                "game": f"{set_id}-{game_number}",
                                "entrant": str(entrant),
                                "character": character,
                                "won": str(game["winner"]) == str(entrant),
                            }
                        )

    return brackets, placings, sets, games


def load():
    """Every table the site needs, plus the pages the site shows."""
    brackets, placings, sets, games = read_brackets(
        read_json(DATA / "tournaments.json", [])
    )
    person_of, people, merges = find_people(placings)

    brackets = pd.DataFrame(brackets)
    placings = pd.DataFrame(placings)
    placings["person"] = placings.player.map(person_of)
    people = pd.DataFrame(people).set_index("person")

    # sets and games only get tied to a person in singles. in doubles an entrant is two people
    singles = set(brackets.bracket_id[brackets.singles])
    seats = placings.drop_duplicates(["bracket_id", "entrant"]).set_index(
        ["bracket_id", "entrant"]
    )

    def who_sat(table, entrant_column):
        seat = seats.reindex(
            pd.MultiIndex.from_arrays([table.bracket_id, table[entrant_column]])
        )
        return seat.person.to_numpy(), seat.seed.to_numpy()

    sets = pd.DataFrame(
        sets,
        columns=[
            "bracket_id",
            "set",
            "winner",
            "loser",
            "winner_score",
            "loser_score",
            "dq",
        ],
    )
    sets = sets[sets.bracket_id.isin(singles)].copy()
    sets["winner_person"], sets["winner_seed"] = who_sat(sets, "winner")
    sets["loser_person"], sets["loser_seed"] = who_sat(sets, "loser")
    sets = sets.dropna(subset=["winner_person", "loser_person"])

    games = pd.DataFrame(
        games, columns=["bracket_id", "set", "game", "entrant", "character", "won"]
    )
    games = games[games.bracket_id.isin(singles)].copy()
    games["person"], _ = who_sat(games, "entrant")
    games = games.dropna(subset=["person"])

    # an event is one game at one tournament. its main bracket is its biggest one called singles. side events like
    # squad strike and redemption are one player each too, but never called that. an event without one uses its
    # biggest singles bracket
    brackets["event"] = brackets.tournament_id.astype(str) + "-" + brackets.game
    brackets["series"] = brackets.tournament_name.map(series_name)
    side_event = brackets.bracket_name.str.contains("redemption|amateur|ladder", case=False)
    brackets["called_singles"] = (
        brackets.bracket_name.str.contains("singles", case=False) & ~side_event
    )
    best_first = brackets[brackets.singles].sort_values(
        ["called_singles", "entrants"], ascending=False
    )
    main_brackets = best_first.drop_duplicates("event")
    brackets["is_main"] = brackets.bracket_id.isin(main_brackets.bracket_id)

    attendance = placings.merge(brackets[["bracket_id", "event"]], on="bracket_id")[
        ["event", "person"]
    ].drop_duplicates()
    winners = (
        placings[placings.place == 1].drop_duplicates("bracket_id").set_index("bracket_id").person
    )

    events = brackets.drop_duplicates("event").set_index("event")
    events = events[
        [
            "tournament_id",
            "tournament_name",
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
    events["main_bracket"] = main_brackets.set_index("event").bracket_id
    events["online"] = (
        events.main_bracket.map(brackets.set_index("bracket_id").online)
        .fillna(events.online)
        .astype(bool)
    )
    # brackets not pulled yet count their entrants instead
    entrants = brackets.groupby("event").entrants.max()
    events["players"] = (
        attendance.groupby("event")
        .size()
        .reindex(events.index)
        .fillna(entrants)
        .astype(int)
    )
    events["winner"] = events.main_bracket.map(winners)

    pages = make_pages(events)
    brackets["series"] = brackets.event.map(events.series)
    events["page"] = "Misc. events"
    for page in pages[1:-1]:
        events.loc[page["events"].index, "page"] = page["title"]

    return SimpleNamespace(
        brackets=brackets,
        placings=placings,
        sets=sets,
        games=games,
        events=events,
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
    """Every table, with plain column names, in the workbook in data/."""
    name = t.people.name

    tournaments = (
        t.events.groupby("tournament_id")
        .agg(
            Tournament=("tournament_name", "first"),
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
            "bracket_id": "Bracket ID",
            "tournament_name": "Tournament",
            "date": "Date",
            "game": "Game",
            "bracket_name": "Bracket",
            "entrants": "Entrants",
            "singles": "Singles",
            "is_main": "Main bracket",
            "online": "Online",
            "off_week": "Off week",
        }
    )
    brackets = brackets[
        [
            "Bracket ID",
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
            "bracket_id": "Bracket ID",
            "seed": "Seed",
            "place": "Place",
            "player": "Player ID",
            "tag": "Tag",
        }
    )[["Bracket ID", "Place", "Seed", "Tag", "Player ID", "Person"]]

    sets = t.sets.assign(
        Winner=t.sets.winner_person.map(name), Loser=t.sets.loser_person.map(name)
    ).rename(
        columns={
            "bracket_id": "Bracket ID",
            "winner_score": "Winner score",
            "loser_score": "Loser score",
            "dq": "DQ",
        }
    )[["Bracket ID", "Winner", "Winner score", "Loser", "Loser score", "DQ"]]

    games = t.games.assign(Player=t.games.person.map(name)).rename(
        columns={
            "bracket_id": "Bracket ID",
            "set": "Set",
            "character": "Character",
            "won": "Won",
        }
    )[["Bracket ID", "Set", "Player", "Character", "Won"]]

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
    with pd.ExcelWriter(TABLES_FILE) as book:
        for sheet, table in sheets.items():
            table.to_excel(
                book, sheet_name=sheet, index=sheet in ("Tournaments", "People")
            )
    print(f"Saved {TABLES_FILE.relative_to(TABLES_FILE.parents[1])}")

    # the old Rochester-only workbook stays behind after a rename. remove it so it cannot be confused.
    old_file = DATA / "rochester-smash.xlsx"
    if old_file != TABLES_FILE and old_file.exists():
        old_file.unlink()
        print(f"Removed {old_file.name}, renamed to {TABLES_FILE.name}")


if __name__ == "__main__":
    save(load())
