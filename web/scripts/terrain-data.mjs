// Downloads real terrain for the area a dataset's map table covers, from
// USGS The National Map, into web/public/terrain/ for the dashboard's
// Terrain tab. The towns and people are fictional; the land, water and
// imagery are real (Guadalupe River valley, Kerr County, Texas).
//
//   node web/scripts/terrain-data.mjs [dataset]      (default dev-clean)
//
// Elevation: 3DEP bare-earth DEM. Imagery: USGS Imagery Only (NAIP).
// Water: National Hydrography Dataset flowlines and waterbodies.
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { deflateSync } from "node:zlib";

const dataset = process.argv[2] ?? "dev-clean";
const root = join(dirname(fileURLToPath(import.meta.url)), "..", "..");
const dest = join(root, "web", "public", "terrain");

const DEM_WIDTH = 2560;
const IMAGE_WIDTH = 4096;
const R = 6378137;

const streets = JSON.parse(readFileSync(join(root, "generator", "data", dataset, "map_table.json"), "utf8")).streets;
const lats = streets.map((s) => s.lat);
const lons = streets.map((s) => s.lon);
// Extra land to the south, since the tilted view looks north across it.
const bbox = {
  west: Math.min(...lons) - 0.09,
  east: Math.max(...lons) + 0.09,
  south: Math.min(...lats) - 0.12,
  north: Math.max(...lats) + 0.09,
};

const toX = (lon) => (lon * Math.PI * R) / 180;
const toY = (lat) => R * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
const toLon = (x) => (x / R) * (180 / Math.PI);
const toLat = (y) => (2 * Math.atan(Math.exp(y / R)) - Math.PI / 2) * (180 / Math.PI);

// Request in Web Mercator so pixels line up with the map's projection.
// The box's shape matches the pixel grid exactly, so the server keeps it as is.
const mx = [toX(bbox.west), toX(bbox.east)];
const demHeight = Math.round((DEM_WIDTH * (toY(bbox.north) - toY(bbox.south))) / (mx[1] - mx[0]));
const my = [toY(bbox.south), toY(bbox.south) + ((mx[1] - mx[0]) * demHeight) / DEM_WIDTH];
const box = `${mx[0]},${my[0]},${mx[1]},${my[1]}`;

async function fetchOk(url, what) {
  for (let attempt = 1; attempt <= 5; attempt++) {
    const res = await fetch(url);
    if (res.ok) return res;
    if (attempt === 5) throw new Error(`${what}: HTTP ${res.status}`);
    await new Promise((r) => setTimeout(r, 3000 * attempt));
  }
}

