// The charts: attendance over time, bars, and a strip of every event in a year.
// They're plain SVG. Hovering shows the numbers, and clicking does something:
// opens the event, or filters the list.

const COLORS = [
  '#4c78a8', '#f58518', '#54a24b', '#e45756',
  '#72b7b2', '#b279a2', '#9d755d', '#ff9da6',
];
const GRAY = '#bab0ac';
const AVG_COLOR = '#f28e2b';
const WHOLE_COLOR = '#9467bd';
const YEAR_COLOR = '#2ca02a';
let chartCount = 0;

function svg(tag, attributes = {}) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

function text(x, y, words, attributes = {}) {
  const node = svg('text', { x, y, ...attributes });
  node.textContent = words;
  return node;
}

// a round number a little above the biggest value, so the y axis has tidy steps
function roundUp(value) {
  const step = 10 ** Math.floor(Math.log10(Math.max(value, 1)));
  return Math.ceil(value / step) * step;
}

// the straight line that best fits points, as a function of time. flat when every point is at one time
function trendLine(points) {
  const times = points.map((row) => Date.parse(row.Date));
  const meanTime = times.reduce((sum, time) => sum + time, 0) / times.length;
  const meanPlayers = points.reduce((sum, row) => sum + row.Players, 0) / points.length;
  let across = 0;
  let up = 0;
  points.forEach((row, i) => {
    across += (times[i] - meanTime) ** 2;
    up += (times[i] - meanTime) * (row.Players - meanPlayers);
  });
  const slope = across ? up / across : 0;
  return (time) => meanPlayers + slope * (time - meanTime);
}

function showTip(event, lines) {
  const tip = document.getElementById('tip');
  const divs = lines.map((line) => {
    const div = document.createElement('div');
    div.textContent = line;
    return div;
  });
  tip.replaceChildren(...divs);
  tip.hidden = false;
  const x = Math.min(event.clientX + 12, window.innerWidth - tip.offsetWidth - 8);
  tip.style.left = `${x}px`;
  tip.style.top = `${event.clientY + 14}px`;
}

function hideTip() {
  document.getElementById('tip').hidden = true;
}

