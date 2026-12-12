"""Works out each page's numbers and saves them as one Excel file per page in site/data/, which the site reads.

    python backend/stats.py

Each card on the site is a function below and a sheet in the page's file. A page has a view for each game, then for
offline, online or both, then for on weeks, off weeks or all. Every sheet holds all of a page's views, told apart by
its Game, Where and Weeks columns.

How the site shows a sheet:
  - "Player link" next to "Player" makes the name a link, and "Main icon" puts a picture next to "Main"
  - columns starting with _ are only for charts, maps and looking people up

Each file also has a few detail sheets, saved once rather than once per view (see DETAILS below), and a Site settings
sheet with the config.toml choices the site reads itself.
"""

from collections import Counter
from datetime import date

import numpy as np
import pandas as pd

import tables
from scrape import place_names
from settings import CONFIG, SITE_DATA

MONTHS = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

# a hometown with fewer players than this is shown as its state, so a pin never points at one person
FEWEST_ON_MAP = 3

# start.gg's upset factor counts how many of these placing tiers apart two seeds are: 1, 2, 3, 4, 5, 7, 9, 13, 17, 25...
TIERS = [1, 2, 3, 4]
for power in range(2, 12):
    TIERS += [2**power + 1, 3 * 2 ** (power - 1) + 1]


class View:
    """One page's tournaments for one pick of game, where and weeks."""

    def __init__(self, t, page, pick, events):
        self.t = t
        self.page = page
        self.pick = pick
        self.events = events
        self.attendance = t.attendance[t.attendance.event.isin(events.index)]
        self.brackets = t.brackets[t.brackets.event.isin(events.index)]
        self.sets = t.sets[t.sets.bracket.isin(self.brackets.bracket) & ~t.sets.dq]
        self.teams = t.teams[t.teams.bracket.isin(self.brackets.bracket)]
        self.team_sets = t.team_sets[t.team_sets.bracket.isin(self.brackets.bracket)]
        self.games = t.games[t.games.bracket.isin(self.brackets.bracket)]
        self.main_placings = t.placings[t.placings.bracket.isin(events.main.dropna())]

    def has_both(self, column):
        return self.events[column].nunique() > 1

    def with_names(self, table, column, label):
        """Swaps a column of person ids for their names, and a link to each one's start.gg."""
        ids = table.pop(column)
        table[label] = ids.map(self.t.people.name)
        table[f"{label} link"] = ids.map(self.t.people.link)
        return table

    def icon(self, character):
        return self.t.icons.get(self.pick["Game"], {}).get(character)


def event_columns(events):
    return events.rename(
        columns={
            "name": "Event",
            "link": "Event link",
            "date": "Date",
            "players": "Players",
        }
    )


def series_link(series, t):
    page_titles = [page["title"] for page in t.pages]
    return f"#/{tables.page_slug(series)}" if series in page_titles else None


# ---- numbers


def numbers(v):
    events = v.events
    biggest = events.loc[events.players.idxmax()]
    rows = [
        ["Events", len(events)],
        ["Players", v.attendance.person.nunique()],
        ["Entries", events.players.sum()],
        ["Average", round(events.players.mean(), 1)],
        ["Biggest", biggest.players, biggest["name"], biggest.link],
        ["Sets", len(v.sets)],
        ["Games", v.games.game.nunique()],
        ["Venues", events.venue[~events.online].str.lower().nunique()],
        ["First", events.date.min()],
        ["Latest", events.date.max()],
    ]
    if v.page["kind"] == "all":
        rows.insert(1, ["Series", events.series.nunique()])
    return pd.DataFrame(rows, columns=["Stat", "Value", "Event", "Event link"])


# ---- attendance


def attendance(v):
    """Players at each event, for the chart. _line is which line an event is on, and _joined whether its dots are
    joined up. A page of many series would be too many lines, so it's the five biggest and dots for the rest."""
    chart = v.events.copy()
    if v.pick["Where"] == "Both" and v.has_both("online"):
        chart["_line"] = np.where(chart.online, "Online", "Offline")
        chart["_joined"] = v.page["kind"] == "series"
    elif (
        v.pick["Weeks"] == "All"
        and v.page["kind"] == "series"
        and v.has_both("off_week")
    ):
        chart["_line"] = np.where(chart.off_week, "Off weeks", "On weeks")
        chart["_joined"] = True
    elif v.page["kind"] == "series":
        chart["_line"] = v.page["title"]
        chart["_joined"] = True
    else:
        count = CONFIG["pages"].get("highlight_series", 5)
        highlighted = (
            chart.series.value_counts().index[:count]
            if v.page["kind"] == "all"
            else []
        )
        chart["_joined"] = chart.series.isin(highlighted)
        chart["_line"] = chart.series.where(chart._joined, "Everything else")

    chart = chart.sort_values("date")
    # players seen up to and including each event, for the tally by the chart's play button
    people = v.attendance.groupby("event")["person"].apply(set)
    seen = set()
    distinct = []
    for event in chart.index:
        seen |= people.get(event, set())
        distinct.append(len(seen))
    chart["_distinct"] = distinct
    return event_columns(
        chart[["date", "name", "link", "players", "_line", "_joined", "_distinct"]]
    )


