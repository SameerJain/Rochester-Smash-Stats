# Smash Bros Tournament Series Highlighter

Stats for Smash tournaments pulled from start.gg. There is a page for each series, one for all of them together,
and one for the one-offs. Each page can be narrowed down by game, by offline or online, and for series that
have them, by on weeks or off weeks.

Python pulls the data and works out the numbers, and saves them as Excel files. The site is plain HTML, CSS and
JavaScript that reads those Excel files.

Two ways to run it:

- **Area mode:** follow every Smash tournament in and around a city or region.
- **Series-only mode:** follow one or more tournament series by name, wherever they happen. No city needed.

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

In area mode, the first update pulls every bracket ever run in the area, which takes about two hours, because
start.gg only allows 80 requests a minute. After that it only asks for what is new, so it takes a few minutes.
In series-only mode the first run pulls every tournament with those series names, which is usually much faster.

To keep it up to date on Windows, this runs the update every morning at 6:

```
schtasks /Create /SC DAILY /ST 06:00 /TN "Smash Highlighter update" /TR "cmd /c cd /d \"C:\path\to\this\folder\" && python backend\update.py >> update.log 2>&1"
```

## How it works

There are three steps, and `update.py` runs them in order.

1. **`backend/scrape.py`** asks start.gg for tournaments and saves them in `data/`, unchanged.
2. **`backend/tables.py`** turns that into tables: who's who, which series each tournament is in, and every
   placing, set and game. It saves them in the workbook in `data/` (named after your project), so you can look
   at all of it in Excel.
3. **`backend/stats.py`** works out each page's numbers and saves one Excel file per page in `site/data/`.

The site, in `site/`, reads those files. `xlsx.js` reads an Excel file, `charts.js` draws the charts, `map.js`
draws the maps, and `app.js` does the rest.

### Words used here

- **Tournament:** one tournament on start.gg, like "Tech Chase Tuesday #142".
- **Event:** one game at one tournament, like Ultimate at Tech Chase Tuesday #142.
- **Bracket:** one start.gg bracket inside an event, like Ultimate Singles.
- **Series:** tournaments with the same name apart from the number, week or subtitle.

### How tournaments are found

A tournament gets in one of four ways. The `Tournaments` sheet in the workbook in `data/` says which one
for each tournament, in the "Found by" column.

- **area:** it is inside the area in `config.toml`. There is no area search in series-only mode.
- **TO:** it is an online tournament run by a TO who has run at least 3 in the area. Online tournaments have no
  address, so this is the only way to find them. This needs an area, so it does nothing in series-only mode.
- **series:** its name holds one of the series names listed in `config.toml`. In series-only mode, this is the
  whole search.
- **added:** its link is listed in `config.toml`.

Only Smash games count: Melee, Project M, Project+, Smash 64, Brawl, Smash 4, Ultimate, and both Rivals of
Aether games. A bracket with fewer than 2 entrants never ran, so it is left out.

### How they're sorted into series

A tournament's series is its name without the number, week or subtitle. "Tech Chase Tuesday #142" goes in Tech
Chase Tuesday, and "TPG Off-Week 3 (Online)" goes in TPG. Two series are one when one name is inside the other
and the same TO ran both, like "AGN Roc City Run Back" and "Roc City Run Back".

A series with 2 or more tournaments gets its own page. The rest are one-offs, and go on the Misc. events page.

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

## Changing things

Everything you would want to change is in two files:

- **`config.toml`**: the project name, where to search and how far, which games count, series to pull in from
  anywhere, tournaments to add or skip, and series names when the automatic name comes out wrong.
- **`people.toml`**: player ids that are one person, and player ids to never merge.

After changing either one, run `python backend/update.py`. To pull one series' brackets again without
searching for new tournaments:

```
python backend/scrape.py --only "Tech Chase Tuesday"
```

### Series-only mode

To follow one series wherever it happens, with no city:

1. Delete the whole `[area]` section from `config.toml`.
2. List the series under `scraper.series`, for example `series = ["Tech Chase Tuesday"]`.
3. Set the project name under `[project]`, for example `name = "Tech Chase Tuesday"`.
4. Run `python backend/update.py`.

You can list more than one series to follow a scene that is not one city, like every tournament with
either name. The site still makes one page per series, plus an "All" page and a Misc. events page.

## Files

```
config.toml          what to pull from start.gg
people.toml          fixes for who's who
backend/
  settings.py        where everything is, and the two files above
  startgg.py         every request to start.gg
  scrape.py          step 1: finds tournaments and pulls their brackets
  people.py          who's who
  tables.py          step 2: the tables, and the workbook in data/
  stats.py           step 3: every page's numbers, in site/data/
  update.py          runs all three steps
  serve.py           shows the site on this computer
data/                what start.gg sent, as it sent it (not committed)
site/
  index.html, style.css
  app.js             pages, views, cards and tables
  charts.js          attendance chart, bar charts, the strip of events
  map.js             the people and venue maps
  xlsx.js            reads the Excel files
  data/              one Excel file per page
```

The people map uses the location on each player's start.gg profile. It only shows a town with at least 3
players in it, and counts anyone else toward their state, so it never points at one person.
`data/locations.json` ties accounts to where they live, so it stays on the computer that ran the update.
