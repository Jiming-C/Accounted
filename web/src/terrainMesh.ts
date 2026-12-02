// Builds the terrain mesh in a worker bundled with the app (no CDN), and hands
// deck.gl's TerrainLayer a coarse mesh first and the full one when it is ready.

export interface MeshRequest {
  url: string;
  bounds: [number, number, number, number];
  decoder: { rScaler: number; gScaler: number; bScaler: number; offset: number };
  maxError: number;
}

export interface TerrainMeshData {
  positions: Float32Array;
  texCoords: Float32Array;
  indices: Uint32Array;
  boundingBox: [[number, number, number], [number, number, number]];
}

// The shape loaders.gl meshes have, which SimpleMeshLayer reads.
function asMesh(m: TerrainMeshData) {
  return {
    header: { vertexCount: m.indices.length, boundingBox: m.boundingBox },
    mode: 4,
    indices: { value: m.indices, size: 1 },
    attributes: {
      POSITION: { value: m.positions, size: 3 },
      TEXCOORD_0: { value: m.texCoords, size: 2 },
    },
  };
}

export type Mesh = ReturnType<typeof asMesh>;

export interface MeshJob {
  coarse: Promise<Mesh>;
  full: Promise<Mesh>;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((ok, no) => {
    resolve = ok;
    reject = no;
  });
  return { promise, resolve, reject };
}

const jobs = new Map<string, MeshJob>();

export function meshJob(req: MeshRequest): MeshJob {
  const key = JSON.stringify(req);
  const known = jobs.get(key);
  if (known) return known;
  const coarse = deferred<Mesh>();
  const full = deferred<Mesh>();
  const worker = new Worker(new URL("./terrainMesh.worker.ts", import.meta.url), { type: "module" });
  worker.onmessage = (e: MessageEvent<{ detail: "coarse" | "full"; mesh: TerrainMeshData }>) => {
    if (e.data.detail === "coarse") return coarse.resolve(asMesh(e.data.mesh));
    full.resolve(asMesh(e.data.mesh));
    worker.terminate();
  };
  worker.onerror = (e) => {
    coarse.reject(e);
    full.reject(e);
    worker.terminate();
    jobs.delete(key);
  };
  worker.postMessage(req);
  const job = { coarse: coarse.promise, full: full.promise };
  jobs.set(key, job);
  return job;
}