function openEvent(row) {
  const url = row['Event link'];
  if (!/^https:\/\/www\.start\.gg\//.test(url)) return;
  window.open(url, '_blank', 'noopener,noreferrer');
}

function inDateOrder(rows) {
  return [...rows].sort((a, b) => Date.parse(a.Date) - Date.parse(b.Date));
}

// the grid lines, the numbers down the side, and the years along the bottom
function axisGrid(chart, draw, top, width, height) {
  const { x, y, first, last } = draw;
  for (let i = 0; i <= 4; i++) {
    const value = (top / 4) * i;
    const line = svg('line', {
      x1: draw.left, x2: width - 10,
      y1: y(value), y2: y(value),
      class: 'grid',
    });
    chart.append(line);
    const label = text(draw.left - 6, y(value) + 4, Math.round(value), {
      'text-anchor': 'end',
    });
    chart.append(label);
  }

  const firstYear = new Date(first).getFullYear();
  const lastYear = new Date(last).getFullYear();
  const yearStep = lastYear - firstYear > 10 ? 2 : 1;
  for (let year = firstYear + 1; year <= lastYear; year += yearStep) {
    const at = x(Date.parse(`${year}-01-01`));
    chart.append(text(at, height - 6, year, { 'text-anchor': 'middle' }));
  }
}

// one fitted line per calendar year, drawn across the year with a triangle at each end
function yearTrends(group, ordered, draw) {
  const { x, fitY, first, last } = draw;
  const byYear = new Map();
  for (const row of ordered) {
    const year = row.Date.slice(0, 4);
    if (!byYear.has(year)) byYear.set(year, []);
    byYear.get(year).push(row);
  }
  for (const [year, yearPoints] of byYear) {
    if (yearPoints.length < 2) continue;
    const fit = trendLine(yearPoints);
    const start = Math.max(Date.parse(`${year}-01-01`), first);
    const end = Math.min(Date.parse(`${Number(year) + 1}-01-01`), last);
    const x1 = x(start);
    const y1 = fitY(fit, start);
    const x2 = x(end);
    const y2 = fitY(fit, end);
    const line = svg('line', {
      x1, y1, x2, y2,
      stroke: YEAR_COLOR, 'stroke-width': 1.5, class: 'ov-year',
    });
    group.append(line);
    for (const [pointX, pointY] of [[x1, y1], [x2, y2]]) {
      const points =
        `${pointX},${pointY - 6} ${pointX - 5},${pointY + 4} ` +
        `${pointX + 5},${pointY + 4}`;
      const triangle = svg('polygon', {
        points,
        fill: YEAR_COLOR, stroke: 'none', class: 'ov-year',
      });
      group.append(triangle);
    }
  }
}

// one line's worth of the chart: its dots, the joined-up path if it has one, its 10-event
// average, and its trend lines. draw carries the chart's scales
function lineGroup(points, color, draw) {
  const { x, y, fitY, clipId } = draw;
  const group = svg('g', {
    fill: color, stroke: color, 'clip-path': `url(#${clipId})`,
  });

  if (points.some((row) => row._joined)) {
    const path = points.map((row, n) => {
      const pointX = x(Date.parse(row.Date)).toFixed(1);
      const pointY = y(row.Players).toFixed(1);
      return `${n ? 'L' : 'M'}${pointX},${pointY}`;
    }).join('');
    group.append(svg('path', {
      d: path, fill: 'none', 'stroke-width': 1.5, class: 'ov-raw',
    }));
  }
  for (const row of points) {
    const dot = svg('circle', {
      cx: x(Date.parse(row.Date)), cy: y(row.Players), r: 3, class: 'dot',
    });
    const about = [row.Event, `${row.Date} · ${row.Players} players`];
    dot.addEventListener('mousemove', (event) => showTip(event, about));
    dot.addEventListener('mouseleave', hideTip);
    dot.addEventListener('click', () => openEvent(row));
    group.append(dot);
  }

  const ordered = [...points].sort(
    (a, b) => Date.parse(a.Date) - Date.parse(b.Date),
  );

  // the average of the last 10 events on this line, fewer at the start
  const averagePath = ordered.map((row, n) => {
    const window = ordered.slice(Math.max(0, n - 9), n + 1);
    const sum = window.reduce((total, point) => total + point.Players, 0);
    const average = sum / window.length;
    const pointX = x(Date.parse(row.Date)).toFixed(1);
    const pointY = y(average).toFixed(1);
    return `${n ? 'L' : 'M'}${pointX},${pointY}`;
  }).join('');
  group.append(svg('path', {
    d: averagePath, fill: 'none', stroke: AVG_COLOR,
    'stroke-width': 1.5, 'stroke-dasharray': '6,3', class: 'ov-avg',
  }));

  if (ordered.length > 1) {
    const times = ordered.map((row) => Date.parse(row.Date));
    const whole = trendLine(ordered);
    group.append(svg('line', {
      x1: x(times[0]), y1: fitY(whole, times[0]),
      x2: x(times[times.length - 1]),
      y2: fitY(whole, times[times.length - 1]),
      stroke: WHOLE_COLOR, 'stroke-width': 1.5, class: 'ov-whole',
    }));
    yearTrends(group, ordered, draw);
  }
  return group;
}

// the names under the chart. clicking one fades the other lines
function lineKey(chart, names, groups) {
  const key = document.createElement('div');
  key.className = 'key';
  if (names.length > 1) {
    for (const name of names) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = name;
      const color = groups[name].getAttribute('fill');
      button.style.setProperty('--color', color);
      button.addEventListener('click', () => {
        const on = !button.classList.contains('on');
        key.querySelectorAll('button').forEach((other) => {
          other.classList.remove('on');
        });
        Object.values(groups).forEach((group) => {
          group.classList.remove('on');
        });
        chart.classList.toggle('focused', on);
        button.classList.toggle('on', on);
        groups[name].classList.toggle('on', on);
      });
      key.append(button);
    }
  }
  return key;
}

// the boxes above the chart that turn layers on and off
function showToggles(chart) {
  const toggles = document.createElement('div');
  toggles.className = 'toggles';
  toggles.append(document.createTextNode('Show: '));
  const layers = [
    ['attendance', '.ov-raw, .dot'],
    ['average', '.ov-avg'],
    ['whole trend', '.ov-whole'],
    ['yearly trends', '.ov-year'],
  ];
  for (const [label, selector] of layers) {
    const tick = document.createElement('input');
    tick.type = 'checkbox';
    tick.checked = true;
    tick.addEventListener('change', () => {
      chart.querySelectorAll(selector).forEach((shown) => {
        shown.style.display = tick.checked ? '' : 'none';
      });
    });
    const tickLabel = document.createElement('label');
    tickLabel.append(tick, document.createTextNode(` ${label}`));
    toggles.append(tickLabel);
  }
  return toggles;
}

