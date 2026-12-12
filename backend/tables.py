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
from ratings import pregame_chances
from settings import (
    AREA,
    CONFIG,
    DATA,
    EVENTS,
    PROJECT_NAME,
    TABLES_FILE,
    read_json,
    slugify,
)

TIME_ZONE = ZoneInfo("America/New_York")
OFF_WEEK = re.compile(r"\boff[\s-]?weeks?\b", re.IGNORECASE)

# start.gg's names, as the site shows them. PM and Project+ are one game here
GAME_NAMES = {
    "Super Smash Bros.": "Smash 64",
    "PM": "P+/PM",
    "Project+": "P+/PM",
}


def game_name(name):
    return GAME_NAMES.get(name, name)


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


ROMAN_NUMERAL = re.compile(r"\b(?=[CLXVI]+\b)C{0,3}(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})\b")
ROMAN_VALUES = {"C": 100, "L": 50, "X": 10, "V": 5, "I": 1}


def roman_number(numeral):
    total = 0
    for letter, following in zip(numeral, [*numeral[1:], None]):
        value = ROMAN_VALUES[letter]
        # a smaller letter before a bigger one is taken away, like the I in IV
        if following and ROMAN_VALUES[following] > value:
            total -= value
        else:
            total += value
    return total


def number_in_name(tournament_name):
    """The number a TO gave a tournament: 142 in "Tech Chase Tuesday #142", 3 in "The Den 3", 23 in "The Hive XXIII"."""
    hashed = re.search(r"#\s*(\d+)", tournament_name)
    if hashed:
        return int(hashed[1])

    # a plain number only counts before the subtitle, so "Frame One: a Melee, PM, and 64 tournament" isn't 64.
    # longer ones are years, and one after a $ is the prize
    title = re.split(r"\s[-|–—]\s|:\s", tournament_name)[0]
    plain = re.search(r"(?<![$\d.])\b(\d{1,3})\b(?!\.\d)", title)
    if plain:
        return int(plain[1])

    roman = ROMAN_NUMERAL.search(tournament_name)
    return roman_number(roman[0]) if roman else None


def number_events(events):
    """The number of each tournament in its series, for series that number theirs. One with no number in its name, like
    a finale, is one past the one before it. The numbers are what TOs typed, so a repeated #3 stays a repeated #3.
    Off weeks are left out, since many have a count of their own."""
    numbers = pd.Series(pd.NA, index=events.index, dtype="Int64")
    for _, series in events[~events.off_week].groupby("series"):
        tournaments = series.drop_duplicates("tournament").sort_values("date", kind="stable")
        typed = tournaments.name.map(number_in_name)
        if typed.notna().sum() < max(2, len(typed) / 2):
            continue

        number_of = {}
        last = 0
        for tournament, number in zip(tournaments.tournament, typed):
            last = last + 1 if pd.isna(number) else int(number)
            number_of[tournament] = last
        numbers[series.index] = series.tournament.map(number_of).to_numpy()
    return numbers


def page_slug(name):
    return slugify(name)  # Let's ROC is lets-roc


def group_series(events):
    """Returns the events of each series."""
    groups = {}
    for event, name in events.series.items():
        groups.setdefault(series_key(name), []).append(event)

    def tos(key):
        return set(events.loc[groups[key], "to_id"].dropna())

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


def combined_page(events, one_offs):
    """The combined page from config.toml, or None when there is no combined page or it would be empty.

    "all" is every series with its own page, a list of series names is just those series
    together, and false leaves it out.
    """
    combined = CONFIG["pages"].get("combined", "all")
    if not combined:
        return None

    if combined == "all":
        if AREA and AREA.get("name"):
            title = f"All of {AREA['name']}"
        else:
            title = PROJECT_NAME
        combined_events = events.drop(one_offs)
    else:
        title = "Combined series"
        combined_events = events[events.series.isin(combined)]

    if not len(combined_events):
        return None
    return {
        "title": title,
        "slug": "all",
        "kind": "all",
        "events": combined_events,
    }


