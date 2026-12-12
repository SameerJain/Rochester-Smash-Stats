"""Small fixtures for repeat entries, missing winners and main-bracket counts."""

import contextlib
import io
import re
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

import pandas as pd

import scrape
import stats
import tables

from stats import (
    View,
    attendance,
    character_games,
    characters,
    characters_by_year,
    consistency,
    doubles,
    doubles_by_partner,
    event_players,
    events_attended,
    first_wins,
    most_events,
    most_head_to_heads,
    newcomers,
    next_event,
    notable_upsets,
    retention,
    return_visits,
    section_on,
    site_settings,
    likely_range,
    unique_players,
    usual_venues,
    visits_by_year,
)
from ratings import pregame_chances
from tables import (
    add_chances,
    doubles_sets,
    doubles_teams,
    make_pages,
    number_events,
    number_in_name,
    read_upcoming,
)


class AddedSectionsTest(unittest.TestCase):
    def setUp(self):
        self.view = object.__new__(View)
        self.view.t = SimpleNamespace(
            people=pd.DataFrame(
                {
                    "name": ["A", "B"],
                    "link": [
                        "https://www.start.gg/user/a",
                        "https://www.start.gg/user/b",
                    ],
                },
                index=[1, 2],
            )
        )

    def test_newcomers_count_events_not_duplicate_entries(self):
        self.view.events = pd.DataFrame(
            {"date": ["2023-12-01", "2024-01-01"]}, index=[10, 11]
        )
        self.view.attendance = pd.DataFrame(
            {"event": [10, 10, 11, 11], "person": [1, 1, 1, 2]}
        )
        result = newcomers(self.view).set_index("Year")
        self.assertEqual(result.loc["2023", "Returned"], 1)
        self.assertEqual(result.loc["2024", "Return %"], 0)
        self.assertEqual(result.Newcomers.sum(), 2)

    def test_first_win_sorts_dates_and_skips_unknown_winner(self):
        self.view.events = pd.DataFrame(
            {
                "date": ["2024-03-01", "2024-01-01", "2023-01-01"],
                "name": ["Later", "First", "Unknown"],
                "link": ["later", "first", "unknown"],
                "winner": [1, 1, None],
            }
        )
        result = first_wins(self.view)
        self.assertEqual(result.Event.tolist(), ["First"])
        self.assertEqual(result.Player.tolist(), ["A"])

    def test_consistency_requires_ten_main_brackets_and_deduplicates(self):
        self.view.main_placings = pd.DataFrame(
            [
                *[
                    {"bracket": n, "person": 1, "place": 8 if n < 8 else 9}
                    for n in range(10)
                ],
                {"bracket": 0, "person": 1, "place": 8},
                *[{"bracket": n, "person": 2, "place": 1} for n in range(9)],
            ]
        )
        result = consistency(self.view)
        self.assertEqual(result.Player.tolist(), ["A"])
        self.assertEqual(result["Top 8 %"].tolist(), [80])
        self.assertEqual(result.Events.tolist(), [10])

    def test_characters_by_year_takes_the_date_from_the_bracket(self):
        self.view.brackets = pd.DataFrame(
            {"bracket": [1, 2], "date": ["2023-05-01", "2024-06-01"]}
        )
        self.view.games = pd.DataFrame(
            {
                "bracket": [1, 1, 2],
                "game": ["1-0", "1-1", "2-0"],
                "person": [1, 2, 1],
                "character": ["Fox", "Fox", "Marth"],
            }
        )
        result = characters_by_year(self.view).set_index(["Year", "Character"])
        self.assertEqual(result.loc[("2023", "Fox"), "Selections"], 2)
        self.assertEqual(result.loc[("2023", "Fox"), "Share %"], 100)
        self.assertEqual(result.loc[("2024", "Marth"), "Share %"], 100)

    def test_attendance_counts_distinct_players_up_to_each_event(self):
        self.view.page = {"kind": "series", "title": "Series"}
        self.view.pick = {"Where": "Offline", "Weeks": "All"}
        self.view.events = pd.DataFrame(
            {
                "date": ["2024-01-01", "2023-12-01", "2024-02-01"],
                "name": ["Second", "First", "Third"],
                "link": ["second", "first", "third"],
                "players": [2, 2, 1],
                "off_week": [False, False, False],
            },
            index=[20, 10, 11],
        )
        self.view.attendance = pd.DataFrame(
            {
                "event": [10, 10, 10, 20, 11, 11],
                "person": [1, 1, 2, 1, 2, 3],
            }
        )
        result = attendance(self.view)
        self.assertEqual(
            result.Date.tolist(), ["2023-12-01", "2024-01-01", "2024-02-01"]
        )
        self.assertEqual(result._distinct.tolist(), [2, 2, 3])

    def test_characters_reports_both_reported_share_and_all_winrates(self):
        self.view.icon = lambda character: None
        self.view.games = pd.DataFrame(
            {
                "bracket": [1, 1, 1],
                "game": ["1-0", "1-0", "1-1"],
                "person": [1, 2, 1],
                "character": ["Fox", "Marth", "Fox"],
                "won": [True, False, False],
            }
        )
        self.view.sets = pd.DataFrame(
            {"winner_score": [2, 1], "loser_score": [1, 0]}
        )
        result = characters(self.view)
        self.assertEqual(
            result.columns.tolist(),
            [
                "Character icon",
                "Character",
                "Games",
                "Players",
                "Game win %",
                "Low %",
                "High %",
                "_both_pct",
            ],
        )
        self.assertEqual(result.Character.tolist(), ["Fox", "Marth"])
        self.assertEqual(result["Game win %"].tolist(), [50, 0])
        self.assertEqual(result._both_pct.tolist(), [25.0, 25.0])

    def test_unique_players_only_goes_up_by_first_timers(self):
        self.view.page = {"kind": "series", "title": "Series"}
        self.view.pick = {"Where": "Both", "Weeks": "All"}
        self.view.events = pd.DataFrame(
            {
                "date": ["2024-01-01", "2023-12-01"],
                "name": ["Second", "First"],
                "link": ["second", "first"],
                "players": [2, 2],
                "off_week": [False, False],
                "online": [False, False],
            },
            index=[20, 10],
        )
        self.view.attendance = pd.DataFrame(
            {"event": [10, 10, 20, 20], "person": [1, 2, 2, 3]}
        )
        result = unique_players(self.view)
        self.assertEqual(result.Event.tolist(), ["First", "Second"])
        self.assertEqual(result["Players to date"].tolist(), [2, 3])
        self.assertEqual(result["First-timers"].tolist(), [2, 1])

    def test_visits_by_year_numbers_each_players_events_in_date_order(self):
        self.view.events = pd.DataFrame(
            {"date": ["2024-01-01", "2023-01-01", "2023-02-01"]}, index=[12, 10, 11]
        )
        self.view.attendance = pd.DataFrame(
            {"event": [12, 12, 10, 10, 11], "person": [1, 2, 1, 1, 1]}
        )
        result = visits_by_year(self.view).set_index("Year")
        self.assertEqual(result.index.tolist(), [2024, 2023])
        # player 1 came twice in 2023, so 2024 is their 3rd. player 2 is new in 2024
        self.assertEqual(result.loc[2023, "1st event"], 1)
        self.assertEqual(result.loc[2023, "2nd event"], 1)
        self.assertEqual(result.loc[2024, "1st event"], 1)
        self.assertEqual(result.loc[2024, "3rd or later"], 1)
        self.assertEqual(result.loc[2024, "3rd or later %"], 50)

    def test_usual_venue_ignores_capitals_and_names_ties(self):
        self.view.events = pd.DataFrame(
            {
                "date": ["2023-01-01", "2023-02-01", "2023-03-01", "2024-01-01", "2024-02-01"],
                "venue": ["The Hall", "the hall ", "Cafe", "Cafe", "The Hall"],
                "online": [False, False, False, False, True],
                "players": [10, 20, 30, 10, 20],
            }
        )
        result = usual_venues(self.view).set_index("Year")
        self.assertEqual(result.loc[2023, "Usual venue"], "The Hall")
        self.assertEqual(result.loc[2023, "Events there"], 2)
        self.assertEqual(result.loc[2024, "Usual venue"], "Cafe / Online")

        # one venue every year isn't worth a table
        self.view.events = self.view.events.iloc[:2]
        self.assertIsNone(usual_venues(self.view))

    def test_likely_range_is_wide_for_few_games_and_narrow_for_many(self):
        low, high = likely_range(pd.Series([1.0, 0.5]), pd.Series([3, 1000]))
        self.assertEqual(low.tolist(), [44, 47])
        self.assertEqual(high.tolist(), [100, 53])

    def test_return_visits_and_events_attended_count_events_per_person(self):
        self.view.attendance = pd.DataFrame(
            {
                "event": [10, 11, 12, 10, 11, 10, 10],
                "person": [1, 1, 1, 2, 2, 3, 4],
            }
        )
        visits = return_visits(self.view)
        self.assertEqual(
            visits.Reached.tolist(),
            ["1st event", "2nd event", "3rd event", "5th event"],
        )
        self.assertEqual(visits.Players.tolist(), [4, 2, 1, 0])
        self.assertEqual(
            visits["% of first-timers"].tolist(), [100.0, 50.0, 25.0, 0.0]
        )
        self.assertTrue(pd.isna(visits.Conversion.iloc[0]))
        self.assertEqual(visits.Conversion.tolist()[1:], [50.0, 50.0, 0.0])

        attended = events_attended(self.view)
        self.assertEqual(attended.Events.tolist(), [1, 2, 3])
        self.assertEqual(attended.Players.tolist(), [2, 1, 1])

    def test_retention_counts_kept_new_back_and_lapsed_by_year(self):
        self.view.events = pd.DataFrame(
            {"date": ["2023-01-01", "2023-02-01", "2024-01-01"]}, index=[10, 11, 12]
        )
        self.view.attendance = pd.DataFrame(
            {
                "event": [10, 12, 10, 11, 12, 11, 12],
                "person": [1, 1, 2, 2, 2, 3, 4],
            }
        )
        result = retention(self.view)
        self.assertEqual(result.Year.tolist(), [2024, 2023])
        self.assertEqual(result.Active.tolist(), [3, 3])
        self.assertEqual(result.New.tolist(), [1, 3])
        self.assertEqual(result.Kept.tolist(), [2, 0])
        self.assertEqual(result.Back.tolist(), [0, 0])
        self.assertEqual(result.Lapsed.tolist(), [1, 0])
        self.assertEqual(result["Retention %"].iloc[0], 66.7)
        self.assertTrue(pd.isna(result["Retention %"].iloc[1]))

    def test_most_head_to_heads_counts_sets_games_and_last_met(self):
        self.view.t.people = pd.DataFrame(
            {"name": ["A", "B", "C"], "link": ["a", "b", "c"]}, index=[1, 2, 3]
        )
        self.view.brackets = pd.DataFrame(
            {
                "bracket": [100, 101, 102],
                "date": ["2024-01-01", "2024-02-01", "2024-03-01"],
            }
        )
        self.view.sets = pd.DataFrame(
            {
                "bracket": [100, 101, 102, 100],
                "winner_person": [1, 2, 1, 1],
                "loser_person": [2, 1, 2, 3],
                "winner_score": [2, 2, 2, 2],
                "loser_score": [1, 0, 1, 0],
            }
        )
        result = most_head_to_heads(self.view)
        self.assertEqual(result.Player.tolist(), ["A", "A"])
        self.assertEqual(result.Opponent.tolist(), ["B", "C"])
        self.assertEqual(result.Sets.tolist(), [3, 1])
        self.assertEqual(result.Record.tolist(), ["2–1", "1–0"])
        self.assertEqual(result.Games.tolist(), ["4–4", "2–0"])
        self.assertEqual(result["Last met"].tolist(), ["2024-03-01", "2024-01-01"])

    def make_events(self):
        return pd.DataFrame(
            {
                "tournament": [1, 1, 2, 3, 4],
                "series": ["Alpha", "Alpha", "Alpha", "Beta", "Gamma"],
                "to_id": [9, 9, 9, 9, 9],
            },
            index=[10, 11, 12, 13, 14],
        )

    def test_combined_page_all_holds_every_series_page(self):
        with mock.patch.dict(tables.CONFIG["pages"], {"combined": "all"}):
            pages = make_pages(self.make_events())
        self.assertEqual([p["kind"] for p in pages], ["all", "series", "misc"])
        self.assertEqual(pages[0]["events"].index.tolist(), [10, 11, 12])
        self.assertEqual(pages[2]["events"].index.tolist(), [13, 14])

    def test_combined_page_can_hold_named_series_only(self):
        with mock.patch.dict(tables.CONFIG["pages"], {"combined": ["Beta"]}):
            pages = make_pages(self.make_events())
        self.assertEqual(pages[0]["title"], "Combined series")
        self.assertEqual(pages[0]["events"].index.tolist(), [13])

    def test_combined_page_can_be_turned_off(self):
        with mock.patch.dict(tables.CONFIG["pages"], {"combined": False}):
            pages = make_pages(self.make_events())
        self.assertEqual([p["kind"] for p in pages], ["series", "misc"])

    def test_section_on_reads_config_sections(self):
        with mock.patch.dict(stats.CONFIG, {"sections": {"Characters": False}}):
            self.assertFalse(section_on("Characters"))
            self.assertTrue(section_on("Numbers"))

    def test_site_settings_reads_matrix_and_compare_choices(self):
        choices = {"matrix": {"max_characters": 12}, "pages": {"compare_series": False}}
        with mock.patch.dict(stats.CONFIG, choices):
            settings = site_settings().iloc[0]
        self.assertEqual(settings["Matrix characters"], 12)
        self.assertFalse(settings["Compare series"])