def event_numbers(v):
    """The number in each event's name, like the 142 in Tech Chase Tuesday #142, for series that number theirs.
    _line is the series. A page of many series would be too many lines, so _main says which few to start with."""
    table = v.events.dropna(subset=["number"]).sort_values("date", kind="stable")
    table["_line"] = table.series
    most = CONFIG["pages"].get("highlight_series", 5)
    table["_main"] = table.series.isin(table.series.value_counts().index[:most])
    table = table.rename(columns={"number": "Number"})
    return event_columns(table[["date", "name", "link", "Number", "_line", "_main"]])


def unique_players(v):
    """How many different people had played by each event. It only goes up, by that event's first-timers."""
    table = attendance(v)[["Date", "Event", "Event link", "_distinct"]]
    table = table.rename(columns={"_distinct": "Players to date"})
    before = table["Players to date"].shift(fill_value=0)
    table["First-timers"] = table["Players to date"] - before
    return table


def years(v):
    rows = []
    seen_before = set()
    last_year = set()
    for year, events in v.events.groupby(v.events.date.str[:4]):
        players = set(v.attendance.person[v.attendance.event.isin(events.index)])
        biggest = events.loc[events.players.idxmax()]
        rows.append(
            {
                "Year": int(year),
                "Events": len(events),
                "Players": len(players),
                "New": len(players - seen_before),
                "Came back %": round(100 * len(last_year & players) / len(last_year))
                if last_year
                else None,
                "Average": round(events.players.mean(), 1),
                "Biggest": biggest["name"],
                "Biggest link": biggest.link,
                "Biggest players": biggest.players,
            }
        )
        seen_before |= players
        last_year = players
    return pd.DataFrame(rows[::-1])


def by_month(v):
    months = pd.to_datetime(v.events.date).dt.month
    stats = (
        v.events.players.groupby(months)
        .agg(["mean", "count"])
        .reindex(range(1, 13), fill_value=0)
    )
    return pd.DataFrame(
        {
            "Month": MONTHS,
            "Average": stats["mean"].round(1).to_numpy(),
            "Events": stats["count"].to_numpy(),
        }
    )


def by_weekday(v):
    weekdays = pd.to_datetime(v.events.date).dt.dayofweek
    stats = (
        v.events.players.groupby(weekdays)
        .agg(["mean", "count"])
        .reindex(range(7), fill_value=0)
    )
    return pd.DataFrame(
        {
            "Day": WEEKDAYS,
            "Average": stats["mean"].round(1).to_numpy(),
            "Events": stats["count"].to_numpy(),
        }
    )


def biggest_events(v):
    biggest = v.events.nlargest(10, "players")[
        ["name", "link", "date", "players", "winner"]
    ]
    return v.with_names(event_columns(biggest), "winner", "Winner")


# ---- places


def people_map(v):
    """How many players are from each place, from their start.gg profiles. A town with fewer than FEWEST_ON_MAP
    players counts toward its state instead, and a state toward its country. A country shows even with one."""
    users = v.t.people.user.reindex(v.attendance.person.unique()).dropna()
    chains = [place_names(v.t.locations.get(user) or {}) for user in users]
    chains = [chain for chain in chains if chain]

    # each player starts at their town. twice over, anyone in a place with too few moves up a level
    level = [0] * len(chains)
    for _ in range(2):
        counts = Counter(chain[i] for chain, i in zip(chains, level))
        for n, chain in enumerate(chains):
            if counts[chain[level[n]]] < FEWEST_ON_MAP and level[n] < len(chain) - 1:
                level[n] += 1
    counts = Counter(chain[i] for chain, i in zip(chains, level))

    states_with_towns = {
        place.split(", ", 1)[1] for place in counts if place.count(",") == 2
    }
    rows = []
    for place, players in counts.most_common():
        spot = v.t.places.get(place)
        if not spot:
            continue
        label = place.replace(", United States", "")
        if place in states_with_towns:
            label = f"Rest of {label}"
        rows.append(
            {
                "Place": label,
                "Players": players,
                "_lat": spot["lat"],
                "_lng": spot["lng"],
            }
        )
    return pd.DataFrame(rows)


def venues(v):
    events = v.events[~v.events.online & v.events.lat.notna() & v.events.venue.notna()]
    grouped = events.groupby(events.venue.str.strip().str.lower())
    table = grouped.agg(
        Venue=("venue", "first"),
        Address=("address", "first"),
        Events=("players", "count"),
        Average=("players", "mean"),
        First=("date", "min"),
        Latest=("date", "max"),
        _lat=("lat", "mean"),
        _lng=("lng", "mean"),
    )
    table["Average"] = table.Average.round(1)
    return table.sort_values("Events", ascending=False)