def make_pages(events):
    """A page for each series with enough tournaments, the combined page from config.toml, and one for the one-offs."""
    series_pages = []
    one_offs = []
    for members in group_series(events):
        name = events.loc[members, "series"].value_counts().index[0]
        events.loc[members, "series"] = name

        if events.loc[members, "tournament"].nunique() >= CONFIG["pages"]["series_min"]:
            page = {
                "title": name,
                "slug": page_slug(name),
                "kind": "series",
                "events": events.loc[members],
            }
            series_pages.append(page)
        else:
            one_offs += members

    series_pages.sort(key=lambda page: -page["events"].tournament.nunique())

    pages = []
    combined = combined_page(events, one_offs)
    if combined:
        pages.append(combined)

    misc = {
        "title": "Misc. events",
        "slug": "misc",
        "kind": "misc",
        "events": events.loc[one_offs],
    }
    return [*pages, *series_pages, misc]


# ---- reading the saved data


def venue_of(t):
    """A tournament's venue, or the start of its address when the TO left the name out."""
    return t.get("venueName") or (t.get("venueAddress") or "").split(",")[0] or None


def bracket_row(t, event, saved, date, owner, to_name):
    """One bracket's row in the Brackets table, from its tournament and its saved data."""
    team_size = (event.get("teamRosterSize") or {}).get("maxPlayers") or 1
    online = t["isOnline"] if event["isOnline"] is None else event["isOnline"]
    return {
        "bracket": event["id"],
        "tournament": t["id"],
        "name": t["name"],
        "link": f"https://www.start.gg/{t['slug']}",
        "date": date,
        "found_by": t.get("found_by", "area"),
        "game": game_name(event["videogame"]["displayName"]),
        "bracket_name": event["name"],
        "entrants": event["numEntrants"],
        "singles": team_size == 1
        and all(len(s["players"]) == 1 for s in saved["standings"]),
        "online": bool(online),
        "off_week": bool(OFF_WEEK.search(t["name"])),
        "venue": venue_of(t),
        "address": t.get("venueAddress"),
        "lat": t.get("lat"),
        "lng": t.get("lng"),
        "to_id": owner.get("id"),
        "to": to_name,
        "to_link": f"https://www.start.gg/{owner['slug']}"
        if owner.get("slug")
        else None,
    }


def read_placings(saved, event, date, placings):
    """Adds one bracket's placings to the list. an entry typed in by hand has no player id and is left out."""
    for standing in saved["standings"]:
        for player in standing["players"]:
            if not player["id"]:
                continue
            placings.append(
                {
                    "bracket": event["id"],
                    "entrant": str(standing["entrant"]),
                    "seed": standing["seed"],
                    "place": standing["place"],
                    "player": str(player["id"]),
                    "tag": player["tag"],
                    "user": player["user"],
                    "date": date,
                }
            )


def read_sets_and_games(saved, event, sets, games):
    """Adds one bracket's sets, and the games in them, to the lists."""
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
                "bracket": event["id"],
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
                        "bracket": event["id"],
                        "set": set_id,
                        "game": f"{set_id}-{g}",
                        "entrant": str(entrant),
                        "character": character,
                        "won": str(game["winner"]) == str(entrant),
                    }
                )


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
            row = bracket_row(t, event, saved, date, owner, to_name)
            brackets.append(row)
            read_placings(saved, event, date, placings)
            read_sets_and_games(saved, event, sets, games)

    return brackets, placings, sets, games


def doubles_teams(placings, doubles_brackets):
    """Each doubles entry with its team: the ids of its two people, lowest first, so a team is the same one however
    it signed up. An entry with a partner start.gg doesn't know, or with more than two people, is left out."""
    entries = placings[placings.bracket.isin(doubles_brackets)]
    entries = entries.drop_duplicates(["bracket", "entrant", "person"])
    entries = entries.sort_values("person")
    teams = entries.groupby(["bracket", "entrant"], as_index=False).agg(
        team=("person", tuple), place=("place", "first"), date=("date", "first")
    )
    return teams[teams.team.map(len) == 2].reset_index(drop=True)


