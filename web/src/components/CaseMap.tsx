import { CircleMarker, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import { displayName, locate } from "../data";
import type { Case, StreetEntry } from "../types";

interface Props {
  cases: Case[];
  streets: StreetEntry[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const STATUS_COLOR: Record<Case["status"], string> = {
  needs_rescue: "#ff7a59",
  missing: "#ffc799",
  pending_confirmation: "#9cc3ff",
  confirmed_safe: "#8a8577",
};

export default function CaseMap({ cases, streets, selectedId, onSelect }: Props) {
  const pins = cases.flatMap((c) => {
    const a = c.fields.address.value;
    const spot = a ? locate(a.street, a.town, streets) : null;
    return spot ? [{ c, spot }] : [];
  });
  const unplaced = cases.length - pins.length;
  const points: [number, number][] = (pins.length ? pins.map((p) => p.spot) : streets).map(
    (e) => [e.lat, e.lon],
  );
  const view = points.length
    ? { bounds: points, boundsOptions: { padding: [30, 30] as [number, number] } }
    : { center: [30.27, -97.74] as [number, number], zoom: 12 };

  return (
    <div className="map-frame">
      <MapContainer {...view} className="map" scrollWheelZoom={false}>
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        />
        {pins.map(({ c, spot }) => (
          <CircleMarker
            key={c.case_id}
            center={[spot.lat, spot.lon]}
            radius={c.case_id === selectedId ? 11 : 7}
            pathOptions={{
              color: STATUS_COLOR[c.status],
              fillColor: STATUS_COLOR[c.status],
              fillOpacity: c.case_id === selectedId ? 0.95 : 0.6,
              weight: c.case_id === selectedId ? 6 : 0,
              opacity: 0.25,
            }}
            eventHandlers={{ click: () => onSelect(c.case_id) }}
          >
            <Tooltip>{displayName(c)}</Tooltip>
          </CircleMarker>
        ))}
      </MapContainer>
      <p className="map-note">
        Pins are street-level, never a house.
        {unplaced > 0 && ` ${unplaced} ${unplaced === 1 ? "case has" : "cases have"} no pin because the street or town is unknown.`}
      </p>
    </div>
  );
}