def usual_venues(v):
    """The venue used most each year. Online events count as one place, called Online."""
    venue = v.events.venue.str.strip().mask(v.events.online, "Online")
    events = v.events.assign(venue=venue).dropna(subset=["venue"])

    # TOs type the same venue in different capitals, so they're matched in lowercase and shown as first typed
    place = events.venue.str.lower()
    names = events.groupby(place).venue.first()
    if len(names) < 2:
        return None

    rows = []
    for year, year_events in events.groupby(events.date.str[:4]):
        counts = place[year_events.index].value_counts()
        most = counts.iloc[0]
        tied = sorted(names[counts.index[counts == most]])
        if len(tied) > 3:
            usual = f"{len(tied)} venues tied"
        else:
            usual = " / ".join(tied)
        rows.append(
            {
                "Year": int(year),
                "Events": len(year_events),
                "Usual venue": usual,
                "Events there": most,
                "Average": round(year_events.players.mean(), 1),
            }
        )
    return pd.DataFrame(rows[::-1])


# ---- winners


def winners(v):
    placings = v.main_placings.drop_duplicates(["bracket", "person"])
    table = pd.DataFrame(
        {
            "Wins": (placings.place == 1).groupby(placings.person).sum(),
            "Top 3": (placings.place <= 3).groupby(placings.person).sum(),
            "Top 8": (placings.place <= 8).groupby(placings.person).sum(),
        }
    )
    table = table[table["Top 3"] > 0].sort_values(
        ["Wins", "Top 3", "Top 8"], ascending=False
    )
    table["Events"] = v.attendance.person.value_counts()
    table = v.with_names(table.rename_axis("person").reset_index(), "person", "Player")
    return table[["Player", "Player link", "Wins", "Top 3", "Top 8", "Events"]]


def first_wins(v):
    events = v.events.dropna(subset=["winner"]).sort_values("date", kind="stable")
    first = events.drop_duplicates("winner").copy()
    return v.with_names(
        event_columns(first[["date", "name", "link", "winner"]]), "winner", "Player"
    )


def consistency(v):
    placings = v.main_placings.drop_duplicates(["bracket", "person"])
    table = placings.groupby("person").agg(
        Events=("bracket", "nunique"),
        **{"Top 8": ("place", lambda places: (places <= 8).sum())},
    )
    table = table[table.Events >= 10].copy()
    table["Top 8 %"] = (100 * table["Top 8"] / table.Events).round(1)
    table = table.sort_values(["Top 8 %", "Events"], ascending=False)
    return v.with_names(table.reset_index(), "person", "Player")


def win_streaks(v):
    rows = []
    for series, events in v.events.groupby("series"):
        previous = None
        run = None
        for event in events.sort_values("date", kind="stable").itertuples():
            if pd.isna(event.winner):
                previous = None
                continue
            if event.winner == previous:
                run["Wins"] += 1
                run["Through"] = event.date
            else:
                run = {"person": event.winner, "Series": series,
                       "Wins": 1, "From": event.date, "Through": event.date}
                rows.append(run)
            previous = event.winner
    table = pd.DataFrame(rows, columns=["person", "Series", "Wins", "From", "Through"])
    table = table[table.Wins >= 2].sort_values("Wins", ascending=False, kind="stable")
    table = v.with_names(table, "person", "Player")
    return table[["Player", "Player link", "Series", "Wins", "From", "Through"]]


def newcomers(v):
    entries = v.attendance[["event", "person"]].drop_duplicates()
    entries = entries.merge(v.events[["date"]], left_on="event", right_index=True)
    people = entries.groupby("person").agg(First=("date", "min"), Events=("event", "nunique"))
    people["Year"] = people.First.str[:4]
    people["Returned"] = people.Events > 1
    table = people.groupby("Year").agg(
        Newcomers=("Events", "size"), Returned=("Returned", "sum")
    )
    table["Return %"] = (100 * table.Returned / table.Newcomers).round(1)
    table["Players to date"] = table.Newcomers.cumsum()
    return table.reset_index()


def return_visits(v):
    """How many players reached a 2nd, 3rd, 5th event and so on. Conversion is the share of the row above who got this far."""
    entries = v.attendance[["event", "person"]].drop_duplicates()
    counts = entries.groupby("person").event.nunique()
    if counts.empty:
        return None

    distinct = len(counts)
    stages = [1, 2, 3, 5]
    stage = 10
    while stage <= counts.max():
        stages.append(stage)
        stage += 10

    rows = []
    previous = None
    for reached_stage in stages:
        reached = int((counts >= reached_stage).sum())
        if reached_stage == 1:
            label = "1st event"
        elif reached_stage == 2:
            label = "2nd event"
        elif reached_stage == 3:
            label = "3rd event"
        else:
            label = f"{reached_stage}th event"
        rows.append(
            {
                "Reached": label,
                "Players": reached,
                "% of first-timers": round(100 * reached / distinct, 1),
                "Conversion": round(100 * reached / previous, 1)
                if previous
                else None,
            }
        )
        previous = reached
    return pd.DataFrame(rows)