// the running totals under the attendance chart, and the function that moves them to an event
function attendanceTally(steps) {
  const totals = [];
  const biggest = [];
  let total = 0;
  let topCrowd = 0;
  for (const row of steps) {
    total += row.Players;
    topCrowd = Math.max(topCrowd, row.Players);
    totals.push(total);
    biggest.push(topCrowd);
  }

  const tally = document.createElement('dl');
  tally.className = 'tally';
  const tallyValues = {};
  const labels = [
    'Events', 'Total attendance', 'Average', 'Biggest crowd', 'Unique players',
  ];
  for (const label of labels) {
    const dt = document.createElement('dt');
    dt.textContent = label;
    const dd = document.createElement('dd');
    tallyValues[label] = dd;
    const item = document.createElement('div');
    item.append(dt, dd);
    tally.append(item);
  }
  const updateTally = (i) => {
    tallyValues.Events.textContent = (i + 1).toLocaleString();
    tallyValues['Total attendance'].textContent = totals[i].toLocaleString();
    const average = Math.round(totals[i] / (i + 1));
    tallyValues.Average.textContent = average.toLocaleString();
    tallyValues['Biggest crowd'].textContent = biggest[i].toLocaleString();
    const distinct = steps[i]._distinct ?? 0;
    tallyValues['Unique players'].textContent = `~${distinct.toLocaleString()}`;
  };
  updateTally(steps.length - 1);
  return { tally, updateTally };
}

// a play button, slider and speed for a chart of events in date order. showStep(i) draws the
// chart up to event i and returns the words that go next to the slider. playing stops by
// itself once box, the card it's in, is gone from the page
function playerControls(steps, box, showStep) {
  const lastStep = steps.length - 1;

  const play = document.createElement('button');
  play.type = 'button';
  play.className = 'playbtn';
  play.textContent = 'Play';

  const slider = document.createElement('input');
  slider.type = 'range';
  slider.className = 'playrange';
  slider.min = '0';
  slider.max = String(lastStep);
  slider.value = String(lastStep);
  slider.setAttribute('aria-label', 'Move through the events');

  const speed = document.createElement('select');
  speed.setAttribute('aria-label', 'Playback speed');
  for (const value of ['0.25', '0.5', '1', '2']) {
    const option = document.createElement('option');
    option.value = value;
    option.textContent = `${value}x`;
    option.selected = value === '1';
    speed.append(option);
  }
  const speedLabel = document.createElement('label');
  speedLabel.className = 'playspeed';
  speedLabel.append(document.createTextNode('Speed '), speed);

  const now = document.createElement('span');
  now.className = 'playnow';
  now.setAttribute('aria-live', 'polite');

  const playbar = document.createElement('div');
  playbar.className = 'playbar';
  playbar.append(play, slider, speedLabel, now);

  let timer = null;
  const stop = () => {
    clearInterval(timer);
    timer = null;
    play.textContent = 'Play';
  };
  const show = (i) => {
    slider.value = String(i);
    now.textContent = showStep(i);
  };
  // the All page has over a thousand events, so playing steps over several at a time
  const step = Math.max(1, Math.round(steps.length / 200));
  const run = () => {
    timer = setInterval(() => {
      if (!document.contains(box)) return stop();
      const next = Math.min(Number(slider.value) + step, lastStep);
      show(next);
      if (next >= lastStep) stop();
    }, 100 / Number(speed.value));
  };
  play.addEventListener('click', () => {
    if (timer !== null) return stop();
    if (lastStep < 1) return;
    if (Number(slider.value) >= lastStep) show(0);
    play.textContent = 'Pause';
    run();
  });
  speed.addEventListener('change', () => {
    if (timer !== null) {
      clearInterval(timer);
      run();
    }
  });
  slider.addEventListener('input', () => {
    stop();
    show(Math.max(0, Math.min(lastStep, Number(slider.value))));
  });

  return playbar;
}

