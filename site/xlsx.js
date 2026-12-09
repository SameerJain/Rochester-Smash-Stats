// Reads an Excel file into { 'Sheet name': [ { 'Column': value, ... }, ... ] }.
//
// An .xlsx file is a zip of xml files. xl/workbook.xml lists the sheets, xl/worksheets/sheet1.xml and so on hold
// the cells, and xl/sharedStrings.xml holds the text, which cells point to by number.

export async function readWorkbook(url) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Couldn't load ${url}`);
  const files = await unzip(new Uint8Array(await response.arrayBuffer()));

  const strings = [];
  for (const [, item] of (files['xl/sharedStrings.xml'] || '').matchAll(/<si>([\s\S]*?)<\/si>/g)) {
    strings.push(textIn(item));
  }

  // which file each sheet is in
  const sheetFiles = {};
  for (const [tag] of files['xl/_rels/workbook.xml.rels'].matchAll(/<Relationship\b[^>]*>/g)) {
    const { Id, Target } = attributes(tag);
    sheetFiles[Id] = 'xl/' + Target.replace(/^\/?xl\//, '');
  }

  const book = {};
  for (const [tag] of files['xl/workbook.xml'].matchAll(/<sheet\b[^>]*>/g)) {
    const sheet = attributes(tag);
    book[sheet.name] = readSheet(files[sheetFiles[sheet['r:id']]], strings);
  }
  return book;
}

function readSheet(xml, strings) {
  const rows = [];
  for (const [, cells] of xml.matchAll(/<row\b[^>]*>([\s\S]*?)<\/row>/g)) {
    const row = [];
    for (const [, tag, inside = ''] of cells.matchAll(/<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)/g)) {
      const cell = attributes(tag);
      row[columnNumber(cell.r)] = cellValue(cell.t, inside, strings);
    }
    rows.push(row);
  }

  // the first row is the column names
  const [names = [], ...body] = rows;
  return body.map((cells) => {
    const row = {};
    names.forEach((name, i) => { row[name] = cells[i] ?? null; });
    return row;
  });
}

function cellValue(type, inside, strings) {
  const value = inside.match(/<v>([\s\S]*?)<\/v>/)?.[1];
  if (type === 's') return strings[Number(value)];
  if (type === 'inlineStr') return textIn(inside);
  if (type === 'str') return unescapeXml(value ?? '');
  if (type === 'b') return value === '1';
  return value === undefined ? null : Number(value);
}

// "AB12" is the 28th column
function columnNumber(reference) {
  let n = 0;
  for (const letter of reference.match(/^[A-Z]+/)[0]) n = n * 26 + letter.charCodeAt(0) - 64;
  return n - 1;
}

function textIn(xml) {
  let text = '';
  for (const [, part] of xml.matchAll(/<t\b[^>]*>([\s\S]*?)<\/t>/g)) text += part;
  return unescapeXml(text);
}

function attributes(tag) {
  const found = {};
  for (const [, name, value] of tag.matchAll(/([\w:]+)="([^"]*)"/g)) found[name] = unescapeXml(value);
  return found;
}

function unescapeXml(text) {
  return text
    .replace(/&#x([0-9a-f]+);/gi, (_, hex) => String.fromCodePoint(parseInt(hex, 16)))
    .replace(/&#(\d+);/g, (_, number) => String.fromCodePoint(Number(number)))
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'")
    .replace(/&amp;/g, '&');
}

// A zip ends with a list of every file in it: its name, where it starts and how it's packed.
async function unzip(bytes) {
  const data = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);

  let end = bytes.length - 22;
  while (data.getUint32(end, true) !== 0x06054b50) end--;
  const count = data.getUint16(end + 10, true);
  let entry = data.getUint32(end + 16, true);

  const files = {};
  for (let i = 0; i < count; i++) {
    const method = data.getUint16(entry + 10, true);
    const size = data.getUint32(entry + 20, true);
    const nameLength = data.getUint16(entry + 28, true);
    const extraLength = data.getUint16(entry + 30, true);
    const commentLength = data.getUint16(entry + 32, true);
    const header = data.getUint32(entry + 42, true);
    const name = new TextDecoder().decode(bytes.subarray(entry + 46, entry + 46 + nameLength));

    const start = header + 30 + data.getUint16(header + 26, true) + data.getUint16(header + 28, true);
    files[name] = await inflate(bytes.subarray(start, start + size), method);
    entry += 46 + nameLength + extraLength + commentLength;
  }
  return files;
}

async function inflate(packed, method) {
  if (method === 0) return new TextDecoder().decode(packed);
  const stream = new Blob([packed]).stream().pipeThrough(new DecompressionStream('deflate-raw'));
  return new Response(stream).text();
}