def visits_by_year(v):
    """Each year's entries, split by whether it was that player's 1st event, 2nd event or a later one."""
    entries = v.attendance[["event", "person"]].drop_duplicates()
    entries = entries.merge(v.events[["date"]], left_on="event", right_index=True)
    entries = entries.sort_values("date", kind="stable")
    if entries.empty:
        return None

    visit = entries.groupby("person").cumcount() + 1
    by_year = entries.date.str[:4]
    total = by_year.value_counts().sort_index()
    table = pd.DataFrame({"Entries": total})
    for name, counted in {
        "1st event": visit == 1,
        "2nd event": visit == 2,
        "3rd or later": visit >= 3,
    }.items():
        table[name] = counted.groupby(by_year).sum()
        table[f"{name} %"] = (100 * table[name] / total).round(1)
    table = table.rename_axis("Year").reset_index()
    table["Year"] = table.Year.astype(int)
    return table[::-1]


def events_attended(v):
    """How many players came to each number of events."""
    entries = v.attendance[["event", "person"]].drop_duplicates()
    counts = entries.groupby("person").event.nunique()
    if counts.empty:
        return None
    table = counts.value_counts().sort_index()
    table = table.rename_axis("Events").reset_index(name="Players")
    return table


def retention(v):
    """Who stayed from one year to the next. Kept played last year too, back played before but skipped
    last year, and lapsed played last year but not this one."""
    years = sorted(v.events.date.str[:4].unique())

    players_by_year = {}
    for year in years:
        events = v.events[v.events.date.str[:4] == year]
        people = v.attendance.person[v.attendance.event.isin(events.index)]
        players_by_year[year] = set(people)

    rows = []
    seen = set()
    previous = set()
    for year in years:
        active = players_by_year[year]
        kept = active & previous
        new = active - seen
        back = (active & seen) - previous
        lapsed = previous - active
        rows.append(
            {
                "Year": int(year),
                "Active": len(active),
                "New": len(new),
                "Kept": len(kept),
                "Back": len(back),
                "Lapsed": len(lapsed),
                "Retention %": round(100 * len(kept) / len(previous), 1)
                if previous
                else None,
            }
        )
        seen |= active
        previous = active
    return pd.DataFrame(rows[::-1])


def other_brackets(v):
    """Winners of the singles brackets that aren't the main one, like redemption and amateur brackets."""
    others = v.brackets[v.brackets.singles & ~v.brackets.main].copy()
    others["winner"] = others.bracket.map(v.t.winners)
    others = others.sort_values("date", ascending=False)[
        ["date", "name", "link", "bracket", "entrants", "winner"]
    ]
    others = others.rename(columns={"bracket": "Bracket", "entrants": "Entrants"})
    return v.with_names(event_columns(others), "winner", "Winner")


def team_name(v, team):
    names = v.t.people.name[list(team)]
    return " & ".join(sorted(names, key=str.lower))


def doubles(v):
    """Every team's doubles wins and set record. The same two people are one team, and a new partner is a new team."""
    if v.teams.empty:
        return None
    table = v.teams.groupby("team").agg(
        Wins=("place", lambda places: (places == 1).sum()),
        Events=("bracket", "nunique"),
        Latest=("date", "max"),
    )
    table["Sets won"] = v.team_sets.winner_team.value_counts()
    table["Sets lost"] = v.team_sets.loser_team.value_counts()
    table = table.fillna({"Sets won": 0, "Sets lost": 0})
    table = table.astype({"Sets won": int, "Sets lost": int})

    played = table["Sets won"] + table["Sets lost"]
    table["Set win %"] = (100 * table["Sets won"] / played.where(played > 0)).round()
    table = table.sort_values(["Wins", "Sets won", "Events"], ascending=False)
    table.insert(0, "Team", [team_name(v, team) for team in table.index])
    return table[["Team", "Wins", "Events", "Sets won", "Sets lost", "Set win %", "Latest"]]


def doubles_by_partner(v):
    """Each player's doubles wins, and who they won them with."""
    partners = {}
    for team in v.teams.team[v.teams.place == 1]:
        for person, partner in [team, team[::-1]]:
            partners.setdefault(person, Counter())[partner] += 1

    rows = []
    for person, wins in partners.items():
        won_with = [f"{v.t.people.name[partner]} ({n})" for partner, n in wins.most_common()]
        rows.append(
            {
                "person": person,
                "Wins": wins.total(),
                "Partners": len(wins),
                "Won with": ", ".join(won_with),
            }
        )
    if not rows:
        return None
    table = pd.DataFrame(rows).sort_values("Wins", ascending=False, kind="stable")
    table = v.with_names(table, "person", "Player")
    return table[["Player", "Player link", "Wins", "Partners", "Won with"]]