// an empty chart over time: its scales and axes, and the clip that hides what the player hasn't
// reached yet. revealTo(row) shows the chart up to that event, and revealTo() shows all of it
function timeChart(rows, top) {
  const width = 900;
  const height = 280;
  const left = 34;
  const bottom = 22;

  const times = rows.map((row) => Date.parse(row.Date));
  const first = Math.min(...times);
  const last = Math.max(...times) + 1;
  const x = (time) =>
    left + ((time - first) / (last - first)) * (width - left - 10);
  const y = (value) =>
    height - bottom - (value / top) * (height - bottom - 10);

  const chart = svg('svg', { viewBox: `0 0 ${width} ${height}`, class: 'line-chart' });
  const draw = { x, y, left, first, last };
  axisGrid(chart, draw, top, width, height);

  chartCount += 1;
  draw.clipId = `chart-clip-${chartCount}`;
  const reveal = svg('rect', { x: 0, y: 0, width, height });
  const clip = svg('clipPath', { id: draw.clipId });
  clip.append(reveal);
  chart.append(clip);
  const revealTo = (row) => {
    reveal.setAttribute('width', row ? x(Date.parse(row.Date)) + 5 : width);
  };
  return { chart, draw, revealTo };
}

// the rows on each line, by the line's name
function rowsByLine(rows) {
  const lines = new Map();
  for (const row of rows) {
    if (!lines.has(row._line)) lines.set(row._line, []);
    lines.get(row._line).push(row);
  }
  return lines;
}

// Players at every event over time. rows have Date, Event, Players, _line (which line) and
// _joined (draw it as a line, or just dots). Each line also gets its 10-event average and
// straight-line trends, whole and per calendar year. Clicking a name in the key fades the
// other lines, and clicking a dot opens the event. The play button and slider move through
// the events in date order, showing the lines up to that event and counting up the tally
// under it. The drawing of each piece is in the helpers above.
export function lineChart(rows) {
  const top = roundUp(Math.max(...rows.map((row) => row.Players)));
  const { chart, draw, revealTo } = timeChart(rows, top);
  // a trend fit can run past the top or under the axis on a short run, so keep its ends on the chart
  draw.fitY = (fit, time) => draw.y(Math.min(top, Math.max(0, fit(time))));

  // the lines, biggest first, with "Everything else" last and in gray
  const lines = rowsByLine(rows);
  const names = [...lines.keys()].sort((a, b) => {
    if (a === 'Everything else' || b === 'Everything else') {
      return a === 'Everything else' ? 1 : -1;
    }
    return lines.get(b).length - lines.get(a).length;
  });

  const groups = {};
  names.forEach((name, i) => {
    const color = name === 'Everything else' ? GRAY : COLORS[i % COLORS.length];
    const group = lineGroup(lines.get(name), color, draw);
    groups[name] = group;
    chart.append(group);
  });

  const box = document.createElement('div');
  const steps = inDateOrder(rows);
  const { tally, updateTally } = attendanceTally(steps);
  const playbar = playerControls(steps, box, (i) => {
    const row = steps[i];
    revealTo(i < steps.length - 1 ? row : null);
    updateTally(i);
    return `${row.Date} · ${row.Event} · ${row.Players} players`;
  });

  box.append(showToggles(chart), playbar, tally, chart, lineKey(chart, names, groups));
  return box;
}

// One column of rows over time, like the count of unique players or the number in each event's
// name. Rows with the same _line are joined up, and about(row) is what hovering a dot says.
// onStep, when there is one, adds a play button, and hears the event it's on, or nothing once
// it's at the end. Clicking a dot opens the event.
export function dateChart(rows, { value, about, onStep = null }) {
  const top = roundUp(Math.max(...rows.map((row) => row[value]), 1));
  const { chart, draw, revealTo } = timeChart(rows, top);

  const groups = {};
  const lines = rowsByLine(inDateOrder(rows));
  [...lines.keys()].forEach((name, i) => {
    const color = COLORS[i % COLORS.length];
    const group = svg('g', {
      fill: color, stroke: color, 'clip-path': `url(#${draw.clipId})`,
    });
    const spots = lines.get(name).map((row) => ({
      row,
      x: draw.x(Date.parse(row.Date)).toFixed(1),
      y: draw.y(row[value]).toFixed(1),
    }));
    const path = spots.map((spot, n) => `${n ? 'L' : 'M'}${spot.x},${spot.y}`);
    group.append(svg('path', { d: path.join(''), fill: 'none', 'stroke-width': 1.5 }));
    for (const spot of spots) {
      const dot = svg('circle', { cx: spot.x, cy: spot.y, r: 3, class: 'dot' });
      const words = about(spot.row);
      dot.addEventListener('mousemove', (event) => showTip(event, words));
      dot.addEventListener('mouseleave', hideTip);
      dot.addEventListener('click', () => openEvent(spot.row));
      group.append(dot);
    }
    groups[name] = group;
    chart.append(group);
  });

  const box = document.createElement('div');
  if (onStep) {
    const steps = inDateOrder(rows);
    const playbar = playerControls(steps, box, (i) => {
      const row = i < steps.length - 1 ? steps[i] : null;
      revealTo(row);
      onStep(row);
      return about(steps[i]).join(' · ');
    });
    box.append(playbar);
  }
  box.append(chart, lineKey(chart, Object.keys(groups), groups));
  return box;
}

