# start.gg tournament series parser

Stats for every Smash tournament in a series or around a city, pulled from start.gg. There's a page for each
series, one for all of them together, and one for the one-offs. Each page can be narrowed down by game, by
offline or online, and for series that have them, by on weeks or off weeks.

Python pulls the data and works out the numbers, and saves them as Excel files. The site is plain HTML, CSS and
JavaScript that reads those Excel files.

The [Monday Night SmashBall](https://monday-night-smashball.vercel.app) and
[UB Smash](https://ub-smash.vercel.app) pages are the references for the stats sections.
Newcomers and return rates follow first recorded appearances in the selected view. Consistency counts
main singles brackets, with a minimum of 10 entered. First wins are the earliest recorded main-bracket
wins within that view, rather than a claim about a player's whole career.

## Screenshots

The all-of-Rochester page: the numbers up top, then the attendance chart with its play button and running tally.

![All of Rochester page](screenshots/all-page.jpg)

A series page: MCC's attendance line with its 10-event average and yearly trend lines.

![MCC series page](screenshots/series-page.jpg)

The matchup matrix on the Characters cards: each cell is the row character's record against the column
character, green or red by win rate. Clicking a cell lights up its row and column.

![Matchup matrix](screenshots/matchup-matrix.jpg)

## Setup

You need Python 3.11 or newer.

```
pip install -r requirements.txt
```

Then get a start.gg API token (start.gg → Developer Settings → Personal Access Tokens) and put it in a file
called `.env` in this folder:

```
STARTGG_TOKEN=your token here
```

`.env` is in `.gitignore`, so it never gets committed.

## Running it

```
python backend/update.py    pulls anything new from start.gg and rebuilds everything
python backend/serve.py     shows the site at http://127.0.0.1:4321
```

The first update pulls every bracket ever run in range, which takes about two hours, because start.gg
only allows 80 requests a minute. After that it only asks for what's new, so it takes a few minutes.

To keep it up to date on Windows, this runs the update every morning at 6:

```
schtasks /Create /SC DAILY /ST 06:00 /TN "start.gg parser update" /TR "cmd /c cd /d \"C:\path\to\this\folder\" && python backend\update.py >> update.log 2>&1"
```

## How it works

There are three steps, and `update.py` runs them in order.

1. **`backend/scrape.py`** asks start.gg for tournaments and saves them in `data/`, unchanged.
2. **`backend/tables.py`** turns that into tables: who's who, which series each tournament is in, and every
   placing, set and game. It saves them in the workbook in `data/` (named after your project), so you can look at all of it in Excel.
3. **`backend/stats.py`** works out each page's numbers and saves one Excel file per page in `site/data/`.

The site, in `site/`, reads those files. `xlsx.js` reads an Excel file, `charts.js` draws the charts, `map.js`
draws the maps, and `app.js` does the rest.

### How tournaments are found

A tournament gets in one of four ways. The `Tournaments` sheet in the workbook in `data/` says which one
for each tournament, in the "Found by" column.

- **area**: it's within 30 miles of downtown Rochester. That distance is `radius` in `config.toml`. Delete `[area]` to follow only named series instead, wherever they are.
- **TO**: it's an online tournament run by a TO who's run at least 3 in the area. Online tournaments have no
  address, so this is the only way to find them.
- **series**: its name has one of the series names listed in `config.toml`.
- **added**: its link is listed in `config.toml`.

Only Smash games count: Melee, P+/PM, Smash 64, Brawl, Smash 4, Ultimate, and both Rivals of
Aether games. A bracket with fewer than 2 entrants never ran, so it's left out.

### How they're sorted into series

A tournament's series is its name without the number, week or subtitle. "Tech Chase Tuesday #142" goes in Tech
Chase Tuesday, and "TPG Off-Week 3 (Online)" goes in TPG. Two series are one when one name is inside the other
and the same TO ran both, like "AGN Roc City Run Back" and "Roc City Run Back".

A series with 2 or more tournaments gets its own page. The rest are one-offs, and go on the Misc. events page
instead of the others, the way casual one-off events are kept apart on the UB Smash site.

An event is one game at one tournament. Its main bracket, which counts for winners and upsets, is its biggest
bracket with "singles" in the name. A tournament with "off week" in its name is an off week.

### Who's who

start.gg gives every player an id, but the same person can end up with more than one: a TO can type someone in
by hand instead of picking their account, and people sometimes make a new account. `backend/people.py` only
folds the obvious cases together:

- an entry typed in by hand, under the same tag as someone's account
- a new account under the same tag, that started after the old one stopped being used

Two people with the same tag are never merged if they were in the same bracket, or used their accounts at the
same time. Every merge is in the `Merged accounts` sheet of the workbook in `data/`.

### What some of the cards count

- **Next event** is the soonest tournament still to come, with any others after it. `scrape.py` looks for them on
  every update and keeps the ones run by a TO who's already in the data, since anyone can make a tournament with any
  name. It comes off the page once it starts, and with nothing posted there's no card.
- **Series history** reads the number out of each event's name, like the 142 in "Tech Chase Tuesday #142", the 3 in
  "The Den 3" or the 23 in "The Hive XXIII". A name without one counts as the next number. Press Play and the totals
  and top winners count up with the chart. Those two cover every game on the page.
- **First and second visits** splits each year's entries into players at their 1st event, their 2nd, or a later one.
- **Doubles** goes by the two people on a team, so it's the same team however they signed up. A win counts for both
  of them in the by-partner card. Triples and teams with someone who isn't on start.gg only show in the results.
- **Characters** has a 95% range next to each win rate: where it would probably end up with a lot more games. The
  chart leaves out characters with under 20 games.
- **Upsets** goes by seed. **Notable upsets** goes by results: `backend/ratings.py` rates every player in each game
  from their earlier sets, and the card lists the wins that were least likely that day. Tried on 40,000 sets, players
  it gave 60 to 70% won 68% of the time, and players it gave 80 to 90% won 88%.

## Changing things

Everything you'd want to change is in two files:

- **`config.toml`**: the project name, where to search and how far, which games count, series to pull in from anywhere,
  tournaments to add or skip, series names when the automatic name comes out wrong, which cards the site shows,
  under `[sections]`, and under `[pages]` which series the combined page holds, how many of them get their
  own line on its attendance chart, and whether the combined page offers boxes to tick series and compare
  them (`compare_series`). Under `[matrix]`, how many characters the matchup matrix shows. Under `[characters]`, how
  many games a character needs for the win rate chart. Under `[next_event]`, how far ahead to look. Under `[upsets]`,
  how long a shot a win has to be, and how many sets both players need first.
- **`people.toml`**: player ids that are one person, and player ids to never merge.

Under `[sections]`, set a card to `false` and the parser leaves it out of the page files, so the site does not show
it. There is nothing else to change: a section only shows when its sheet is in the page file, and a section with no
cards left goes away too. A card left out of `[sections]` counts as on.

Two rows in `[sections]` are not cards: `Event players` and `Character games`. They are detail sheets the
parser saves once in each page file, one row per person at each event and one row per game where both players
reported a character. The site works things out from them as you click: clicking a bar or a count lists who is
behind it, the matrix cell colours come from the character games, and the combined page's series boxes count
each player once however many of the ticked series they went to. Turning `Event players` off takes those clicks
and the boxes away (the numbers themselves stay), along with the unique players in Series history. Turning
`Character games` off takes the matrix and the one-character matchups away. Both off makes every page file smaller.

After changing either one, run `python backend/update.py`. To pull one series' brackets again without
searching for new tournaments:

```
python backend/scrape.py --only "Tech Chase Tuesday"
```

The counting the site does in the browser (who is behind a number, the series compare totals, the
matrix records) lives in `site/logic.js` with nothing about the page in it, so it can be checked
without a browser. The backend checks are in `backend/test_stats.py`, the browser-side ones in
`site/logic.test.mjs`:

```
cd backend && python -m unittest test_stats
node --test site/logic.test.mjs
```

## Files

```
config.toml          what to pull from start.gg
package.json         says the site's JavaScript is ES modules, for the node tests
people.toml          fixes for who's who
backend/
  settings.py        where everything is, and the two files above
  startgg.py         every request to start.gg
  scrape.py          step 1: finds tournaments, past and upcoming, and pulls their brackets
  people.py          who's who
  tables.py          step 2: the tables, and the workbook in data/
  ratings.py         how likely each set's winner was to win it, for Notable upsets
  stats.py           step 3: every page's numbers, in site/data/, plus the detail sheets
  test_stats.py      checks on all three steps
  update.py          runs all three steps
  serve.py           shows the site on this computer
data/                what start.gg sent, as it sent it (not committed)
site/
  index.html, style.css
  app.js             pages, views, cards and tables
  logic.js           the counting behind the clicks, with checks in logic.test.mjs
  charts.js          charts over time with their play button, bar charts, the strip of events
  map.js             the people and venue maps
  xlsx.js            reads the Excel files
  data/              one Excel file per page
screenshots/         the pictures at the top of this readme
```

The people map uses the location on each player's start.gg profile. It only shows a town with at least 3
players in it, and counts anyone else toward their state, so it never points at one person.
`data/locations.json` ties accounts to where they live, so it stays on the computer that ran the update.