def doubles_results(v):
    """Every doubles bracket and who won it, a triples one or a winner whose partner isn't on start.gg included."""
    brackets = v.brackets[~v.brackets.singles].sort_values("date", ascending=False)
    first = v.t.placings[v.t.placings.place == 1]
    first = first[first.bracket.isin(brackets.bracket)].drop_duplicates(["bracket", "person"])
    winners = first.groupby("bracket").person.agg(lambda team: team_name(v, team))
    table = event_columns(brackets[["date", "name", "link", "bracket_name", "entrants"]])
    table = table.rename(columns={"bracket_name": "Bracket", "entrants": "Teams"})
    table["Winners"] = brackets.bracket.map(winners)
    return table


# ---- characters


def likely_range(share, games):
    """The 95% range around a win rate (a Wilson interval), as percents. It's wide for a few games and narrow for many,
    so 3 wins in 3 games reads as the guess it is."""
    z = 1.96
    middle = share + z**2 / (2 * games)
    margin = z * np.sqrt(share * (1 - share) / games + z**2 / (4 * games**2))
    scale = 1 + z**2 / games
    low = 100 * (middle - margin) / scale
    high = 100 * (middle + margin) / scale
    return low.round(), high.round()


def characters(v):
    # games where both players reported a character, out of every scored game in this view.
    # the site puts this number over the table, so it rides along on every row as _both_pct
    reported = v.games.groupby("game").size()
    both = int((reported == 2).sum())
    scored = 0
    for column in ["winner_score", "loser_score"]:
        scores = v.sets[column].dropna()
        scored += int(scores[scores >= 0].sum())
    both_pct = round(100 * both / scored, 1) if scored else 0

    table = v.games.groupby("character").agg(
        Games=("game", "count"),
        Players=("person", "nunique"),
        won=("won", "mean"),
    )
    won = table.pop("won")
    table["Game win %"] = (100 * won).round()
    table["Low %"], table["High %"] = likely_range(won, table.Games)

    table = (
        table.sort_values("Games", ascending=False)
        .rename_axis("Character")
        .reset_index()
    )
    table.insert(0, "Character icon", table.Character.map(v.icon))
    table["_both_pct"] = both_pct
    return table[
        [
            "Character icon",
            "Character",
            "Games",
            "Players",
            "Game win %",
            "Low %",
            "High %",
            "_both_pct",
        ]
    ]


def characters_by_year(v):
    dates = v.brackets.set_index("bracket").date
    games = v.games.assign(Year=v.games.bracket.map(dates).str[:4])
    table = games.groupby(["Year", "character"]).agg(
        Selections=("game", "size"), Players=("person", "nunique")
    ).reset_index()
    table["Share %"] = (
        100 * table.Selections / table.groupby("Year").Selections.transform("sum")
    ).round(1)
    return table.rename(columns={"character": "Character"}).sort_values(
        ["Year", "Selections"], ascending=False
    )


# ---- competition


def most_head_to_heads(v):
    """The pairs with the most sets against each other, with the set and game records between them."""
    # one row per set, lower id first as a, so a pair is one row however the sets came out.
    # a_games and b_games are the scores from a's and b's side of each set
    winner = v.sets.winner_person.to_numpy()
    loser = v.sets.loser_person.to_numpy()
    a_first = winner < loser
    pairs = pd.DataFrame(
        {
            "a": np.where(a_first, winner, loser),
            "b": np.where(a_first, loser, winner),
            "a_won": a_first,
            "a_games": np.where(
                a_first,
                v.sets.winner_score.to_numpy(),
                v.sets.loser_score.to_numpy(),
            ),
            "b_games": np.where(
                a_first,
                v.sets.loser_score.to_numpy(),
                v.sets.winner_score.to_numpy(),
            ),
            "date": v.sets.bracket.map(v.brackets.set_index("bracket").date),
        }
    )

    table = (
        pairs.groupby(["a", "b"])
        .agg(
            Sets=("a_won", "size"),
            a_wins=("a_won", "sum"),
            a_games=("a_games", "sum"),
            b_games=("b_games", "sum"),
            **{"Last met": ("date", "max")},
        )
        .reset_index()
    )
    table = table.sort_values("Sets", ascending=False, kind="stable").head(10).copy()

    table["Record"] = (
        table.a_wins.astype(str) + "–" + (table.Sets - table.a_wins).astype(str)
    )
    table["Games"] = (
        table.a_games.astype(int).astype(str)
        + "–"
        + table.b_games.astype(int).astype(str)
    )

    table = v.with_names(v.with_names(table, "a", "Player"), "b", "Opponent")
    return table[
        [
            "Player",
            "Player link",
            "Record",
            "Games",
            "Opponent",
            "Opponent link",
            "Sets",
            "Last met",
        ]
    ]


def set_records(v):
    table = pd.DataFrame(
        {
            "Won": v.sets.winner_person.value_counts(),
            "Lost": v.sets.loser_person.value_counts(),
        }
    )
    table = table.fillna(0).astype(int)
    if table.empty:
        return table

    # only players with enough sets for the record to mean something, scaled to how many this view has
    played = table.Won + table.Lost
    table = table[played >= max(3, round(played.max() / 10))]
    table["Win %"] = (100 * table.Won / (table.Won + table.Lost)).round()

    table = (
        table.sort_values(["Win %", "Won"], ascending=False)
        .rename_axis("person")
        .reset_index()
    )
    return v.with_names(table, "person", "Player")[
        ["Player", "Player link", "Won", "Lost", "Win %"]
    ]


