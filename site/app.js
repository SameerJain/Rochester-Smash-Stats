// The site. Each page's numbers are in data/<page>.xlsx, which backend/stats.py makes.
//
// The address says what's showing: #/<page>/<game>/<where>/<weeks>, like #/the-den/Ultimate/Both/All

import { readWorkbook } from './xlsx.js';
import { barChart, eventStrip, lineChart } from './charts.js';
import { placeMap } from './map.js';

// the sections of a page, and the cards in each. every card is a sheet in the page's Excel file
const SECTIONS = [
  ['Numbers', ['Numbers', 'Offline vs Online']],
  ['Attendance', ['Attendance', 'Years', 'By month', 'By weekday', 'Biggest events']],
  ['Places', ['Hometowns', 'Venues']],
  ['Winners', ['Winners', 'Other brackets', 'Doubles']],
  ['Characters', ['Characters']],
  ['Competition', ['Rivalries', 'Set records', 'Upsets']],
  ['Community', ['Regulars', 'Series', 'Also plays at', 'TOs']],
  ['Every event', ['Every event']],
];

const BUTTON_NAMES = { Both: 'Offline vs Online', All: 'All weeks', On: 'On weeks', Off: 'Off weeks' };
const ROWS_SHOWN = 15;

let slug = null; // the page showing
let book = null; // its Excel file, as { sheet name: rows }
let view = null; // the row of its Views sheet that's showing
let eventFilter = null; // set by clicking a bar, to narrow down the Every event list
let drawEvents = null; // draws the Every event list again

window.addEventListener('hashchange', openPage);
document.getElementById('search').addEventListener('change', findPlayer);
document.getElementById('player').addEventListener('click', (event) => {
  if (event.target.id === 'player') event.target.close(); // a click outside the box
});
openPage();

