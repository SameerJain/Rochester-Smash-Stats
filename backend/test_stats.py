"""Small fixtures for repeat entries, missing winners and main-bracket counts."""

import unittest
from types import SimpleNamespace

import pandas as pd

from stats import (
    View,
    attendance,
    characters_by_year,
    consistency,
    first_wins,
    newcomers,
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
        self.assertEqual(result.Date.tolist(), ["2023-12-01", "2024-01-01", "2024-02-01"])
        self.assertEqual(result._distinct.tolist(), [2, 2, 3])


if __name__ == "__main__":
    unittest.main()
