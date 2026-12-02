// Turns the terrarium elevation PNG into a triangle mesh off the main thread.
// It posts a coarse mesh first (from every 4th pixel) so the valley shows at
// once, then the full-detail mesh.
import Delatin from "delatin";
import type { MeshRequest, TerrainMeshData } from "./terrainMesh";

const COARSE_STEP = 4;

function mesh(
  grid: Float32Array,
  gw: number,
  gh: number,
  step: number,
  maxError: number,
  req: MeshRequest,
  w: number,
  h: number,
): TerrainMeshData {
  const tin = new Delatin(grid, gw, gh);
  tin.run(maxError);
  const coords: number[] = tin.coords;
  const n = coords.length / 2;
  const [west, south, east, north] = req.bounds;
  const positions = new Float32Array(n * 3);
  const texCoords = new Float32Array(n * 2);
  let minZ = Infinity;
  let maxZ = -Infinity;
  for (let i = 0; i < n; i++) {
    const gx = coords[2 * i];
    const gy = coords[2 * i + 1];
    const x = Math.min(gx * step, w);
    const y = Math.min(gy * step, h);
    const z = grid[gy * gw + gx];
    positions[3 * i] = west + (x / w) * (east - west);
    positions[3 * i + 1] = north - (y / h) * (north - south);
    positions[3 * i + 2] = z;
    texCoords[2 * i] = x / w;
    texCoords[2 * i + 1] = y / h;
    if (z < minZ) minZ = z;
    if (z > maxZ) maxZ = z;
  }
  return {
    positions,
    texCoords,
    indices: Uint32Array.from(tin.triangles),
    boundingBox: [
      [west, south, minZ],
      [east, north, maxZ],
    ],
  };
}

self.onmessage = async (e: MessageEvent<MeshRequest>) => {
  const req = e.data;
  const blob = await (await fetch(req.url)).blob();
  const bitmap = await createImageBitmap(blob, { colorSpaceConversion: "none", premultiplyAlpha: "none" });
  const w = bitmap.width;
  const h = bitmap.height;
  const ctx = new OffscreenCanvas(w, h).getContext("2d", { willReadFrequently: true })!;
  ctx.drawImage(bitmap, 0, 0);
  const px = ctx.getImageData(0, 0, w, h).data;
  const { rScaler, gScaler, bScaler, offset } = req.decoder;

  // Heights on a (w + 1) x (h + 1) grid; the last row and column repeat the edge.
  const gw = w + 1;
  const gh = h + 1;
  const grid = new Float32Array(gw * gh);
  for (let y = 0; y < gh; y++) {
    const sy = Math.min(y, h - 1);
    for (let x = 0; x < gw; x++) {
      const k = (sy * w + Math.min(x, w - 1)) * 4;
      grid[y * gw + x] = px[k] * rScaler + px[k + 1] * gScaler + px[k + 2] * bScaler + offset;
    }
  }

  const cw = Math.ceil(w / COARSE_STEP) + 1;
  const ch = Math.ceil(h / COARSE_STEP) + 1;
  const coarse = new Float32Array(cw * ch);
  for (let y = 0; y < ch; y++) {
    for (let x = 0; x < cw; x++) {
      coarse[y * cw + x] = grid[Math.min(y * COARSE_STEP, h) * gw + Math.min(x * COARSE_STEP, w)];
    }
  }
  const send = (detail: "coarse" | "full", m: TerrainMeshData) =>
    (self as unknown as Worker).postMessage({ detail, mesh: m }, [
      m.positions.buffer,
      m.texCoords.buffer,
      m.indices.buffer,
    ]);
  send("coarse", mesh(coarse, cw, ch, COARSE_STEP, req.maxError * 3, req, w, h));
  send("full", mesh(grid, gw, gh, 1, req.maxError, req, w, h));
};