def set_scores(sets):
    """Scores like 3–1, or nothing for a set that was reported without one."""
    scores = []
    for won, lost in zip(sets.winner_score, sets.loser_score):
        known = pd.notna(won) and pd.notna(lost)
        scores.append(f"{won:.0f}–{lost:.0f}" if known else None)
    return scores


def upsets(v):
    def tier(seed):
        return sum(1 for t in TIERS if t <= seed)

    sets = v.sets.dropna(subset=["winner_seed", "loser_seed"]).copy()
    sets["Upset factor"] = sets.winner_seed.map(tier) - sets.loser_seed.map(tier)
    sets = (
        sets[sets["Upset factor"] > 0]
        .sort_values(["Upset factor", "winner_seed"], ascending=False)
        .head(50)
    )

    sets["Score"] = set_scores(sets)
    sets = sets.merge(v.brackets[["bracket", "name", "link", "date"]], on="bracket")
    sets = v.with_names(
        v.with_names(sets, "winner_person", "Winner"), "loser_person", "Loser"
    )
    sets = event_columns(
        sets.rename(columns={"winner_seed": "Winner seed", "loser_seed": "Loser seed"})
    )
    return sets[
        [
            "Winner",
            "Winner link",
            "Winner seed",
            "Score",
            "Loser",
            "Loser link",
            "Loser seed",
            "Upset factor",
            "Event",
            "Event link",
            "Date",
        ]
    ]


def notable_upsets(v):
    """Sets won by someone the ratings gave little chance, the longest shots first. ratings.py has how it's worked out."""
    rules = {"min_sets": 10, "under": 30, "most": 10, **CONFIG.get("upsets", {})}
    fewest_before = v.sets[["winner_before", "loser_before"]].min(axis=1, skipna=False)
    enough = fewest_before >= rules["min_sets"]
    long_shot = v.sets.chance < rules["under"] / 100
    sets = v.sets[enough & long_shot]
    sets = sets.nsmallest(rules["most"], "chance")
    if sets.empty:
        return None
    sets = sets.assign(Score=set_scores(sets), Chance=(100 * sets.chance).round(1))
    sets = sets.merge(v.brackets[["bracket", "name", "link", "date"]], on="bracket")
    sets = v.with_names(sets, "winner_person", "Winner")
    sets = v.with_names(sets, "loser_person", "Loser")
    sets = event_columns(sets.rename(columns={"Chance": "Winner's chance %"}))
    return sets[
        [
            "Winner",
            "Winner link",
            "Score",
            "Loser",
            "Loser link",
            "Winner's chance %",
            "Event",
            "Event link",
            "Date",
        ]
    ]


# ---- community


def most_events(v):
    dates = v.attendance.merge(v.events[["date"]], left_on="event", right_index=True)
    dates["date"] = pd.to_datetime(
        dates.date
    )  # min and max are much faster on real dates than on text
    table = dates.groupby("person").date.agg(["count", "min", "max"])
    table.columns = ["Events", "First", "Latest"]
    table["First"] = table.First.dt.strftime("%Y-%m-%d")
    table["Latest"] = table.Latest.dt.strftime("%Y-%m-%d")

    # someone's main is the character they played most, if they played it at least 3 games
    per_character = (
        v.games.groupby(["person", "character"]).size().reset_index(name="games")
    )
    mains = (
        per_character[per_character.games >= 3]
        .sort_values("games", ascending=False)
        .drop_duplicates("person")
    )
    table["Main"] = mains.set_index("person").character
    table["Main icon"] = table.Main.map(v.icon)

    table = (
        table.sort_values("Events", ascending=False).rename_axis("person").reset_index()
    )
    # the site lists someone's events from the Event players sheet by this id, since two people can share a tag
    table["_person"] = table.person
    table = v.with_names(table, "person", "Player")
    return table[
        [
            "Player",
            "Player link",
            "Events",
            "First",
            "Latest",
            "Main icon",
            "Main",
            "_person",
        ]
    ]


def series(v):
    if v.page["kind"] == "series":
        return None
    with_series = v.attendance.merge(
        v.events[["series"]], left_on="event", right_index=True
    )
    table = v.events.groupby("series").agg(
        Events=("players", "count"),
        Average=("players", "mean"),
        Biggest=("players", "max"),
        First=("date", "min"),
        Latest=("date", "max"),
    )
    table.insert(1, "Players", with_series.groupby("series").person.nunique())
    table["Average"] = table.Average.round(1)
    table = (
        table.sort_values("Events", ascending=False).rename_axis("Series").reset_index()
    )
    table.insert(
        1, "Series link", table.Series.map(lambda name: series_link(name, v.t))
    )
    return table


