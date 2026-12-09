// The site. Each page's numbers are in data/<page>.xlsx, which backend/stats.py makes.
//
// The address says what's showing: #/<page>/<game>/<where>/<weeks>, like #/the-den/Ultimate/Both/All

import { readWorkbook } from "./xlsx.js";
import { barChart, eventStrip, lineChart } from "./charts.js";
import { placeMap } from "./map.js";

// the sections of a page, and the cards in each. every card is a sheet in the page's Excel file, and a card
// whose sheet is not in the file (or has no rows in this view) is left out, along with its section if it is
// the only one. that is how config.toml's [sections] switches take effect on the site
const SECTIONS = [
  ["By the numbers", ["Numbers"]],
  [
    "Attendance",
    [
      "Attendance",
      "Years",
      "Map of where people are from",
      "Biggest events",
      "Newcomers by year",
      "Events attended",
      "Return visits",
      "Retention",
      "Recent results",
      "Venues",
      "By month",
      "By weekday",
    ],
  ],
  ["Winners", ["Winners", "Consecutive wins"]],
  ["Characters", ["Characters", "Characters by year"]],
  [
    "Competition",
    [
      "Most played head-to-heads",
      "Consistency",
      "Upsets",
      "First tournament wins",
      "Set records",
      "Other brackets",
      "Doubles",
    ],
  ],
  ["Community", ["Most events", "Series", "Also plays at", "TOs"]],
  ["Full List", ["Every event"]],
  ["Where the numbers come from", ["Where the numbers come from"]],
];

const CARD_NOTES = {
  "Consecutive wins": "At least two main-bracket wins in a row in the same series, within this view. A missing winner breaks the run. Players can appear more than once.",
  "Characters by year": "Reported character selections, not all games played. A game can count twice when both players reported a character. Share is the character's share of that year's selections.",
  "Newcomers by year": "A newcomer's first recorded event in this view. Returned means they played another event in this view, including later years.",
  "Consistency": "Main singles brackets only, with at least 10 entered. A top 8 at a small bracket still counts as a top 8.",
  "First tournament wins": "Each player's earliest recorded main-bracket win in this view. Earlier results outside this view aren't counted.",
  "Return visits": "How many players reached a 2nd, 3rd, 5th event and so on. Conversion is the share of the row above who got this far.",
  "Retention": "Kept played last year and this year. Back played before but skipped last year. Lapsed played last year but not this year. Retention % is the share of last year's players who were kept.",
  "Most played head-to-heads": "Sets and games won between the two players in this view. Games come from set scores, so a set reported without a score counts its sets and no games.",
  "Most events": "Events attended in this view, counting each player once per event.",
};

const BUTTON_NAMES = {
  All: "All weeks",
  On: "On weeks",
  Off: "Off weeks",
};
const ROWS_SHOWN = 15;

let slug = null; // the page showing
let book = null; // its Excel file, as { sheet name: rows }
let view = null; // the row of its Views sheet that's showing
let eventFilter = null; // set by clicking a bar, to narrow down the Every event list
let drawEvents = null; // draws the Every event list again

window.addEventListener("hashchange", openPage);
openPage();