def doubles_sets(sets, teams):
    """The sets between two of those teams, without disqualifications."""
    team_of = teams.set_index(["bracket", "entrant"]).team
    table = sets[~sets.dq].copy()
    for side in ["winner", "loser"]:
        table = table.join(team_of.rename(f"{side}_team"), on=["bracket", side])
    return table.dropna(subset=["winner_team", "loser_team"])


def add_chances(sets, brackets):
    """Each set with its winner's chance beforehand. Only normal singles has one, not side events or anything where
    the characters weren't the players' choice."""
    odd_rules = brackets.bracket_name.str.contains(
        "squad strike|random|magic hat|reverse mains", case=False
    )
    normal = brackets[(brackets.main | brackets.called_singles) & ~odd_rules]
    rated = sets[~sets.dq].merge(
        normal[["bracket", "game", "date"]], on="bracket", how="inner"
    )
    rated = rated.set_index("set")
    return sets.join(pregame_chances(rated), on="set")


def read_upcoming(tournaments, page_of):
    """The tournaments still to come, with the page each one's series has. page_of is a dict of series_key to page."""
    rows = []
    for t in tournaments:
        starts = datetime.fromtimestamp(t["startAt"], TIME_ZONE)
        # midnight is what start.gg saves when a TO hasn't picked a time yet
        time_set = (starts.hour, starts.minute) != (0, 0)
        series = series_key(series_name(t["name"]))
        games = {game_name(event["videogame"]["displayName"]) for event in t["events"]}
        rows.append(
            {
                "Event": t["name"],
                "Event link": f"https://www.start.gg/{t['slug']}",
                "Date": f"{starts:%A, %B} {starts.day}, {starts.year}",
                "Time": f"{starts:%I:%M %p %Z}".lstrip("0") if time_set else None,
                "Games": ", ".join(sorted(games)),
                "Venue": "Online" if t["isOnline"] else venue_of(t),
                "Address": None if t["isOnline"] else t.get("venueAddress"),
                "_starts": t["startAt"],
                "_page": page_of.get(series, "Misc. events"),
            }
        )
    return pd.DataFrame(rows)