def also_plays_at(v):
    """Where else this series' players go, in the same game."""
    if v.page["kind"] != "series":
        return None
    players = set(v.attendance.person)
    others = v.t.events[
        (v.t.events.game == v.pick["Game"]) & (v.t.events.series != v.page["title"])
    ]
    went = v.t.attendance[
        v.t.attendance.event.isin(others.index) & v.t.attendance.person.isin(players)
    ]
    went = went.merge(others[["series"]], left_on="event", right_index=True)

    table = (
        went.groupby("series")
        .person.nunique()
        .sort_values(ascending=False)
        .rename("Shared players")
    )
    table = table.rename_axis("Series").reset_index()
    table.insert(
        1, "Series link", table.Series.map(lambda name: series_link(name, v.t))
    )
    table["Of this series %"] = (
        100 * table["Shared players"] / max(len(players), 1)
    ).round()
    return table


def tos(v):
    table = (
        v.events.dropna(subset=["to_id"])
        .groupby("to_id")
        .agg(
            TO=("to", "first"),
            TO_link=("to_link", "first"),
            Events=("players", "count"),
            First=("date", "min"),
            Latest=("date", "max"),
        )
    )
    return table.rename(columns={"TO_link": "TO link"}).sort_values(
        "Events", ascending=False
    )


# ---- every event


def every_event(v):
    table = v.events.sort_values("date", ascending=False).copy()
    columns = ["date", "name", "link"]
    if v.page["kind"] != "series":
        table["Series"] = table.series
        table["Series link"] = table.series.map(lambda name: series_link(name, v.t))
        columns += ["Series", "Series link"]
    if v.pick["Where"] == "Both" and v.has_both("online"):
        table["Offline/Online"] = np.where(table.online, "Online", "Offline")
        columns.append("Offline/Online")
    if (
        v.pick["Weeks"] == "All"
        and v.page["kind"] == "series"
        and v.has_both("off_week")
    ):
        table["Week"] = np.where(table.off_week, "Off", "On")
        columns.append("Week")

    # for the month and weekday charts, which filter this list when clicked
    days = pd.to_datetime(table.date)
    table["_month"] = [MONTHS[m - 1] for m in days.dt.month]
    table["_weekday"] = [WEEKDAYS[d] for d in days.dt.dayofweek]
    columns += ["players", "winner", "_month", "_weekday"]
    return v.with_names(event_columns(table[columns]), "winner", "Winner")


# ---- detail sheets
#
# The cards above are worked out once per view. These two sheets are saved once per page file instead, one row per
# thing, and the site works out the rest itself: who is behind a number, the matchup matrix, and the series picker on
# the combined page. Their Where is Offline or Online and their Weeks is On or Off, so the site can keep just the
# rows that fit the view showing.

# start.gg's names for picking a random character, which isn't a matchup
NOT_CHARACTERS = ["Random", "Random Character"]


def about_events(events):
    """Each event's series, game, offline or online, and on or off week."""
    where = np.where(events.online, "Online", "Offline")
    weeks = np.where(events.off_week, "Off", "On")
    return pd.DataFrame(
        {
            "Series": events.series,
            "Game": events.game,
            "Where": where,
            "Weeks": weeks,
        },
        index=events.index,
    )


def event_players(t, events):
    """One row for each player at each event. _person is who they are, since two people can share a tag."""
    rows = t.attendance[t.attendance.event.isin(events.index)]

    names = event_columns(events[["name", "link", "date"]])
    table = rows.join(names, on="event")
    table = table.join(about_events(events), on="event")

    table["Player"] = table.person.map(t.people.name)
    table["Player link"] = table.person.map(t.people.link)
    table["_person"] = table.person
    return table[
        [
            "Event",
            "Event link",
            "Date",
            "Series",
            "Game",
            "Where",
            "Weeks",
            "Player",
            "Player link",
            "_person",
        ]
    ]


def character_games(t, events):
    """One row for each game where both players said which character they played, for the matchup matrix."""
    brackets = t.brackets[t.brackets.event.isin(events.index)]
    games = t.games[t.games.bracket.isin(brackets.bracket)]
    games = games[~games.character.isin(NOT_CHARACTERS)]

    # a game has one row per player who reported. it counts only with a winner's row and a loser's row
    winners = games[games.won].drop_duplicates("game").set_index("game")
    losers = games[~games.won].drop_duplicates("game").set_index("game")
    pairs = winners[["bracket", "character"]].join(
        losers.character.rename("lost"), how="inner"
    )

    event_of = brackets.set_index("bracket").event
    table = about_events(events).reindex(pairs.bracket.map(event_of))
    table["Winner character"] = pairs.character.to_numpy()
    table["Loser character"] = pairs.lost.to_numpy()
    return table.reset_index(drop=True)


