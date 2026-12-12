// Checks on site/logic.js, the counting the site does in the browser.
// run: node --test site/logic.test.mjs

import assert from "node:assert/strict";
import { test } from "node:test";
import {
  charactersIn,
  detailRowsForView,
  eventsByPerson,
  inRetentionGroup,
  lastYearBefore,
  matchupRecords,
  opponentsOf,
  playersByEvent,
  seriesLines,
  seriesTotals,
  sharesByYear,
  totalsUpTo,
  winnersUpTo,
  winShade,
  yearsPlayed,
} from "./logic.js";

test("detail rows keep only the view showing", () => {
  const rows = [
    { Game: "Ultimate", Where: "Offline", Weeks: "On" },
    { Game: "Ultimate", Where: "Online", Weeks: "On" },
    { Game: "Ultimate", Where: "Offline", Weeks: "Off" },
    { Game: "Melee", Where: "Offline", Weeks: "On" },
  ];
  const both = { Game: "Ultimate", Where: "Both", Weeks: "All" };
  assert.equal(detailRowsForView(rows, both).length, 3);

  const on = { Game: "Ultimate", Where: "Offline", Weeks: "On" };
  const shown = detailRowsForView(rows, on);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].Weeks, "On");
});

test("retention groups follow the backend's meanings", () => {
  const kept = yearsPlayed([{ Date: "2023-05-01" }, { Date: "2024-05-01" }]);
  const back = yearsPlayed([{ Date: "2022-05-01" }, { Date: "2024-05-01" }]);
  const lapsed = yearsPlayed([{ Date: "2023-05-01" }]);
  const newbie = yearsPlayed([{ Date: "2024-05-01" }]);

  const years = [2022, 2023, 2024];
  const lastYear = lastYearBefore(years, 2024);
  assert.equal(lastYear, 2023);
  assert.equal(lastYearBefore(years, 2022), undefined);

  assert.equal(inRetentionGroup(kept, 2024, lastYear, "Kept"), true);
  assert.equal(inRetentionGroup(kept, 2024, lastYear, "New"), false);
  assert.equal(inRetentionGroup(back, 2024, lastYear, "Back"), true);
  assert.equal(inRetentionGroup(lapsed, 2024, lastYear, "Lapsed"), true);
  assert.equal(inRetentionGroup(newbie, 2024, lastYear, "New"), true);
  assert.equal(inRetentionGroup(newbie, 2024, lastYear, "Active"), true);
  assert.equal(inRetentionGroup(lapsed, 2024, lastYear, "Active"), false);
});

test("together counts each player once however many series they went to", () => {
  // two events, one per series. ana went to both, bob to the first, cid to the second
  const detail = [
    { "Event link": "e1", _person: "ana" },
    { "Event link": "e1", _person: "bob" },
    { "Event link": "e2", _person: "ana" },
    { "Event link": "e2", _person: "cid" },
  ];
  const events = [
    { Series: "A", Players: 2, Date: "2024-02-01", "Event link": "e2" },
    { Series: "B", Players: 2, Date: "2024-01-01", "Event link": "e1" },
  ];
  const players = playersByEvent(detail);
  const totals = seriesTotals(["B", "A"], events, players);
  assert.equal(totals[0].Players, 2);
  assert.equal(totals[1].Players, 2);

  const together = totals[2];
  assert.equal(together.Series, "Together");
  assert.equal(together.Players, 3); // ana, bob and cid, ana counted once
  assert.equal(together.Entries, 4); // entries add up, players do not
  assert.equal(together.Events, 2);
  assert.equal(together["Series link"], null);

  // the chart line for A counts ana once, at her second of its events
  const lines = seriesLines(events, players);
  const lineA = lines.filter((line) => line._line === "A");
  assert.equal(lineA[0]._distinct, 2);
});

test("people are grouped by id, not tag", () => {
  const rows = [
    { _person: 7, Player: "Same Tag" },
    { _person: 9, Player: "Same Tag" },
    { _person: 7, Player: "Same Tag" },
  ];
  const people = eventsByPerson(rows);
  assert.equal(people.size, 2);
  assert.equal(people.get("7").length, 2);
});

