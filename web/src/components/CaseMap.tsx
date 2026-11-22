import { divIcon } from "leaflet";
import { MapContainer, Marker, TileLayer, Tooltip } from "react-leaflet";
import { displayName, locate } from "../data";
import type { Case, StreetEntry } from "../types";

interface Props {
  cases: Case[];
  streets: StreetEntry[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

// Each case is a point of light on a night map, sized and lit by urgency.
function lightIcon(status: Case["status"], selected: boolean) {
  const size = selected ? 84 : 60;
  return divIcon({
    className: `light light-${status}${selected ? " selected" : ""}`,
    html: "<span></span>",
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
    tooltipAnchor: [0, -size / 4],
  });
}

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
          <Marker
            key={c.case_id}
            position={[spot.lat, spot.lon]}
            icon={lightIcon(c.status, c.case_id === selectedId)}
            zIndexOffset={c.case_id === selectedId ? 1000 : 0}
            eventHandlers={{ click: () => onSelect(c.case_id) }}
          >
            <Tooltip direction="top">{displayName(c)}</Tooltip>
          </Marker>
        ))}
      </MapContainer>
      <p className="map-note">
        Pins are street-level, never a house.
        {unplaced > 0 && ` ${unplaced} ${unplaced === 1 ? "case has" : "cases have"} no pin because the street or town is unknown.`}
      </p>
    </div>
  );
}