# the sheets of a page's file, in the order the site shows them. config.toml can turn a card off under
# [sections]. the site only shows a card when its sheet is in the file, so that is the whole switch:
# off here, and the card is not worked out, not saved, and not shown
CARDS = {
    "Numbers": numbers,
    "Series history": event_numbers,
    "Attendance": attendance,
    "Years": years,
    "Cumulative unique players": unique_players,
    "By month": by_month,
    "By weekday": by_weekday,
    "Biggest events": biggest_events,
    "Map of where people are from": people_map,
    "Usual venue by year": usual_venues,
    "Venues": venues,
    "Newcomers by year": newcomers,
    "Return visits": return_visits,
    "First and second visits": visits_by_year,
    "Events attended": events_attended,
    "Retention": retention,
    "Winners": winners,
    "First tournament wins": first_wins,
    "Consecutive wins": win_streaks,
    "Consistency": consistency,
    "Other brackets": other_brackets,
    "Doubles": doubles,
    "Doubles wins by partner": doubles_by_partner,
    "Doubles results": doubles_results,
    "Characters": characters,
    "Characters by year": characters_by_year,
    "Most played head-to-heads": most_head_to_heads,
    "Set records": set_records,
    "Upsets": upsets,
    "Notable upsets": notable_upsets,
    "Most events": most_events,
    "Series": series,
    "Also plays at": also_plays_at,
    "TOs": tos,
    "Every event": every_event,
}


def next_event(t, events):
    """This page's tournaments still to come, soonest first. The site leaves out the ones that have started since."""
    if t.upcoming.empty:
        return t.upcoming
    return t.upcoming[t.upcoming._page.isin(events.page)].drop(columns="_page")


# the detail sheets, saved once per page file after the cards. [sections] in config.toml switches these off too
DETAILS = {
    "Next event": next_event,
    "Event players": event_players,
    "Character games": character_games,
}


def section_on(name):
    return CONFIG.get("sections", {}).get(name, True)


def site_settings():
    """The config.toml choices the site itself reads, as one row."""
    matrix = CONFIG.get("matrix", {})
    win_rates = CONFIG.get("characters", {})
    pages = CONFIG.get("pages", {})
    settings = {
        "Matrix characters": matrix.get("max_characters", 20),
        "Win rate games": win_rates.get("win_rate_games", 20),
        "Compare series": pages.get("compare_series", True),
    }
    return pd.DataFrame([settings])


def views(page):
    """Every pick of game, then offline / online / both, then on / off / all weeks, with the events in it."""
    for game, game_events in sorted(
        page["events"].groupby("game"), key=lambda g: -len(g[1])
    ):
        wheres = (
            ["Offline", "Online", "Both"]
            if game_events.online.nunique() > 1
            else ["Both"]
        )
        for where in wheres:
            events = game_events
            if where != "Both":
                events = game_events[game_events.online == (where == "Online")]

            # on and off weeks are only split on a series' own page
            weeks = ["All"]
            if page["kind"] == "series" and events.off_week.nunique() > 1:
                weeks = ["All", "On", "Off"]
            for week in weeks:
                week_events = (
                    events
                    if week == "All"
                    else events[events.off_week == (week == "Off")]
                )
                yield {"Game": game, "Where": where, "Weeks": week}, week_events


def save_page(t, page, page_list):
    sheets = {}
    view_list = []
    for pick, events in views(page):
        view_list.append({**pick, "Events": len(events)})
        view = View(t, page, pick, events)
        for name, card in CARDS.items():
            if not section_on(name):
                continue
            table = card(view)
            if table is None or table.empty:
                continue
            for i, (column, value) in enumerate(pick.items()):
                table.insert(i, column, value)
            sheets.setdefault(name, []).append(table)

    details = {}
    for name, build in DETAILS.items():
        if not section_on(name):
            continue
        table = build(t, page["events"])
        if not table.empty:
            details[name] = table

    with pd.ExcelWriter(SITE_DATA / f"{page['slug']}.xlsx") as book:
        page_list.to_excel(book, sheet_name="Pages", index=False)
        pd.DataFrame(view_list).to_excel(book, sheet_name="Views", index=False)
        site_settings().to_excel(book, sheet_name="Site settings", index=False)
        for name in CARDS:
            if name in sheets:
                pd.concat(sheets[name]).to_excel(book, sheet_name=name, index=False)
        for name, table in details.items():
            table.to_excel(book, sheet_name=name, index=False)
    print(f"site/data/{page['slug']}.xlsx: {len(view_list)} views")


def main(t=None):
    t = t or tables.load()
    SITE_DATA.mkdir(parents=True, exist_ok=True)

    pages = [page for page in t.pages if len(page["events"])]
    page_list = pd.DataFrame(
        {
            "Page": [page["title"] for page in pages],
            "Slug": [page["slug"] for page in pages],
            "Events": [len(page["events"]) for page in pages],
            "Updated": date.today().isoformat(),
        }
    )
    for page in pages:
        save_page(t, page, page_list)

    # a series that was renamed or merged leaves its old page behind. it goes only once the new pages are all
    # written, so a run stopped halfway still leaves a working site
    slugs = set(page_list.Slug)
    for old in SITE_DATA.glob("*.xlsx"):
        if old.stem not in slugs:
            old.unlink()
    print(f"{len(pages)} pages")


if __name__ == "__main__":
    main()