class DetailSheetsTest(unittest.TestCase):
    def setUp(self):
        events = pd.DataFrame(
            {
                "name": ["Den 1", "Den 2"],
                "link": ["https://www.start.gg/den-1", "https://www.start.gg/den-2"],
                "date": ["2024-01-01", "2024-01-08"],
                "series": ["The Den", "The Den"],
                "game": ["Ultimate", "Ultimate"],
                "online": [False, True],
                "off_week": [False, True],
            },
            index=["1-Ultimate", "2-Ultimate"],
        )
        self.events = events
        self.t = SimpleNamespace(
            icons={},
            people=pd.DataFrame(
                {"name": ["A", "A", "B"], "link": ["https://www.start.gg/a", None, None]},
                index=["1", "2", "3"],
            ),
            attendance=pd.DataFrame(
                {
                    "event": ["1-Ultimate", "1-Ultimate", "2-Ultimate", "9-Melee"],
                    "person": ["1", "2", "1", "3"],
                }
            ),
            brackets=pd.DataFrame(
                {"bracket": [100, 200, 900], "event": ["1-Ultimate", "2-Ultimate", "9-Melee"]}
            ),
            games=pd.DataFrame(
                {
                    "bracket": [100, 100, 100, 100, 100, 200, 200, 900, 900],
                    "game": ["g1", "g1", "g2", "g2", "g3", "g4", "g4", "g9", "g9"],
                    "character": [
                        "Fox", "Marth",
                        "Fox", "Random",
                        "Fox",
                        "Fox", "Fox",
                        "Sheik", "Peach",
                    ],
                    "won": [True, False, True, False, True, False, True, True, False],
                }
            ),
        )

    def test_event_players_has_a_row_per_player_per_event(self):
        result = event_players(self.t, self.events)
        self.assertEqual(result.Event.tolist(), ["Den 1", "Den 1", "Den 2"])
        self.assertEqual(result.Where.tolist(), ["Offline", "Offline", "Online"])
        self.assertEqual(result.Weeks.tolist(), ["On", "On", "Off"])
        # two people named A stay two people
        self.assertEqual(result.Player.tolist(), ["A", "A", "A"])
        self.assertEqual(result._person.tolist(), ["1", "2", "1"])

    def test_character_games_pairs_winner_and_loser_and_drops_the_rest(self):
        result = character_games(self.t, self.events)
        # g2 had a random pick and g3 only one report, so they drop. g4 is a mirror and stays
        self.assertEqual(result["Winner character"].tolist(), ["Fox", "Fox"])
        self.assertEqual(result["Loser character"].tolist(), ["Marth", "Fox"])
        self.assertEqual(result.Where.tolist(), ["Offline", "Online"])
        self.assertEqual(result.Series.tolist(), ["The Den", "The Den"])

    def test_most_events_keeps_the_person_id(self):
        view = object.__new__(View)
        view.t = self.t
        view.pick = {"Game": "Ultimate"}
        view.events = self.events
        view.attendance = self.t.attendance[self.t.attendance.event != "9-Melee"]
        view.games = self.t.games.assign(person="1").iloc[:0]
        result = most_events(view)
        self.assertEqual(result._person.tolist(), ["1", "2"])
        self.assertEqual(result.Events.tolist(), [2, 1])