async function openPage() {
  let parts;
  try {
    parts = location.hash
      .replace(/^#\/?/, "")
      .split("/")
      .map(decodeURIComponent);
  } catch {
    parts = [];
  }
  const wanted = /^[a-z0-9-]+$/.test(parts[0]) ? parts[0] : "all";

  if (wanted !== slug) {
    try {
      book = await readWorkbook(`data/${wanted}.xlsx`);
      slug = wanted;
    } catch {
      if (wanted !== "all") location.hash = "#/all";
      return;
    }
  }

  view = findView(parts[1], parts[2], parts[3]);
  eventFilter = null;
  draw();
}

// the view asked for, or else the same game with everything in it, or else the page's main game
function findView(game, where, weeks) {
  const views = book.Views;
  game = views.some((v) => v.Game === game) ? game : views[0].Game;
  return (
    views.find(
      (v) => v.Game === game && v.Where === where && v.Weeks === weeks,
    ) ||
    views.find(
      (v) => v.Game === game && v.Where === "Both" && v.Weeks === "All",
    )
  );
}

function addressOf(v) {
  return `#/${slug}/${encodeURIComponent(v.Game)}/${v.Where}/${v.Weeks}`;
}

function rowsOf(sheet) {
  if (sheet === "Recent results") return rowsOf("Every event").slice(0, 10);
  if (sheet === "Where the numbers come from") return [{ source: true }];
  const rows = book[sheet] || [];
  return rows.filter(
    (row) =>
      row.Game === view.Game &&
      row.Where === view.Where &&
      row.Weeks === view.Weeks,
  );
}

function draw() {
  const page = book.Pages.find((p) => p.Slug === slug);
  document.title = `${page.Page} | start.gg tournament series parser`;
  document.getElementById("title").textContent = page.Page;
  document.getElementById("updated").textContent =
    `Data from start.gg, updated ${book.Pages[0].Updated}`;

  drawPagePicker();
  drawViewPicker();
  drawCards();
}

function drawPagePicker() {
  const picker = document.getElementById("pages");
  const options = book.Pages.map((p) =>
    el("option", { value: p.Slug, textContent: `${p.Page} (${p.Events})` }),
  );
  picker.replaceChildren(...options);
  picker.value = slug;
  picker.onchange = () => {
    location.hash = `#/${picker.value}`;
  };
}

// rows of buttons: the game, then offline / online / both, then which weeks
function drawViewPicker() {
  const views = book.Views;
  const sameGame = views.filter((v) => v.Game === view.Game);
  const sameWhere = sameGame.filter((v) => v.Where === view.Where);
  const rows = [
    ["Game", views, (game) => findView(game)],
    ["Where", sameGame, (where) => findView(view.Game, where, "All")],
    ["Weeks", sameWhere, (weeks) => findView(view.Game, view.Where, weeks)],
  ];

  const box = document.getElementById("views");
  box.replaceChildren();
  for (const [column, options, viewFor] of rows) {
    const choices = [...new Set(options.map((v) => v[column]))];
    if (choices.length < 2) continue;

    const row = el("div", { className: "view-row" });
    for (const choice of choices) {
      const button = el("a", {
        href: addressOf(viewFor(choice)),
        textContent: BUTTON_NAMES[choice] ?? choice,
      });
      if (choice === view[column]) button.className = "on";
      row.append(button);
    }
    box.append(row);
  }
}

function drawCards() {
  const cards = document.getElementById("cards");
  const menu = document.getElementById("sections");
  cards.replaceChildren();
  menu.replaceChildren();

  for (const [section, sheets] of SECTIONS) {
    const shown = sheets.filter((sheet) => rowsOf(sheet).length);
    if (!shown.length) continue;

    const heading = el("h2", {
      textContent: section,
      id: section.toLowerCase().replace(/ /g, "-"),
    });
    const button = el("button", { type: "button", textContent: section });
    button.addEventListener("click", () =>
      heading.scrollIntoView({ behavior: "smooth" }),
    );
    menu.append(button);
    cards.append(heading);

    for (const sheet of shown) {
      const card = el("div", { className: "card" });
      if (sheet !== section) card.append(el("h3", { textContent: sheet }));
      if (CARD_NOTES[sheet]) {
        card.append(el("p", {
          className: "card-note", textContent: CARD_NOTES[sheet],
        }));
      }
      card.append(drawCard(sheet, rowsOf(sheet)));
      cards.append(card);
    }
  }
}

function drawCard(sheet, rows) {
  switch (sheet) {
    case "Recent results":
      return table(rows, 10);
    case "Where the numbers come from":
      return together(
        el("p", { textContent: "Results come from start.gg. An event here means one game at one tournament; singles, doubles and side brackets can belong to that same event." }),
        el("p", { textContent: "Wins, first wins and consistency use the main singles bracket. Attendance counts each player once per event, including players who only entered a side bracket. Sets marked as disqualifications are left out of set records and upsets." }),
        el("p", { textContent: "Player accounts are merged only when the saved data supports a match. Missing results and unreported characters stay missing. Changing the game, location or week filters also changes the records shown here." }),
        el("p", {}, "Section ideas from ", link("Monday Night SmashBall", "https://monday-night-smashball.vercel.app/"), " and ", link("UB Smash", "https://ub-smash.vercel.app/"), "."),
      );
    case "Numbers":
      return numberTiles(rows);
    case "Attendance":
      return lineChart(rows);
    case "Newcomers by year":
      return together(barChart(rows, {
        label: "Year", value: "Newcomers", details: ["Returned", "Players to date"],
      }), table(rows));
    case "Years": {
      const chart = barChart([...rows].reverse(), {
        label: "Year",
        value: "Average",
        details: ["Events", "Players"],
        onPick: (row) =>
          filterEvents(String(row.Year), (event) =>
            event.Date.startsWith(row.Year),
          ),
      });
      return together(chart, table(rows));
    }
    case "By month":
      return barChart(rows, {
        label: "Month",
        value: "Average",
        details: ["Events"],
        onPick: (row) =>
          filterEvents(row.Month, (event) => event._month === row.Month),
      });
    case "By weekday":
      return barChart(rows, {
        label: "Day",
        value: "Average",
        details: ["Events"],
        onPick: (row) =>
          filterEvents(`${row.Day}s`, (event) => event._weekday === row.Day),
      });
    case "Map of where people are from":
      return together(
        el("p", {
          className: "note",
          textContent:
            "Based on the entered location on every start.gg profile that has one.",
        }),
        placeMap(rows, { name: "Place", count: "Players" }),
        table(rows),
      );
    case "Venues":
      return together(
        placeMap(rows, { name: "Venue", count: "Events" }),
        table(rows),
      );
    case "Characters": {
      const note = el("p", {
        className: "note",
        textContent: `${rows[0]._both_pct}% of scored games have both characters reported.`,
      });
      return together(note, table(rows));
    }
    case "Every event":
      return everyEvent(rows);
    default:
      return table(rows);
  }
}

let numberPopup = null;
let numberTile = null;

function numberTiles(rows) {
  const tiles = el("div", { className: "tiles" });
  for (const row of rows) {
    const value =
      typeof row.Value === "number" ? row.Value.toLocaleString() : row.Value;
    const tile = el("button", { type: "button", className: "tile" });
    tile.append(
      el("span", { textContent: row.Stat }),
      el("b", { textContent: value }),
    );
    tile.addEventListener("click", () => openNumber(row, tile));
    tiles.append(tile);
  }
  return tiles;
}

// a number opens over the page, and the page behind it stops scrolling
function openNumber(row, tile) {
  closeNumber();
  numberTile = tile;

  const close = el("button", {
    type: "button",
    className: "popup-close",
    textContent: "×",
  });
  close.setAttribute("aria-label", "Close");
  close.addEventListener("click", closeNumber);

  const value =
    typeof row.Value === "number" ? row.Value.toLocaleString() : row.Value;
  const panel = el("div", { className: "popup" });
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "true");
  panel.setAttribute("aria-labelledby", "popup-title");
  panel.append(
    el(
      "div",
      { className: "popup-head" },
      el("h3", { id: "popup-title", textContent: row.Stat }),
      close,
    ),
    el("b", { className: "popup-value", textContent: value }),
  );
  if (row.Event) panel.append(link(row.Event, row["Event link"]));

  const backdrop = el("div", { className: "popup-backdrop" }, panel);
  backdrop.addEventListener("click", (event) => {
    if (event.target === backdrop) closeNumber();
  });

  document.documentElement.classList.add("popup-open");
  document.addEventListener("keydown", escapeNumber);
  document.body.append(backdrop);
  numberPopup = backdrop;
  close.focus();
}

