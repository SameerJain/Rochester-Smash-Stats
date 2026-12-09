// Maps of where players are from and where events were held, with Leaflet and OpenStreetMap.
// Leaflet only loads once someone scrolls near a map, so the rest of the page never waits on it.

const LEAFLET = 'https://unpkg.com/leaflet@1.9.4/dist/';
let leaflet;

function loadLeaflet() {
  leaflet ??= new Promise((resolve, reject) => {
    const style = Object.assign(document.createElement('link'), {
      rel: 'stylesheet',
      href: LEAFLET + 'leaflet.css',
      integrity: 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY=',
      crossOrigin: '',
    });
    const script = Object.assign(document.createElement('script'), {
      src: LEAFLET + 'leaflet.js',
      integrity: 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo=',
      crossOrigin: '',
      onload: () => resolve(window.L),
      onerror: reject,
    });
    document.head.append(style, script);
  });
  return leaflet;
}

// rows have _lat and _lng. name is the column to label each circle with, and count the one that sizes it
export function placeMap(rows, { name, count }) {
  const box = document.createElement('div');
  box.className = 'map';

  const watcher = new IntersectionObserver(async (entries) => {
    if (!entries[0].isIntersecting) return;
    watcher.disconnect();

    const L = await loadLeaflet();
    const map = L.map(box, { scrollWheelZoom: false });
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 18,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);

    for (const row of rows) {
      const label = document.createElement('span');
      label.textContent = `${row[name]}: ${row[count]}`;
      L.circleMarker([row._lat, row._lng], {
        radius: 5 + Math.sqrt(row[count]) * 2,
        color: '#4c78a8',
        weight: 1,
        fillOpacity: 0.5,
      }).bindTooltip(label).addTo(map);
    }

    // zoom to the ten biggest, so one person from far away doesn't zoom the map out to the whole world
    const biggest = [...rows].sort((a, b) => b[count] - a[count]).slice(0, 10);
    map.fitBounds(biggest.map((row) => [row._lat, row._lng]), { maxZoom: 11, padding: [30, 30] });
  }, { rootMargin: '400px' });

  watcher.observe(box);
  return box;
}