// Minimal PNG writer (RGB, 8 bit). Each row stores its difference from the row
// above (PNG filter "Up"), which suits smooth elevation and compresses well.
const CRC = new Int32Array(256).map((_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c;
});
function crc32(buf) {
  let c = -1;
  for (const b of buf) c = CRC[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ -1) >>> 0;
}
function chunk(type, data) {
  const out = Buffer.alloc(12 + data.length);
  out.writeUInt32BE(data.length, 0);
  out.write(type, 4, "ascii");
  data.copy(out, 8);
  out.writeUInt32BE(crc32(out.subarray(4, 8 + data.length)), 8 + data.length);
  return out;
}
function png(width, height, rgb) {
  const stride = width * 3;
  const raw = Buffer.alloc((stride + 1) * height);
  for (let y = 0; y < height; y++) {
    raw[y * (stride + 1)] = 2;
    for (let x = 0; x < stride; x++) {
      const i = y * stride + x;
      raw[y * (stride + 1) + 1 + x] = (rgb[i] - (y ? rgb[i - stride] : 0)) & 0xff;
    }
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0);
  ihdr.writeUInt32BE(height, 4);
  ihdr.set([8, 2, 0, 0, 0], 8);
  return Buffer.concat([
    Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]),
    chunk("IHDR", ihdr),
    chunk("IDAT", deflateSync(raw, { level: 9 })),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

async function elevation() {
  const w = DEM_WIDTH;
  const h = demHeight;
  const url = `https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?${new URLSearchParams({
    bbox: box,
    bboxSR: "3857",
    imageSR: "3857",
    size: `${w},${h}`,
    format: "bsq",
    pixelType: "F32",
    noData: "-9999",
    interpolation: "RSP_BilinearInterpolation",
    f: "image",
  })}`;
  const buf = Buffer.from(await (await fetchOk(url, "3DEP elevation")).arrayBuffer());
  if (buf.length < w * h * 4) throw new Error(`3DEP elevation: got ${buf.length} bytes, expected ${w * h * 4}`);
  // The float band comes first; a 1-bit validity mask follows it.
  const values = new Float32Array(buf.buffer.slice(buf.byteOffset, buf.byteOffset + w * h * 4));
  let sum = 0;
  let n = 0;
  let min = Infinity;
  let max = -Infinity;
  for (const v of values) {
    if (v > -1000) {
      sum += v;
      n += 1;
      min = Math.min(min, v);
      max = Math.max(max, v);
    }
  }
  if (n === 0) throw new Error("3DEP returned no elevation");
  const fill = sum / n;
  const rgb = Buffer.alloc(w * h * 3);
  values.forEach((raw, i) => {
    const v = raw > -1000 ? raw : fill;
    // Terrarium encoding: height = R * 256 + G + B / 256 - 32768, kept to 1/32 m.
    const t = Math.round((v + 32768) * 32) / 32;
    rgb[i * 3] = Math.floor(t / 256);
    rgb[i * 3 + 1] = Math.floor(t) % 256;
    rgb[i * 3 + 2] = Math.floor((t - Math.floor(t)) * 256);
  });
  writeFileSync(join(dest, "elevation.png"), png(w, h, rgb));
  return { width: w, height: h, min, max, missing: w * h - n };
}

async function imagery() {
  const width = IMAGE_WIDTH;
  const height = Math.round((IMAGE_WIDTH * demHeight) / DEM_WIDTH);
  const url = `https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/export?${new URLSearchParams({
    bbox: box,
    bboxSR: "3857",
    imageSR: "3857",
    size: `${width},${height}`,
    format: "jpg",
    f: "image",
  })}`;
  const res = await fetchOk(url, "USGS imagery");
  if (!res.headers.get("content-type")?.includes("image")) throw new Error("USGS imagery: not an image");
  writeFileSync(join(dest, "imagery.jpg"), Buffer.from(await res.arrayBuffer()));
  return { width, height };
}

async function water(layer, file, where) {
  const base = `https://hydro.nationalmap.gov/arcgis/rest/services/nhd/MapServer/${layer}/query`;
  const features = [];
  for (let offset = 0; ; offset += 1000) {
    const params = new URLSearchParams({
      where,
      geometry: `${bbox.west},${bbox.south},${bbox.east},${bbox.north}`,
      geometryType: "esriGeometryEnvelope",
      inSR: "4326",
      spatialRel: "esriSpatialRelIntersects",
      outFields: "*",
      outSR: "4326",
      returnGeometry: "true",
      resultOffset: String(offset),
      resultRecordCount: "1000",
      f: "geojson",
    });
    const page = await (await fetchOk(`${base}?${params}`, `NHD layer ${layer}`)).json();
    const batch = page.features ?? [];
    for (const f of batch) {
      const p = f.properties ?? {};
      f.properties = { name: p.gnis_name ?? p.GNIS_NAME ?? null, ftype: p.ftype ?? p.FTYPE ?? null };
    }
    features.push(...batch);
    if (batch.length < 1000) break;
  }
  writeFileSync(join(dest, file), JSON.stringify({ type: "FeatureCollection", features }));
  return features.length;
}

mkdirSync(dest, { recursive: true });
const [dem, image, rivers, waterbodies] = await Promise.all([
  elevation(),
  imagery(),
  water(6, "rivers.geojson", "gnis_name IS NOT NULL"),
  water(12, "waterbodies.geojson", "1=1"),
]);

const meta = {
  dataset,
  bounds: [toLon(mx[0]), toLat(my[0]), toLon(mx[1]), toLat(my[1])],
  elevation: { width: dem.width, height: dem.height, min: dem.min, max: dem.max },
  imagery: image,
  fetchedAt: new Date().toISOString(),
  sources: [
    "Elevation: USGS 3D Elevation Program (3DEP)",
    "Imagery: USGS The National Map, USDA NAIP",
    "Water: USGS National Hydrography Dataset",
  ],
};
writeFileSync(join(dest, "meta.json"), JSON.stringify(meta, null, 2));
console.log(
  `Terrain for ${dataset}: ${dem.width}x${dem.height} elevation (${dem.min.toFixed(0)} to ${dem.max.toFixed(0)} m, ${dem.missing} gaps filled), ${image.width}x${image.height} imagery, ${rivers} river lines, ${waterbodies} waterbodies.`,
);