function closeNumber() {
  if (!numberPopup) return;
  numberPopup.remove();
  numberPopup = null;
  document.documentElement.classList.remove("popup-open");
  document.removeEventListener("keydown", escapeNumber);
  numberTile?.focus();
}

function escapeNumber(event) {
  if (event.key === "Escape") closeNumber();
}

// a table that sorts by any column when its name is clicked, and shows the first few rows until asked for all
function table(rows, shown = ROWS_SHOWN) {
  const columns = Object.keys(rows[0]).filter(
    (column) =>
      !["Game", "Where", "Weeks"].includes(column) &&
      !column.startsWith("_") &&
      !/ (link|icon)$/.test(column),
  );
  let showAll = rows.length <= shown + 5;
  let sortColumn = null;
  let ascending = false;

  const box = el("div");
  const drawTable = () => {
    const header = el("tr");
    for (const column of columns) {
      const th = el("th", { textContent: column });
      th.addEventListener("click", () => sortBy(column));
      header.append(th);
    }

    const body = el("tbody");
    for (const row of showAll ? rows : rows.slice(0, shown)) {
      body.append(el("tr", {}, ...columns.map((column) => cell(row, column))));
    }

    box.replaceChildren(
      el(
        "div",
        { className: "scroll" },
        el("table", {}, el("thead", {}, header), body),
      ),
    );
    if (!showAll) {
      const more = el("button", {
        type: "button",
        className: "more",
        textContent: `Show all ${rows.length}`,
      });
      more.addEventListener("click", () => {
        showAll = true;
        drawTable();
      });
      box.append(more);
    }
  };

  const sortBy = (column) => {
    // a column sorts numbers biggest first and words a to z, and the other way on a second click
    if (column === sortColumn) {
      ascending = !ascending;
    } else {
      const sample = rows.find((row) => row[column] != null)?.[column];
      ascending = typeof sample !== "number";
    }
    sortColumn = column;
    rows = [...rows].sort(
      (a, b) => compare(a[column], b[column]) * (ascending ? 1 : -1),
    );
    drawTable();
  };

  drawTable();
  return box;
}