class DoublesTest(unittest.TestCase):
    def setUp(self):
        # bracket 1: A and B beat C and D. bracket 2: B and A win, signed up the other way round, over
        # A's old partner C, who has nobody listed with them
        placings = pd.DataFrame(
            [
                (1, "e1", "a", 1), (1, "e1", "b", 1),
                (1, "e2", "c", 2), (1, "e2", "d", 2),
                (2, "e3", "b", 1), (2, "e3", "a", 1),
                (2, "e4", "c", 2),
                (3, "e5", "a", 1),
            ],
            columns=["bracket", "entrant", "person", "place"],
        ).assign(date="2024-01-01")
        sets = pd.DataFrame(
            [
                (1, "e1", "e2", False),
                (1, "e2", "e1", True),
                (1, "e2", "e1", False),
                (2, "e3", "e4", False),
            ],
            columns=["bracket", "winner", "loser", "dq"],
        )
        self.view = object.__new__(View)
        self.view.teams = doubles_teams(placings, [1, 2])
        self.view.team_sets = doubles_sets(sets, self.view.teams)
        people = pd.DataFrame({"name": ["Ann", "Bo", "Cy", "Di"]}, index=list("abcd"))
        self.view.t = SimpleNamespace(people=people.assign(link=None))

    def test_a_team_is_the_same_two_people_in_any_order(self):
        result = doubles(self.view).set_index("Team")
        self.assertEqual(result.index.tolist(), ["Ann & Bo", "Cy & Di"])
        self.assertEqual(result.Wins.tolist(), [2, 0])
        self.assertEqual(result.Events.tolist(), [2, 1])
        # the disqualification and the set against a half-known team don't count
        self.assertEqual(result["Sets won"].tolist(), [1, 1])
        self.assertEqual(result["Sets lost"].tolist(), [1, 1])
        self.assertEqual(result["Set win %"].tolist(), [50, 50])

    def test_both_partners_get_the_win(self):
        result = doubles_by_partner(self.view).set_index("Player")
        self.assertEqual(result.Wins.to_dict(), {"Ann": 2, "Bo": 2})
        self.assertEqual(result.loc["Ann", "Won with"], "Bo (2)")


