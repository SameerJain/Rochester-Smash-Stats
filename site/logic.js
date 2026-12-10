// The counting behind the who-popups, the series compare, and the matchup matrix.
// Nothing here touches the page, so site/logic.test.mjs can check it in node on its own.
// app.js feeds these functions the detail sheets' rows that fit the view showing.

export function compare(a, b) {
  if (a == null) return b == null ? 0 : 1;
  if (b == null) return -1;
  return typeof a === "number" ? a - b : String(a).localeCompare(String(b));
}

// a detail sheet's rows that belong in the view. their Where is Offline or Online and their
// Weeks is On or Off, so a view of Both or All weeks keeps every row
export function detailRowsForView(rows, view) {
  return rows.filter(
    (row) =>
      row.Game === view.Game &&
      (view.Where === "Both" || row.Where === view.Where) &&
      (view.Weeks === "All" || row.Weeks === view.Weeks),
  );
}

export function datesOf(events) {
  return events.map((event) => event.Date).sort();
}

// each player's events, by who they are
export function eventsByPerson(rows) {
  const people = new Map();
  for (const row of rows) {
    const person = String(row._person);
    if (!people.has(person)) people.set(person, []);
    people.get(person).push(row);
  }
  return people;
}

// the years one player's events fall in
export function yearsPlayed(events) {
  const played = new Set();
  for (const event of events) played.add(Number(event.Date.slice(0, 4)));
  return played;
}

// the year before this one in a sorted list of years, which skips years with no events,
// the same way the Retention card's counts were worked out
export function lastYearBefore(years, year) {
  return years[years.indexOf(year) - 1];
}

// whether a player who played in these years is in one of the Retention card's counts for year.
// kept played last year too, back played before but skipped last year, and lapsed played last
// year but not this one
export function inRetentionGroup(played, year, lastYear, column) {
  const thisYear = played.has(year);
  const last = played.has(lastYear);
  let before = false;
  for (const other of played) {
    if (other < year) before = true;
  }
  if (column === "Active") return thisYear;
  if (column === "New") return thisYear && !before;
  if (column === "Kept") return thisYear && last;
  if (column === "Back") return thisYear && before && !last;
  return last && !thisYear; // lapsed
}

// who went to each event, by the event's start.gg link
export function playersByEvent(rows) {
  const players = new Map();
  for (const row of rows) {
    const key = row["Event link"];
    if (!players.has(key)) players.set(key, new Set());
    players.get(key).add(String(row._person));
  }
  return players;
}

// one chart line per series, with the running count of different players on it
export function seriesLines(events, players) {
  const bySeries = new Map();
  for (const event of events) {
    if (!bySeries.has(event.Series)) bySeries.set(event.Series, []);
    bySeries.get(event.Series).push(event);
  }

  const lines = [];
  for (const [series, rows] of bySeries) {
    const seen = new Set();
    const ordered = [...rows].sort((a, b) => compare(a.Date, b.Date));
    for (const row of ordered) {
      for (const person of players.get(row["Event link"]) || []) seen.add(person);
      lines.push({
        ...row,
        _line: series,
        _joined: true,
        _distinct: seen.size,
      });
    }
  }
  return lines;
}

// one series' totals. its players are the different people who went to its events, so nobody is
// counted twice for going to two of them
export function totalsOf(name, events, players) {
  const people = new Set();
  let entries = 0;
  let biggest = 0;
  let first = null;
  let latest = null;
  for (const event of events) {
    entries += event.Players;
    biggest = Math.max(biggest, event.Players);
    if (first === null || event.Date < first) first = event.Date;
    if (latest === null || event.Date > latest) latest = event.Date;
    for (const person of players.get(event["Event link"]) || []) {
      people.add(person);
    }
  }
  const average = events.length
    ? Math.round((entries / events.length) * 10) / 10
    : 0;
  return {
    Series: name,
    "Series link": events[0]?.["Series link"] ?? null,
    Events: events.length,
    Players: people.size,
    Entries: entries,
    Average: average,
    Biggest: biggest,
    First: first,
    Latest: latest,
  };
}

// a row per series, and a Together row when more than one is given. together's players are
// everyone who went to any of them, counted once each, and it has no page of its own to link to
export function seriesTotals(names, events, players) {
  const totals = [];
  for (const name of names) {
    const own = events.filter((event) => event.Series === name);
    totals.push(totalsOf(name, own, players));
  }
  if (names.length > 1) {
    const together = totalsOf("Together", events, players);
    together["Series link"] = null;
    totals.push(together);
  }
  return totals;
}

// how strong a matrix cell's colour is: barely there for a few games, stronger as the win rate
// moves away from half
export function winShade(share, played) {
  let strength = 0.06;
  if (played >= 3) {
    strength = Math.min(0.45, Math.abs(share - 0.5) * 1.6 + 0.05);
  }
  const rgb = share >= 0.5 ? "44, 160, 42" : "228, 87, 86";
  return `rgba(${rgb}, ${strength})`;
}

// the top characters by games played, counting a game for both characters in it, and each
// pairing's record both ways round: games won by the first character, and games played.
// picked is the set of ticked series to keep, or empty to keep them all
export function matchupRecords(games, picked, limit) {
  let rows = games;
  if (picked.size) rows = rows.filter((game) => picked.has(game.Series));

  const counts = new Map();
  for (const game of rows) {
    const winner = game["Winner character"];
    const loser = game["Loser character"];
    counts.set(winner, (counts.get(winner) || 0) + 1);
    counts.set(loser, (counts.get(loser) || 0) + 1);
  }
  const names = [...counts.entries()]
    .sort((a, b) => b[1] - a[1] || compare(a[0], b[0]))
    .slice(0, limit)
    .map((entry) => entry[0]);

  const inMatrix = new Set(names);

  const records = new Map();
  const recordGame = (rowName, columnName, won) => {
    const key = `${rowName} vs ${columnName}`;
    if (!records.has(key)) records.set(key, [0, 0]);
    const record = records.get(key);
    record[1] += 1;
    if (won) record[0] += 1;
  };
  for (const game of rows) {
    const winner = game["Winner character"];
    const loser = game["Loser character"];
    if (!inMatrix.has(winner) || !inMatrix.has(loser)) continue;
    recordGame(winner, loser, true);
    recordGame(loser, winner, false);
  }
  return { names, records };
}