async function openPage() {
  let parts;
  try {
    parts = location.hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent);
  } catch {
    parts = [];
  }
  const wanted = /^[a-z0-9-]+$/.test(parts[0]) ? parts[0] : 'all';

  if (wanted !== slug) {
    try {
      book = await readWorkbook(`data/${wanted}.xlsx`);
      slug = wanted;
    } catch {
      if (wanted !== 'all') location.hash = '#/all';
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
  return views.find((v) => v.Game === game && v.Where === where && v.Weeks === weeks)
    || views.find((v) => v.Game === game && v.Where === 'Both' && v.Weeks === 'All');
}

function addressOf(v) {
  return `#/${slug}/${encodeURIComponent(v.Game)}/${v.Where}/${v.Weeks}`;
}

function rowsOf(sheet) {
  const rows = book[sheet] || [];
  return rows.filter((row) => row.Game === view.Game && row.Where === view.Where && row.Weeks === view.Weeks);
}

function draw() {
  const page = book.Pages.find((p) => p.Slug === slug);
  document.title = page.Page;
  document.getElementById('title').textContent = page.Page;
  document.getElementById('updated').textContent = `Data from start.gg, updated ${book.Pages[0].Updated}`;

  drawPagePicker();
  drawViewPicker();
  drawCards();
  fillPlayerSearch();
}

function drawPagePicker() {
  const picker = document.getElementById('pages');
  const options = book.Pages.map((p) => el('option', { value: p.Slug, textContent: `${p.Page} (${p.Events})` }));
  picker.replaceChildren(...options);
  picker.value = slug;
  picker.onchange = () => { location.hash = `#/${picker.value}`; };
}

// rows of buttons: the game, then offline / online / both, then which weeks
function drawViewPicker() {
  const views = book.Views;
  const sameGame = views.filter((v) => v.Game === view.Game);
  const sameWhere = sameGame.filter((v) => v.Where === view.Where);
  const rows = [
    ['Game', views, (game) => findView(game)],
    ['Where', sameGame, (where) => findView(view.Game, where, 'All')],
    ['Weeks', sameWhere, (weeks) => findView(view.Game, view.Where, weeks)],
  ];

  const box = document.getElementById('views');
  box.replaceChildren();
  for (const [column, options, viewFor] of rows) {
    const choices = [...new Set(options.map((v) => v[column]))];
    if (choices.length < 2) continue;

    const row = el('div', { className: 'view-row' });
    for (const choice of choices) {
      const button = el('a', { href: addressOf(viewFor(choice)), textContent: BUTTON_NAMES[choice] ?? choice });
      if (choice === view[column]) button.className = 'on';
      row.append(button);
    }
    box.append(row);
  }
}

function drawCards() {
  const cards = document.getElementById('cards');
  const menu = document.getElementById('sections');
  cards.replaceChildren();
  menu.replaceChildren();

  for (const [section, sheets] of SECTIONS) {
    const shown = sheets.filter((sheet) => rowsOf(sheet).length);
    if (!shown.length) continue;

    const heading = el('h2', { textContent: section, id: section.toLowerCase().replace(/ /g, '-') });
    const button = el('button', { type: 'button', textContent: section });
    button.addEventListener('click', () => heading.scrollIntoView({ behavior: 'smooth' }));
    menu.append(button);
    cards.append(heading);

    for (const sheet of shown) {
      const card = el('div', { className: 'card' });
      if (sheet !== section) card.append(el('h3', { textContent: sheet }));
      card.append(drawCard(sheet, rowsOf(sheet)));
      cards.append(card);
    }
  }
}

function drawCard(sheet, rows) {
  switch (sheet) {
    case 'Numbers':
      return numberTiles(rows);
    case 'Attendance':
      return lineChart(rows);
    case 'Years': {
      const chart = barChart([...rows].reverse(), {
        label: 'Year', value: 'Players', details: ['Events'],
        onPick: (row) => filterEvents(String(row.Year), (event) => event.Date.startsWith(row.Year)),
      });
      return together(chart, table(rows));
    }
    case 'By month':
      return barChart(rows, {
        label: 'Month', value: 'Average', details: ['Events'],
        onPick: (row) => filterEvents(row.Month, (event) => event._month === row.Month),
      });
    case 'By weekday':
      return barChart(rows, {
        label: 'Day', value: 'Average', details: ['Events'],
        onPick: (row) => filterEvents(`${row.Day}s`, (event) => event._weekday === row.Day),
      });
    case 'Hometowns':
      return together(placeMap(rows, { name: 'Place', count: 'Players' }), table(rows));
    case 'Venues':
      return together(placeMap(rows, { name: 'Venue', count: 'Events' }), table(rows));
    case 'Every event':
      return everyEvent(rows);
    default:
      return table(rows);
  }
}

function numberTiles(rows) {
  const tiles = el('div', { className: 'tiles' });
  for (const row of rows) {
    const value = typeof row.Value === 'number' ? row.Value.toLocaleString() : row.Value;
    const tile = el('div', { className: 'tile' });
    tile.append(el('span', { textContent: row.Stat }), el('b', { textContent: value }));
    if (row.Event) tile.append(link(row.Event, row['Event link']));
    tiles.append(tile);
  }
  return tiles;
}

// a table that sorts by any column when its name is clicked, and shows the first few rows until asked for all
function table(rows, shown = ROWS_SHOWN) {
  const columns = Object.keys(rows[0]).filter((column) =>
    !['Game', 'Where', 'Weeks'].includes(column) && !column.startsWith('_') && !/ (link|icon)$/.test(column));
  let showAll = rows.length <= shown + 5;
  let sortColumn = null;
  let ascending = false;

  const box = el('div');
  const drawTable = () => {
    const header = el('tr');
    for (const column of columns) {
      const th = el('th', { textContent: column });
      th.addEventListener('click', () => sortBy(column));
      header.append(th);
    }

    const body = el('tbody');
    for (const row of showAll ? rows : rows.slice(0, shown)) {
      body.append(el('tr', {}, ...columns.map((column) => cell(row, column))));
    }

    box.replaceChildren(el('div', { className: 'scroll' }, el('table', {}, el('thead', {}, header), body)));
    if (!showAll) {
      const more = el('button', { type: 'button', className: 'more', textContent: `Show all ${rows.length}` });
      more.addEventListener('click', () => { showAll = true; drawTable(); });
      box.append(more);
    }
  };

  const sortBy = (column) => {
    // a column sorts numbers biggest first and words a to z, and the other way on a second click
    if (column === sortColumn) {
      ascending = !ascending;
    } else {
      const sample = rows.find((row) => row[column] != null)?.[column];
      ascending = typeof sample !== 'number';
    }
    sortColumn = column;
    rows = [...rows].sort((a, b) => compare(a[column], b[column]) * (ascending ? 1 : -1));
    drawTable();
  };

  drawTable();
  return box;
}

function compare(a, b) {
  if (a == null) return b == null ? 0 : 1;
  if (b == null) return -1;
  return typeof a === 'number' ? a - b : String(a).localeCompare(String(b));
}

// a cell's link and icon are in the columns named after it, like "Player link" and "Main icon"
function cell(row, column) {
  const value = row[column];
  const td = el('td', { className: typeof value === 'number' ? 'number' : '' });
  const icon = row[`${column} icon`];
  if (/^https:\/\/images\.start\.gg\//.test(icon ?? '')) {
    td.append(el('img', { src: icon, alt: '', loading: 'lazy', className: 'icon' }));
  }
  td.append(link(format(value), row[`${column} link`]));
  return td;
}

function format(value) {
  if (value == null) return '';
  if (typeof value === 'number') return Number.isInteger(value) ? String(value) : value.toFixed(1);
  return String(value);
}

// a link to start.gg, or to another page here. anything else stays plain text
function link(words, url) {
  if (/^#\/[a-z0-9-]+$/.test(url ?? '')) {
    return el('a', { href: url, textContent: words });
  }
  if (/^https:\/\/www\.start\.gg\//.test(url ?? '')) {
    return el('a', { href: url, textContent: words, target: '_blank', rel: 'noopener noreferrer' });
  }
  return document.createTextNode(words);
}

// every event, newest year first, each year with a bar per event and then the list
function everyEvent(rows) {
  const box = el('div');
  const biggest = Math.max(...rows.map((row) => row.Players));

  drawEvents = () => {
    const shown = eventFilter ? rows.filter(eventFilter.test) : rows;
    box.replaceChildren();

    if (eventFilter) {
      const clear = el('button', { type: 'button', textContent: 'Show every year' });
      clear.addEventListener('click', () => { eventFilter = null; drawEvents(); });
      box.append(el('p', { className: 'filter' }, `${eventFilter.label}: ${shown.length} events `, clear));
    }

    const years = new Map();
    for (const row of shown) {
      const year = row.Date.slice(0, 4);
      if (!years.has(year)) years.set(year, []);
      years.get(year).push(row);
    }
    for (const [year, events] of years) {
      box.append(el('h4', {}, year, el('span', { textContent: `${events.length} events` })));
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
  document.getElementById('every-event')?.scrollIntoView({ behavior: 'smooth' });
}

function fillPlayerSearch() {
  const names = rowsOf('Regulars').map((row) => el('option', { value: row.Player }));
  document.getElementById('players').replaceChildren(...names);
}

function findPlayer(event) {
  const name = event.target.value.trim().toLowerCase();
  const regular = rowsOf('Regulars').find((row) => String(row.Player).toLowerCase() === name);
  if (!regular) return;
  event.target.value = '';
  showPlayer(regular);
}

// a player's numbers in the view that's showing: how often they came, how they did, rivals, upsets and wins
function showPlayer(regular) {
  const name = regular.Player;
  const theirs = (sheet, ...columns) => rowsOf(sheet).filter((row) => columns.some((column) => row[column] === name));

  const facts = [
    ['Events', regular.Events],
    ['First', regular.First],
    ['Latest', regular.Latest],
    ['Main', regular.Main],
  ];
  const finishes = theirs('Winners', 'Player')[0];
  if (finishes) facts.push(['Wins', finishes.Wins], ['Top 3', finishes['Top 3']], ['Top 8', finishes['Top 8']]);
  const record = theirs('Set records', 'Player')[0];
  if (record) facts.push(['Sets', `${record.Won}–${record.Lost}`]);

  const dialog = document.getElementById('player');
  const close = el('button', { type: 'button', className: 'close', textContent: 'Close' });
  close.addEventListener('click', () => dialog.close());
  dialog.replaceChildren(
    close,
    el('h2', {}, link(name, regular['Player link'])),
    numberTiles(facts.filter(([, value]) => value != null).map(([Stat, Value]) => ({ Stat, Value }))),
  );

  const lists = [
    ['Rivalries', theirs('Rivalries', 'Player', 'Opponent')],
    ['Upsets', theirs('Upsets', 'Winner', 'Loser')],
    ['Wins', theirs('Every event', 'Winner')],
  ];
  for (const [title, rows] of lists) {
    if (rows.length) dialog.append(el('h3', { textContent: title }), table(rows, 10));
  }
  dialog.showModal();
}

function together(...parts) {
  return el('div', { className: 'together' }, ...parts);
}

function el(tag, properties = {}, ...children) {
  const node = Object.assign(document.createElement(tag), properties);
  node.append(...children);
  return node;
}