class EventNumbersTest(unittest.TestCase):
    def test_numbers_are_read_however_the_to_typed_them(self):
        for name, number in {
            "Tech Chase Tuesday #142": 142,
            "The Den 3": 3,
            "The Hive XXIII": 23,
            "MCC - The Ultimate Colosseum XIV (Canned Food Drive)": 14,
            "Crouching Tigers 36: We Forgot to Title The Last Two": 36,
            "Tech Chase Tuesday ($100 POT BONUS)": None,
            "Frame One: a Melee, PM, and 64 tournament": None,
            "Super Smash Con 2024": None,
        }.items():
            self.assertEqual(number_in_name(name), number, name)

    def test_a_name_without_a_number_is_one_past_the_one_before(self):
        events = pd.DataFrame(
            [
                (1, "Den", "Den", "2024-01-01", False),
                (2, "Den #2", "Den", "2024-01-08", False),
                (2, "Den #2", "Den", "2024-01-08", False),
                (3, "Den Off-Week 9", "Den", "2024-01-10", True),
                (4, "Den #3", "Den", "2024-01-15", False),
                (5, "Den Finale", "Den", "2024-01-22", False),
                (6, "Cup", "Cup", "2024-02-01", False),
                (7, "Cup", "Cup", "2024-02-02", False),
            ],
            columns=["tournament", "name", "series", "date", "off_week"],
        )
        numbers = number_events(events).tolist()
        self.assertEqual(numbers[:3], [1, 2, 2])
        self.assertTrue(pd.isna(numbers[3]))
        self.assertEqual(numbers[4:6], [3, 4])
        # a series that doesn't number its events gets none
        self.assertTrue(pd.isna(numbers[6]) and pd.isna(numbers[7]))