test("matrix records count each game both ways round", () => {
  const games = [
    { Series: "S", "Winner character": "Mario", "Loser character": "Luigi" },
    { Series: "S", "Winner character": "Mario", "Loser character": "Luigi" },
    { Series: "S", "Winner character": "Luigi", "Loser character": "Mario" },
    { Series: "S", "Winner character": "Mario", "Loser character": "Fox" },
    { Series: "T", "Winner character": "Fox", "Loser character": "Mario" },
  ];
  const all = matchupRecords(games, new Set(), 20);
  assert.deepEqual(all.records.get("Mario vs Luigi"), [2, 3]);
  assert.deepEqual(all.records.get("Luigi vs Mario"), [1, 3]);
  assert.equal(all.records.get("Fox vs Fox"), undefined);

  // keeping only series S drops the last game
  const onlyS = matchupRecords(games, new Set(["S"]), 20);
  assert.deepEqual(onlyS.records.get("Mario vs Fox"), [1, 1]);
  assert.deepEqual(onlyS.records.get("Fox vs Mario"), [0, 1]);

  // the cap keeps the most played characters
  const capped = matchupRecords(games, new Set(), 2);
  assert.equal(capped.names.length, 2);
  assert.equal(capped.names.includes("Mario"), true);
});

test("cell colours are faint for few games and stronger away from half", () => {
  assert.equal(winShade(0.9, 2), "rgba(44, 160, 42, 0.06)");
  assert.match(winShade(0.9, 10), /0\.4[0-9]/);
  assert.match(winShade(0.1, 10), /228, 87, 86/);
});

test("one character's matchups leave out mirrors and count both results", () => {
  const game = (winner, loser) => ({
    "Winner character": winner,
    "Loser character": loser,
  });
  const games = [
    game("Fox", "Marth"),
    game("Marth", "Fox"),
    game("Fox", "Marth"),
    game("Fox", "Fox"),
    game("Peach", "Fox"),
    game("Peach", "Marth"),
  ];
  assert.deepEqual(charactersIn(games), ["Fox", "Marth", "Peach"]);
  assert.deepEqual(opponentsOf(games, "Fox"), [
    { Opponent: "Marth", Games: 3, Won: 2, Lost: 1, "Win %": 67 },
    { Opponent: "Peach", Games: 1, Won: 0, Lost: 1, "Win %": 0 },
  ]);
});

test("characters by year is a row per character with a 0 for a year off", () => {
  const rows = [
    { Year: "2024", Character: "Fox", Selections: 3, "Share %": 100 },
    { Year: "2023", Character: "Fox", Selections: 1, "Share %": 20 },
    { Year: "2023", Character: "Marth", Selections: 4, "Share %": 80 },
    { Year: "2023", Character: "Peach", Selections: 5, "Share %": 0 },
  ];
  assert.deepEqual(sharesByYear(rows), [
    { Character: "Peach", "2023 %": 0, "2024 %": 0 },
    { Character: "Fox", "2023 %": 20, "2024 %": 100 },
    { Character: "Marth", "2023 %": 80, "2024 %": 0 },
  ]);
});

test("totals by a date count a person once across games", () => {
  const event = (link, date, players) => ({ "Event link": link, Date: date, Players: players });
  const events = [
    event("den-1", "2024-01-01", 2), // ultimate
    event("den-1", "2024-01-01", 1), // melee
    event("den-2", "2024-01-08", 4), // start.gg has no player list for this one
    event("den-3", "2024-01-15", 1),
  ];
  const people = [
    { Date: "2024-01-01", _person: 1 },
    { Date: "2024-01-01", _person: 2 },
    { Date: "2024-01-01", _person: 1 },
    { Date: "2024-01-15", _person: 3 },
  ];
  assert.deepEqual(totalsUpTo(events, people, "2024-01-08"), {
    Tournaments: 2, Events: 3, Entries: 7, "Unique players": 2,
  });
  assert.equal(totalsUpTo(events, people, null)["Unique players"], 3);
  assert.equal("Unique players" in totalsUpTo(events, [], null), false);
});

test("winners by a date are per game, and two people with one tag stay apart", () => {
  const event = (date, game, winner, link) => ({
    Date: date, Game: game, Winner: winner, "Winner link": link,
  });
  const events = [
    event("2024-01-01", "Ultimate", "Ace", "user/1"),
    event("2024-01-08", "Ultimate", "Ace", "user/2"),
    event("2024-01-15", "Ultimate", "Ace", "user/2"),
    event("2024-01-01", "Melee", null, null),
  ];
  const wins = (found) => found.map(({ game, rows }) => [game, rows.map((row) => row.Wins)]);
  assert.deepEqual(wins(winnersUpTo(events, "2024-01-08")), [["Ultimate", [1, 1]], ["Melee", []]]);
  assert.deepEqual(wins(winnersUpTo(events, null)), [["Ultimate", [2, 1]], ["Melee", []]]);
});
