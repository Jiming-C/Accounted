import {
  AmbientLight,
  DirectionalLight,
  FlyToInterpolator,
  LightingEffect,
  type Color,
  type MapViewState,
  type PickingInfo,
} from "@deck.gl/core";
import { _TerrainExtension as TerrainExtension } from "@deck.gl/extensions";
import { TerrainLayer } from "@deck.gl/geo-layers";
import { ColumnLayer, GeoJsonLayer, PathLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import DeckGL from "@deck.gl/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { meshJob, type MeshJob } from "../terrainMesh";
import { displayName, locate, spread } from "../data";
import { NEED_LABEL, STATUS_LABEL } from "../labels";
import type { Case, CaseStatus, StreetEntry } from "../types";

interface Props {
  cases: Case[];
  streets: StreetEntry[];
  selected: Case | null;
  onSelect: (id: string) => void;
  onOpenCase: () => void;
}

interface TerrainMeta {
  bounds: [number, number, number, number];
  elevation: { min: number; max: number };
}

type Lines = GeoJSON.FeatureCollection<GeoJSON.LineString | GeoJSON.MultiLineString, { name: string | null }>;

interface Terrain {
  meta: TerrainMeta;
  day: ImageBitmap;
  night: ImageBitmap;
  rivers: { path: number[][]; main: boolean }[];
  waterbodies: GeoJSON.FeatureCollection;
  riverLabel: [number, number] | null;
}

interface Pin {
  c: Case;
  position: [number, number];
}

// Relief is shown three times its real height so the valley reads at this scale.
const EXAGGERATION = 3;
const MAIN_RIVER = "Guadalupe River";
const BASE = `${import.meta.env.BASE_URL}terrain/`;

const COLOR: Record<CaseStatus, [number, number, number]> = {
  needs_rescue: [255, 122, 89],
  missing: [255, 199, 153],
  pending_confirmation: [156, 195, 255],
  confirmed_safe: [138, 133, 119],
};
const BEAM: Record<CaseStatus, number> = {
  needs_rescue: 520,
  missing: 320,
  pending_confirmation: 150,
  confirmed_safe: 0,
};

const GLOW = {
  depthWriteEnabled: false,
  blendColorOperation: "add",
  blendColorSrcFactor: "src-alpha",
  blendColorDstFactor: "one",
  blendAlphaOperation: "add",
  blendAlphaSrcFactor: "one",
  blendAlphaDstFactor: "one-minus-src-alpha",
} as const;

const onTerrain = [new TerrainExtension()];

const LIGHTS = {
  night: new LightingEffect({
    ambient: new AmbientLight({ color: [170, 185, 235], intensity: 0.55 }),
    moon: new DirectionalLight({ color: [200, 212, 255], intensity: 1.0, direction: [1.2, -1, -0.7] }),
  }),
  day: new LightingEffect({
    ambient: new AmbientLight({ color: [255, 250, 240], intensity: 0.7 }),
    sun: new DirectionalLight({ color: [255, 240, 215], intensity: 1.1, direction: [1.2, -1, -0.8] }),
  }),
};

const OVERVIEW: MapViewState = {
  longitude: -99.022,
  latitude: 30.02,
  zoom: 11.58,
  pitch: 56,
  bearing: -10,
  minZoom: 10.5,
  maxZoom: 16,
  maxPitch: 78,
};

async function getJson<T>(file: string): Promise<T> {
  const res = await fetch(BASE + file);
  if (!res.ok || res.headers.get("content-type")?.includes("text/html")) throw new Error(file);
  return res.json();
}

// The aerial photo, and a moonlit grade of it: darker, cooler, less colour.
// Both stay decoded bitmaps, so nothing is re-encoded or fetched twice.
async function imagery(url: string): Promise<{ day: ImageBitmap; night: ImageBitmap }> {
  const day = await createImageBitmap(await (await fetch(url)).blob());
  const canvas = document.createElement("canvas");
  canvas.width = day.width;
  canvas.height = day.height;
  const ctx = canvas.getContext("2d")!;
  ctx.filter = "brightness(0.72) saturate(0.6) contrast(1.12)";
  ctx.drawImage(day, 0, 0);
  ctx.filter = "none";
  ctx.globalCompositeOperation = "multiply";
  ctx.fillStyle = "#a9b8dc";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  return { day, night: await createImageBitmap(canvas) };
}

async function loadTerrain(): Promise<Terrain> {
  const [meta, rivers, waterbodies, { day, night }] = await Promise.all([
    getJson<TerrainMeta>("meta.json"),
    getJson<Lines>("rivers.geojson"),
    getJson<GeoJSON.FeatureCollection>("waterbodies.geojson"),
    imagery(`${BASE}imagery.jpg`),
  ]);
  const paths = rivers.features.flatMap((f) => {
    const main = f.properties?.name === MAIN_RIVER;
    const lines = f.geometry.type === "LineString" ? [f.geometry.coordinates] : f.geometry.coordinates;
    return lines.map((path) => ({ path, main }));
  });
  // Label the river where it runs between the middle towns.
  const mainPoints = paths.filter((p) => p.main).flatMap((p) => p.path);
  const mid = (meta.bounds[0] + meta.bounds[2]) / 2 - 0.035;
  const riverLabel = mainPoints.length
    ? (mainPoints.reduce((a, b) => (Math.abs(b[0] - mid) < Math.abs(a[0] - mid) ? b : a)) as [number, number])
    : null;
  return { meta, day, night, rivers: paths, waterbodies, riverLabel };
}

function title(s: string): string {
  return s.replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export default function CaseTerrain({ cases, streets, selected, onSelect, onOpenCase }: Props) {
  const selectedId = selected?.case_id ?? null;
  const [terrain, setTerrain] = useState<Terrain | null>(null);
  const [failed, setFailed] = useState(false);
  const [detail, setDetail] = useState<"none" | "coarse" | "full">("none");
  const [overPin, setOverPin] = useState(false);
  const [daylight, setDaylight] = useState(false);
  const [view, setView] = useState<MapViewState>(OVERVIEW);
  const lastSelected = useRef(selectedId);

  useEffect(() => {
    let live = true;
    loadTerrain().then(
      (t) => live && setTerrain(t),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);

  const all = useMemo(
    () =>
      cases.flatMap((c): Pin[] => {
        const a = c.fields.address.value;
        const spot = a ? locate(a.street, a.town, streets) : null;
        if (!spot) return [];
        const [lat, lon] = spread(c.case_id, spot.lat, spot.lon);
        return [{ c, position: [lon, lat] }];
      }),
    [cases, streets],
  );
  const bounds = terrain?.meta.bounds;
  const pins = useMemo(
    () =>
      bounds
        ? all.filter(
            (p) =>
              p.position[0] > bounds[0] &&
              p.position[0] < bounds[2] &&
              p.position[1] > bounds[1] &&
              p.position[1] < bounds[3],
          )
        : [],
    [all, bounds],
  );
  // Lights draw in order, so the selected case and the most urgent ones end on top.
  const ordered = useMemo(() => {
    const rank = (p: Pin) => (p.c.case_id === selectedId ? 9 : 3 - Object.keys(BEAM).indexOf(p.c.status));
    return [...pins].sort((a, b) => rank(a) - rank(b));
  }, [pins, selectedId]);

  const towns = useMemo(() => {
    const sums = new Map<string, { lat: number; lon: number; n: number }>();
    for (const s of streets) {
      const t = sums.get(s.town) ?? { lat: 0, lon: 0, n: 0 };
      sums.set(s.town, { lat: t.lat + s.lat, lon: t.lon + s.lon, n: t.n + 1 });
    }
    return [...sums].map(([name, t]) => ({ name: title(name), position: [t.lon / t.n, t.lat / t.n] }));
  }, [streets]);

  useEffect(() => {
    if (selectedId === lastSelected.current) return;
    lastSelected.current = selectedId;
    const pin = pins.find((p) => p.c.case_id === selectedId);
    if (!pin) return;
    setView((v) => ({
      ...v,
      longitude: pin.position[0],
      latitude: pin.position[1] - 0.002,
      zoom: Math.max(v.zoom, 13.4),
      pitch: Math.max(v.pitch ?? 0, 55),
      transitionDuration: 1800,
      transitionInterpolator: new FlyToInterpolator({ speed: 1.4 }),
    }));
  }, [selectedId, pins]);

  // A new decoder object would make the layer rebuild the mesh, so keep one.
  const minElevation = terrain?.meta.elevation.min;
  const decoder = useMemo(() => {
    const floor = Math.floor(minElevation ?? 0) - 5;
    return {
      rScaler: 256 * EXAGGERATION,
      gScaler: EXAGGERATION,
      bScaler: EXAGGERATION / 256,
      offset: -(32768 + floor) * EXAGGERATION,
    };
  }, [minElevation]);

  const bounds4 = terrain?.meta.bounds;
  const job = useMemo<MeshJob | null>(
    () =>
      bounds4
        ? meshJob({ url: new URL(`${BASE}elevation.png`, location.href).href, bounds: bounds4, decoder, maxError: 2 })
        : null,
    [bounds4, decoder],
  );
  useEffect(() => {
    if (!job) return;
    let live = true;
    job.coarse.then(() => live && setDetail((d) => (d === "none" ? "coarse" : d)));
    job.full.then(
      () => live && setDetail("full"),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [job]);

  if (failed) {
    return (
      <div className="map-frame terrain-frame">
        <p className="terrain-empty">
          The terrain isn't downloaded yet. Run <code>node web/scripts/terrain-data.mjs</code> from the repo root, then
          reload.
        </p>
      </div>
    );
  }

  const selectedPin = pins.find((p) => p.c.case_id === selectedId) ?? null;
  const urgent = ordered.filter((p) => BEAM[p.c.status] > 0);

  // The mesh comes from our own worker: coarse first, then full detail.
  const ground =
    terrain && job && detail !== "none"
      ? new TerrainLayer({
          id: "terrain",
          bounds: terrain.meta.bounds,
          elevationData: `${BASE}elevation.png#${detail}`,
          fetch: (url: string) => (url.endsWith("#full") ? job.full : job.coarse),
          texture: (daylight ? terrain.day : terrain.night) as unknown as string,
          elevationDecoder: decoder,
          meshMaxError: 2,
          material: { ambient: 0.4, diffuse: 0.75, shininess: 6, specularColor: [20, 22, 30] },
          operation: "terrain+draw",
        })
      : null;

  const layers = terrain
    ? [
        ground,
        new GeoJsonLayer({
          id: "ponds",
          data: terrain.waterbodies,
          stroked: false,
          getFillColor: daylight ? [70, 140, 190, 150] : [90, 200, 255, 70],
          pickable: true,
          extensions: onTerrain,
        }),
        new PathLayer({
          id: "river-glow",
          data: terrain.rivers,
          getPath: (d) => d.path as [number, number][],
          getWidth: (d) => (d.main ? 14 : 5),
          widthUnits: "pixels",
          getColor: daylight ? [80, 170, 230, 60] : [70, 200, 255, 70],
          capRounded: true,
          jointRounded: true,
          pickable: true,
          extensions: onTerrain,
        }),
        new PathLayer({
          id: "river",
          data: terrain.rivers,
          getPath: (d) => d.path as [number, number][],
          getWidth: (d) => (d.main ? 3 : 1.2),
          widthUnits: "pixels",
          getColor: (d) => (d.main ? [190, 240, 255, 235] : [140, 215, 250, 170]),
          capRounded: true,
          jointRounded: true,
          pickable: true,
          extensions: onTerrain,
        }),
        new ColumnLayer<Pin>({
          id: "beams",
          data: urgent,
          getPosition: (p) => p.position,
          getElevation: (p) => (p.c.case_id === selectedId ? 1100 : BEAM[p.c.status]),
          getFillColor: (p) => [...COLOR[p.c.status], p.c.case_id === selectedId ? 230 : 70] as Color,
          radius: 7,
          diskResolution: 8,
          extruded: true,
          material: false,
          pickable: true,
          parameters: GLOW,
          updateTriggers: { getElevation: selectedId, getFillColor: selectedId },
          extensions: onTerrain,
        }),
        new ScatterplotLayer<Pin>({
          id: "halos",
          data: ordered,
          getPosition: (p) => p.position,
          getRadius: (p) => (p.c.case_id === selectedId ? 90 : 34),
          radiusMinPixels: 3,
          radiusMaxPixels: 26,
          getFillColor: (p) => [...COLOR[p.c.status], p.c.case_id === selectedId ? 90 : 38] as Color,
          billboard: true,
          parameters: { depthWriteEnabled: false },
          updateTriggers: { getRadius: selectedId },
          extensions: onTerrain,
        }),
        new ScatterplotLayer<Pin>({
          id: "lights",
          data: ordered,
          getPosition: (p) => p.position,
          getRadius: (p) => (p.c.case_id === selectedId ? 22 : 9),
          radiusMinPixels: 1.6,
          radiusMaxPixels: 7,
          getFillColor: (p) => [...COLOR[p.c.status].map((v) => Math.min(255, v + 40)), 255] as unknown as Color,
          stroked: true,
          getLineColor: (p) => (p.c.case_id === selectedId ? [255, 255, 255, 255] : [0, 0, 0, 0]),
          lineWidthUnits: "pixels",
          getLineWidth: 1.5,
          billboard: true,
          pickable: true,
          autoHighlight: true,
          highlightColor: [255, 255, 255, 255],
          updateTriggers: { getRadius: selectedId, getLineColor: selectedId },
          extensions: onTerrain,
        }),
        new TextLayer({
          id: "places",
          data: [
            ...towns.map((t) => ({ ...t, river: false })),
            ...(terrain.riverLabel ? [{ name: MAIN_RIVER, position: terrain.riverLabel, river: true }] : []),
          ],
          getPosition: (d) => d.position as [number, number],
          getText: (d) => d.name,
          getSize: (d) => (d.river ? 12 : 14),
          getColor: (d) => (d.river ? [170, 230, 255, 230] : [242, 232, 208, 235]),
          getPixelOffset: (d) => (d.river ? [0, 16] : [0, -26]),
          fontFamily: "Inter, ui-sans-serif, system-ui, sans-serif",
          fontWeight: 600,
          fontSettings: { sdf: true },
          outlineWidth: 3,
          outlineColor: [7, 8, 13, 220],
          billboard: true,
          extensions: onTerrain,
        }),
      ]
    : [];

  const counts = (Object.keys(COLOR) as CaseStatus[]).map(
    (s) => [s, pins.filter((p) => p.c.status === s).length] as const,
  );
  const outside = all.length - pins.length;

  return (
    <div className={`map-frame terrain-frame${daylight ? " day" : ""}`}>
      <DeckGL
        viewState={view}
        onViewStateChange={({ viewState }) => setView(viewState as MapViewState)}
        controller={{ dragRotate: true, touchRotate: true, scrollZoom: { smooth: true, speed: 0.01 } }}
        layers={layers}
        effects={[daylight ? LIGHTS.day : LIGHTS.night]}
        onClick={(info: PickingInfo<Pin>) => isPin(info) && onSelect(info.object!.c.case_id)}
        onHover={(info: PickingInfo<Pin>) => setOverPin(isPin(info))}
        getCursor={({ isDragging }) => (isDragging ? "grabbing" : overPin ? "pointer" : "grab")}
        getTooltip={(info: PickingInfo<Pin>) =>
          isPin(info)
            ? {
                html: `<strong>${escapeHtml(displayName(info.object!.c))}</strong><span>${STATUS_LABEL[info.object!.c.status]}${
                  info.object!.c.fields.address.value?.street
                    ? ` · ${escapeHtml(title(info.object!.c.fields.address.value.street))}`
                    : ""
                }</span>`,
                className: "terrain-tip",
              }
            : null
        }
      />

      {detail === "none" && <p className="terrain-loading">Building the terrain from USGS elevation…</p>}

      <div className="terrain-legend" aria-label="Legend">
        {counts.map(([s, n]) => (
          <span key={s} className={`legend-item status-${s}`}>
            <i aria-hidden />
            {STATUS_LABEL[s]} <b>{n}</b>
          </span>
        ))}
      </div>

      <div className="terrain-controls">
        <div className="segmented" role="group" aria-label="Lighting">
          <button className={!daylight ? "active" : ""} aria-pressed={!daylight} onClick={() => setDaylight(false)}>
            Night
          </button>
          <button className={daylight ? "active" : ""} aria-pressed={daylight} onClick={() => setDaylight(true)}>
            Daylight
          </button>
        </div>
        <button
          className="chip"
          onClick={() =>
            setView({ ...OVERVIEW, transitionDuration: 1400, transitionInterpolator: new FlyToInterpolator() })
          }
        >
          Whole valley
        </button>
        {selectedPin && (
          <button
            className="chip"
            onClick={() =>
              setView((v) => ({
                ...v,
                longitude: selectedPin.position[0],
                latitude: selectedPin.position[1] - 0.002,
                zoom: Math.max(v.zoom, 13.4),
                transitionDuration: 1400,
                transitionInterpolator: new FlyToInterpolator(),
              }))
            }
          >
            Go to {displayName(selectedPin.c)}
          </button>
        )}
      </div>

      {selected && <SelectedCard item={selected} placed={!!selectedPin} onOpen={onOpenCase} />}

      <p className="terrain-note">
        Real land: Guadalupe River valley, Kerr County, Texas. Towns and people are fictional. Lights are street-level,
        never a house. Height shown ×{EXAGGERATION}. Drag to pan, right-drag or Ctrl-drag to tilt and turn.
        {outside > 0 && ` ${outside} pinned ${outside === 1 ? "case is" : "cases are"} outside this terrain.`}
        <br />
        Elevation: USGS 3DEP. Imagery: USDA NAIP via USGS The National Map. Water: USGS National Hydrography Dataset.
      </p>
    </div>
  );
}

function SelectedCard({ item, placed, onOpen }: { item: Case; placed: boolean; onOpen: () => void }) {
  const f = item.fields;
  const age = f.age.value;
  return (
    <section className="terrain-card" aria-label="Selected case">
      <p className={`terrain-card-status status-${item.status}`}>{STATUS_LABEL[item.status]}</p>
      <h3>
        {displayName(item)}
        {age !== null && <span className="muted">, {age}</span>}
      </h3>
      <dl>
        <dt>Address</dt>
        <dd>{f.address.value?.text ?? "Unknown"}</dd>
        {f.last_seen.value && (
          <>
            <dt>Last seen</dt>
            <dd>{f.last_seen.value}</dd>
          </>
        )}
        {f.needs.value.length > 0 && (
          <>
            <dt>Needs</dt>
            <dd>{f.needs.value.map((n) => NEED_LABEL[n]).join(", ")}</dd>
          </>
        )}
        <dt>Reports</dt>
        <dd>{item.mention_ids.length}</dd>
      </dl>
      {!placed && <p className="muted">Not on the map: the street or town is unknown.</p>}
      <button className="chip" onClick={onOpen}>
        Open full case
      </button>
    </section>
  );
}

// Rivers and ponds are pickable only so deck.gl's terrain picking stays consistent; only people react.
function isPin(info: PickingInfo<Pin>): boolean {
  return Boolean(info.object) && (info.layer?.id === "lights" || info.layer?.id === "beams");
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (ch) => `&#${ch.charCodeAt(0)};`);
}