class RatingsTest(unittest.TestCase):
    def sets(self, rows):
        columns = ["game", "date", "winner_person", "loser_person"]
        return pd.DataFrame(rows, columns=columns)

    def test_chances_only_use_earlier_days_and_the_same_game(self):
        sets = self.sets(
            [
                ("Ultimate", "2024-01-02", "b", "a"),
                ("Ultimate", "2024-01-01", "a", "b"),
                ("Ultimate", "2024-01-01", "a", "b"),
                ("Melee", "2024-01-03", "a", "b"),
            ]
        )
        result = pregame_chances(sets).sort_index()
        # everyone starts even, and the second set that day doesn't know about the first
        self.assertEqual(result.chance[1], 0.5)
        self.assertEqual(result.chance[2], 0.5)
        # the next day a has two wins, so b beating them was less likely
        self.assertLess(result.chance[0], 0.5)
        self.assertEqual(result.winner_before[0], 2)
        # melee is its own rating
        self.assertEqual(result.chance[3], 0.5)
        self.assertEqual(result.winner_before[3], 0)

    def test_only_normal_singles_gets_a_chance(self):
        brackets = pd.DataFrame(
            [
                (1, "Ultimate Singles", True, True),
                (2, "Squad Strike", True, False),
                (3, "Redemption", False, False),
            ],
            columns=["bracket", "bracket_name", "main", "called_singles"],
        ).assign(game="Ultimate", date="2024-01-01")
        sets = pd.DataFrame(
            {
                "bracket": [1, 1, 2, 3],
                "set": [10, 11, 12, 13],
                "winner_person": "a",
                "loser_person": "b",
                "dq": [False, True, False, False],
            }
        )
        rated = add_chances(sets, brackets).chance.notna()
        self.assertEqual(rated.tolist(), [True, False, False, False])

    def test_notable_upsets_need_history_and_a_long_shot(self):
        view = object.__new__(View)
        view.sets = pd.DataFrame(
            {
                "bracket": 1,
                "winner_person": "a",
                "loser_person": "b",
                "winner_score": [3.0, 3.0, None, 3.0],
                "loser_score": [2.0, 1.0, None, 0.0],
                "chance": [0.2, 0.05, 0.1, 0.4],
                "winner_before": [30, 3, 30, 30],
                "loser_before": 30,
            }
        )
        view.brackets = pd.DataFrame(
            {"bracket": [1], "name": ["Den"], "link": ["den"], "date": ["2024-01-01"]}
        )
        people = pd.DataFrame({"name": ["Ann", "Bo"], "link": None}, index=["a", "b"])
        view.t = SimpleNamespace(people=people)
        result = notable_upsets(view)
        self.assertEqual(result["Winner's chance %"].tolist(), [10, 20])
        self.assertTrue(pd.isna(result.Score[0]))  # that one was reported without a score
        self.assertEqual(result.Score[1], "3–2")