def load():
    brackets, placings, sets, games = read_brackets(
        read_json(DATA / "tournaments.json", [])
    )
    person_of, people, merges = find_people(placings)

    brackets = pd.DataFrame(brackets)
    placings = pd.DataFrame(placings)
    placings["person"] = placings.player.map(person_of)
    people = pd.DataFrame(people).set_index("person")

    # sets and games only get tied to a person in singles. in doubles an entrant is two people, so those get teams
    singles = set(brackets.bracket[brackets.singles])
    seats = placings.drop_duplicates(["bracket", "entrant"]).set_index(
        ["bracket", "entrant"]
    )

    def who_sat(table, entrant_column):
        seat = seats.reindex(
            pd.MultiIndex.from_arrays([table.bracket, table[entrant_column]])
        )
        return seat.person.to_numpy(), seat.seed.to_numpy()

    sets = pd.DataFrame(
        sets,
        columns=[
            "bracket",
            "set",
            "winner",
            "loser",
            "winner_score",
            "loser_score",
            "dq",
        ],
    )
    teams = doubles_teams(placings, brackets.bracket[~brackets.singles])
    team_sets = doubles_sets(sets, teams)
    sets = sets[sets.bracket.isin(singles)].copy()
    sets["winner_person"], sets["winner_seed"] = who_sat(sets, "winner")
    sets["loser_person"], sets["loser_seed"] = who_sat(sets, "loser")
    sets = sets.dropna(subset=["winner_person", "loser_person"])

    games = pd.DataFrame(
        games, columns=["bracket", "set", "game", "entrant", "character", "won"]
    )
    games = games[games.bracket.isin(singles)].copy()
    games["person"], _ = who_sat(games, "entrant")
    games = games.dropna(subset=["person"])

    # an event is one game at one tournament. its main bracket is its biggest one called singles. side events like
    # squad strike and redemption are one player each too, but never called that. an event without one uses its
    # biggest singles bracket
    brackets["event"] = brackets.tournament.astype(str) + "-" + brackets.game
    brackets["series"] = brackets.name.map(series_name)
    side_event = brackets.bracket_name.str.contains(
        "redemption|amateur|ladder", case=False
    )
    brackets["called_singles"] = (
        brackets.bracket_name.str.contains("singles", case=False) & ~side_event
    )
    best_first = brackets[brackets.singles].sort_values(
        ["called_singles", "entrants"], ascending=False
    )
    main_brackets = best_first.drop_duplicates("event")
    brackets["main"] = brackets.bracket.isin(main_brackets.bracket)

    sets = add_chances(sets, brackets)

    attendance = placings.merge(brackets[["bracket", "event"]], on="bracket")[
        ["event", "person"]
    ].drop_duplicates()
    winners = (
        placings[placings.place == 1]
        .drop_duplicates("bracket")
        .set_index("bracket")
        .person
    )

    events = brackets.drop_duplicates("event").set_index("event")
    events = events[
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
    events["main"] = main_brackets.set_index("event").bracket
    events["online"] = (
        events.main.map(brackets.set_index("bracket").online)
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
    events["winner"] = events.main.map(winners)

    series_keys = events.series.map(series_key)
    pages = make_pages(events)
    # make_pages settles what each series is called, so the rest waits for it
    brackets["series"] = brackets.event.map(events.series)
    events["number"] = number_events(events)
    events["page"] = "Misc. events"
    for page in pages:
        if page["kind"] == "series":
            events.loc[page["events"].index, "page"] = page["title"]
    for page in pages:
        page["events"] = events.loc[page["events"].index]

    page_of = dict(zip(series_keys, events.page))
    upcoming = read_upcoming(read_json(DATA / "upcoming.json", []), page_of)

    # PM and Project+ share a name, so their character lists are merged too
    icons = {}
    for name, characters in read_json(DATA / "characters.json", {}).items():
        icons.setdefault(game_name(name), {}).update(characters)

    return SimpleNamespace(
        brackets=brackets,
        placings=placings,
        sets=sets,
        teams=teams,
        team_sets=team_sets,
        games=games,
        events=events,
        attendance=attendance,
        winners=winners,
        people=people,
        merges=pd.DataFrame(merges),
        pages=pages,
        upcoming=upcoming,
        locations=read_json(DATA / "locations.json", {}),
        places=read_json(DATA / "places.json", {}),
        icons=icons,
    )


def save(t):
    """Every table, with plain column names, in the workbook in data/."""
    name = t.people.name

    tournaments = (
        t.events.groupby("tournament")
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
            "bracket": "Bracket ID",
            "name": "Tournament",
            "date": "Date",
            "game": "Game",
            "bracket_name": "Bracket",
            "entrants": "Entrants",
            "singles": "Singles",
            "main": "Main bracket",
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
            "bracket": "Bracket ID",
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
            "bracket": "Bracket ID",
            "winner_score": "Winner score",
            "loser_score": "Loser score",
            "dq": "DQ",
        }
    )[["Bracket ID", "Winner", "Winner score", "Loser", "Loser score", "DQ"]]

    games = t.games.assign(Player=t.games.person.map(name)).rename(
        columns={
            "bracket": "Bracket ID",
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
    print(f"Saved data/{TABLES_FILE.name}")

    # the old Rochester-only workbook stays behind after a rename. remove it so the two can't be confused
    old_file = DATA / "rochester-smash.xlsx"
    if old_file != TABLES_FILE and old_file.exists():
        old_file.unlink()


if __name__ == "__main__":
    save(load())
