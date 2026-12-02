import { divIcon, type PathOptions } from "leaflet";
import { memo, useMemo } from "react";
import { CircleMarker, MapContainer, Marker, TileLayer, Tooltip } from "react-leaflet";
import { displayName, locate, spread } from "../data";
import { STATUS_LABEL, STATUS_ORDER, titleCase } from "../labels";
import type { Case, CaseStatus, StreetEntry } from "../types";

interface Props {
  cases: Case[];
  streets: StreetEntry[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

interface Pin {
  c: Case;
  town: string;
  at: [number, number];
  on: { click: () => void };
}

const COLOR: Record<CaseStatus, string> = {
  needs_rescue: "#ff7a59",
  missing: "#ffc799",
  pending_confirmation: "#9cc3ff",
  confirmed_safe: "#8a8577",
};

// One style object per look, so Leaflet only restyles points that changed.
const DOT = Object.fromEntries(
  STATUS_ORDER.map((s) => [
    s,
    { radius: 3.5, color: "#07080d", weight: 1, fillColor: COLOR[s], fillOpacity: 0.95 } as PathOptions,
  ]),
) as Record<CaseStatus, PathOptions>;
const SELECTED = Object.fromEntries(
  STATUS_ORDER.map((s) => [s, { ...DOT[s], color: "#f2e8d0", weight: 2 } as PathOptions]),
) as Record<CaseStatus, PathOptions>;
const RING: PathOptions = { stroke: false, fillColor: COLOR.needs_rescue, fillOpacity: 0.22, interactive: false };

// Draw calm statuses first so urgent ones sit on top.
const LAYER: Record<CaseStatus, number> = {
  confirmed_safe: 0,
  pending_confirmation: 1,
  missing: 2,
  needs_rescue: 3,
};

function townLabel(name: string, missing: number, rescue: number) {
  return divIcon({
    className: "town-label",
    iconSize: [0, 0],
    html:
      `<span><b>${titleCase(name)}</b>` +
      `<em>${missing} missing</em>${rescue ? `<em><i>${rescue} need rescue</i></em>` : ""}</span>`,
  });
}

function CaseMap({ cases, streets, selectedId, onSelect }: Props) {
  const pins = useMemo(
    () =>
      cases
        .flatMap((c): Pin[] => {
          const a = c.fields.address.value;
          const spot = a ? locate(a.street, a.town, streets) : null;
          if (!spot) return [];
          return [
            { c, town: spot.town, at: spread(c.case_id, spot.lat, spot.lon), on: { click: () => onSelect(c.case_id) } },
          ];
        })
        .sort((a, b) => LAYER[a.c.status] - LAYER[b.c.status]),
    [cases, streets, onSelect],
  );

  const towns = useMemo(() => {
    const out = new Map<string, { lat: number; lon: number; n: number; top: number }>();
    for (const s of streets) {
      const t = out.get(s.town) ?? { lat: 0, lon: 0, n: 0, top: -90 };
      out.set(s.town, { lat: t.lat + s.lat, lon: t.lon + s.lon, n: t.n + 1, top: Math.max(t.top, s.lat) });
    }
    return [...out].map(([name, t]) => ({ name, at: [t.top + 0.0025, t.lon / t.n] as [number, number] }));
  }, [streets]);

  const counts = useMemo(() => {
    const m = new Map<string, { missing: number; rescue: number }>();
    for (const p of pins) {
      const t = m.get(p.town) ?? { missing: 0, rescue: 0 };
      if (p.c.status === "missing" || p.c.status === "needs_rescue") t.missing += 1;
      if (p.c.status === "needs_rescue") t.rescue += 1;
      m.set(p.town, t);
    }
    return m;
  }, [pins]);

  const bounds = useMemo(() => {
    const pts = (pins.length ? pins.map((p) => p.at) : streets.map((s) => [s.lat, s.lon])) as [number, number][];
    return pts.length ? pts : null;
  }, [pins, streets]);

  const selected = pins.find((p) => p.c.case_id === selectedId);
  const unplaced = cases.length - pins.length;

  return (
    <div className="map-frame">
      <MapContainer
        {...(bounds
          ? { bounds, boundsOptions: { padding: [24, 56] as [number, number] } }
          : { center: [30.27, -97.74] as [number, number], zoom: 12 })}
        className="map"
        preferCanvas
        scrollWheelZoom={false}
        zoomSnap={0.25}
        zoomDelta={0.5}
      >
        <TileLayer
          attribution='Imagery <a href="https://www.usgs.gov/programs/national-geospatial-program/national-map">USGS The National Map</a>'
          url="https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}"
          maxNativeZoom={16}
          maxZoom={18}
        />
        {pins.map(({ c, at }) =>
          c.status === "needs_rescue" ? (
            <CircleMarker key={`ring-${c.case_id}`} center={at} radius={9} pathOptions={RING} />
          ) : null,
        )}
        {pins.map(({ c, at, on }) => (
          <CircleMarker key={c.case_id} center={at} pathOptions={DOT[c.status]} radius={3.5} eventHandlers={on}>
            <Tooltip direction="top" offset={[0, -4]}>
              <b>{displayName(c)}</b> · {STATUS_LABEL[c.status]}
            </Tooltip>
          </CircleMarker>
        ))}
        {selected && (
          <CircleMarker
            key={`selected-${selected.c.case_id}`}
            center={selected.at}
            radius={7}
            pathOptions={SELECTED[selected.c.status]}
            interactive={false}
          />
        )}
        {towns.map((t) => {
          const n = counts.get(t.name) ?? { missing: 0, rescue: 0 };
          return (
            <Marker
              key={t.name}
              position={t.at}
              icon={townLabel(t.name, n.missing, n.rescue)}
              interactive={false}
              keyboard={false}
            />
          );
        })}
      </MapContainer>
      <p className="map-note">
        Each point is one person, placed on their street, never at a house.
        {unplaced > 0 && ` ${unplaced} more ${unplaced === 1 ? "has" : "have"} no point: street or town unknown.`}
      </p>
    </div>
  );
}

export default memo(CaseMap);