class NextEventTest(unittest.TestCase):
    def tournament(self, n, owner=1, days=7, events=("Melee",), **more):
        return {
            "id": n,
            "name": f"The Den {n}",
            "slug": f"tournament/den-{n}",
            "startAt": time.time() + days * 86400,
            "owner": {"id": owner},
            "city": "Rochester",
            "isOnline": False,
            "events": [{"videogame": {"displayName": game}} for game in events],
            **more,
        }

    def test_only_soon_tournaments_from_known_tos_count(self):
        found = [
            self.tournament(3, days=20),
            self.tournament(2),
            self.tournament(4, owner=99),  # nobody has heard of this TO
            self.tournament(5, days=4000),
            self.tournament(6, events=()),
        ]
        online = self.tournament(7, isOnline=True, city=None, days=1)
        saved = []
        with (
            mock.patch("scrape.AREA", {"name": "", "center": "", "radius": ""}),
            mock.patch.dict("scrape.CONFIG", next_event={"days": 180}),
            mock.patch.dict(
                "scrape.CONFIG", scraper={"local_to": 3, "series": [], "skip": []}
            ),
            mock.patch("scrape.startgg.search_tournaments", return_value=found),
            mock.patch("scrape.startgg.tournaments_run_by", return_value=[online]),
            mock.patch("scrape.write_json", lambda file, rows: saved.extend(rows)),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            scrape.find_upcoming([self.tournament(1)] * 3)
        self.assertEqual([t["id"] for t in saved], [7, 2, 3])

    def test_each_one_goes_on_its_series_page(self):
        seven_pm = datetime(2027, 1, 5, 19, 0, tzinfo=ZoneInfo("America/New_York"))
        midnight = datetime(2027, 1, 6, 0, 0, tzinfo=ZoneInfo("America/New_York"))
        den = self.tournament(8, venueAddress="1 Main St")
        den["startAt"] = int(seven_pm.timestamp())
        cup = self.tournament(9, name="Brand New Cup", isOnline=True)
        cup["startAt"] = int(midnight.timestamp())

        upcoming = read_upcoming([den, cup], {"den": "The Den"})
        self.assertEqual(upcoming.Date[0], "Tuesday, January 5, 2027")
        self.assertEqual(upcoming.Time[0], "7:00 PM EST")
        self.assertTrue(pd.isna(upcoming.Time[1]))  # no time picked yet
        self.assertEqual(upcoming.Venue.tolist(), ["1 Main St", "Online"])

        t = SimpleNamespace(upcoming=upcoming)

        def on_page(page):
            return next_event(t, pd.DataFrame({"page": [page]})).Event.tolist()

        self.assertEqual(on_page("The Den"), ["The Den 8"])
        self.assertEqual(on_page("Misc. events"), ["Brand New Cup"])
        self.assertEqual(on_page("The Hive"), [])


class SheetNamesTest(unittest.TestCase):
    """The site asks for sheets and settings by name. a name spelled differently on either
    side would quietly turn a feature off, so these check the two sides agree."""

    def app_js(self):
        site = Path(__file__).parent.parent / "site" / "app.js"
        return site.read_text(encoding="utf-8")

    def test_detail_sheets_match_what_the_site_asks_for(self):
        asked = set(re.findall(r'detailRows\("([^"]+)"\)', self.app_js()))
        read_directly = set(re.findall(r'book\["([^"]+)"\]', self.app_js()))
        self.assertLessEqual(asked, set(stats.DETAILS))
        self.assertLessEqual(set(stats.DETAILS), asked | read_directly)

    def test_sheets_the_site_reads_directly_are_made(self):
        made = {"Pages", "Views", "Site settings"} | set(stats.CARDS) | set(stats.DETAILS)
        asked = set(re.findall(r'book\["([^"]+)"\]', self.app_js()))
        self.assertTrue(asked)
        self.assertLessEqual(asked, made)

    def test_settings_the_site_asks_for_are_made(self):
        asked = set(re.findall(r'setting\("([^"]+)"', self.app_js()))
        self.assertTrue(asked)
        self.assertLessEqual(asked, set(site_settings().columns))


if __name__ == "__main__":
    unittest.main()