function compare(a, b) {
  if (a == null) return b == null ? 0 : 1;
  if (b == null) return -1;
  return typeof a === "number" ? a - b : String(a).localeCompare(String(b));
}

// a cell's link and icon are in the columns named after it, like "Player link" and "Main icon"
function cell(row, column) {
  const value = row[column];
  const td = el("td", { className: typeof value === "number" ? "number" : "" });
  const icon = row[`${column} icon`];
  if (/^https:\/\/images\.start\.gg\//.test(icon ?? "")) {
    td.append(
      el("img", { src: icon, alt: "", loading: "lazy", className: "icon" }),
    );
  }
  td.append(link(format(value), row[`${column} link`]));
  return td;
}

function format(value) {
  if (value == null) return "";
  if (typeof value === "number")
    return Number.isInteger(value) ? String(value) : value.toFixed(1);
  return String(value);
}

// a link to start.gg, or to another page here. anything else stays plain text
function link(words, url) {
  if (/^#\/[a-z0-9-]+$/.test(url ?? "")) {
    return el("a", { href: url, textContent: words });
  }
  if (/^https:\/\/www\.start\.gg\//.test(url ?? "")) {
    return el("a", {
      href: url,
      textContent: words,
      target: "_blank",
      rel: "noopener noreferrer",
    });
  }
  return document.createTextNode(words);
}

// every event, newest year first, each year with a bar per event and then the list
function everyEvent(rows) {
  const box = el("div");
  const biggest = Math.max(...rows.map((row) => row.Players));

  drawEvents = () => {
    const shown = eventFilter ? rows.filter(eventFilter.test) : rows;
    box.replaceChildren();

    if (eventFilter) {
      const clear = el("button", {
        type: "button",
        textContent: "Show all events",
      });
      clear.addEventListener("click", () => {
        eventFilter = null;
        drawEvents();
      });
      box.append(
        el(
          "p",
          { className: "filter" },
          `${eventFilter.label}: ${shown.length} events `,
          clear,
        ),
      );
    }

    const years = new Map();
    for (const row of shown) {
      const year = row.Date.slice(0, 4);
      if (!years.has(year)) years.set(year, []);
      years.get(year).push(row);
    }
    for (const [year, events] of years) {
      box.append(
        el(
          "h4",
          {},
          year,
          el("span", { textContent: `${events.length} events` }),
        ),
      );
      box.append(eventStrip([...events].reverse(), biggest));
      box.append(table(events, 10));
    }
  };

  drawEvents();
  return box;
}

function filterEvents(label, test) {
  eventFilter = { label, test };
  drawEvents?.();
  document
    .getElementById("full-list")
    ?.scrollIntoView({ behavior: "smooth" });
}

function together(...parts) {
  return el("div", { className: "together" }, ...parts);
}

function el(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}