// Bars, one per row. label and value are column names. Hovering shows the value, and
// clicking calls onPick(row, bar) when there is one.
export function barChart(rows, { label, value, details = [], onPick }) {
  const width = 640;
  const height = 190;
  const bottom = 22;
  const top = roundUp(Math.max(...rows.map((row) => row[value]), 1));
  const step = width / rows.length;

  const chart = svg('svg', { viewBox: `0 0 ${width} ${height}`, class: 'bar-chart' });
  rows.forEach((row, i) => {
    const barHeight = (row[value] / top) * (height - bottom - 18);
    const barWidth = Math.min(step * 0.7, 60);
    const barX = i * step + (step - barWidth) / 2;
    const barY = height - bottom - barHeight;

    const bar = svg('rect', {
      x: barX, y: barY, width: barWidth,
      height: Math.max(barHeight, 0), class: 'bar',
    });
    const lines = [`${row[label]}: ${row[value]} ${value.toLowerCase()}`];
    for (const column of details) {
      lines.push(`${row[column]} ${column.toLowerCase()}`);
    }
    bar.addEventListener('mousemove', (event) => showTip(event, lines));
    bar.addEventListener('mouseleave', hideTip);
    if (onPick) {
      bar.addEventListener('click', () => {
        chart.querySelectorAll('.bar').forEach((other) => other.classList.remove('on'));
        bar.classList.add('on');
        onPick(row, bar);
      });
    }

    chart.append(bar);
    // a chart with a bar for every count would be crowded, so only some bars get labels
    const labelEvery = Math.ceil(rows.length / 25);
    if (i % labelEvery === 0) {
      const at = barX + barWidth / 2;
      const above = text(at, barY - 4, row[value], {
        'text-anchor': 'middle',
      });
      chart.append(above);
      const below = text(at, height - 6, row[label], {
        'text-anchor': 'middle',
      });
      chart.append(below);
    }
  });
  return chart;
}

// A thin bar for every event in a year, as tall as its crowd. most is the biggest crowd
// on the page, so years compare.
export function eventStrip(rows, most) {
  const height = 44;
  const step = 7;
  const width = rows.length * step;
  const chart = svg('svg', { viewBox: `0 0 ${width} ${height}`, class: 'strip' });
  // drawn at its real size, so a bar is as tall in a quiet year as in a busy one
  chart.style.width = `${width}px`;
  chart.style.height = `${height}px`;

  rows.forEach((row, i) => {
    const barHeight = Math.max(2, (row.Players / most) * height);
    const bar = svg('rect', {
      x: i * step, y: height - barHeight, width: step - 2,
      height: barHeight, class: 'bar',
    });
    const about = [row.Event, `${row.Date} · ${row.Players} players`];
    bar.addEventListener('mousemove', (event) => showTip(event, about));
    bar.addEventListener('mouseleave', hideTip);
    bar.addEventListener('click', () => openEvent(row));
    chart.append(bar);
  });
  return chart;
}

// Bars lying down, one per row, for rows with names too long to fit under a bar. value is the
// column they're as long as, full is the value that fills the whole width, and words(row) is
// what's written at the end of each one.
export function sideBars(rows, { label, value, full, words, pictureOf = () => null }) {
  const box = document.createElement('div');
  box.className = 'side-bars';
  for (const row of rows) {
    const name = document.createElement('span');
    name.className = 'side-name';
    const picture = pictureOf(row);
    if (picture) name.append(picture);
    name.append(document.createTextNode(row[label]));

    const bar = document.createElement('span');
    bar.className = 'side-bar';
    const fill = document.createElement('i');
    fill.style.width = `${(100 * row[value]) / full}%`;
    bar.append(fill);

    const end = document.createElement('span');
    end.className = 'side-value';
    end.textContent = words(row);
    box.append(name, bar, end);
  }
  return box;
}
