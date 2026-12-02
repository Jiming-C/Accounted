import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource/jetbrains-mono/latin-400.css";
import "leaflet/dist/leaflet.css";
import "./styles.css";
import App from "./App";
import { fixtureDataset, fixtureScoreboards } from "./fixtures";
import { loadRealData } from "./realData";

const root = createRoot(document.getElementById("root")!);
const real = new URLSearchParams(window.location.search).get("data");

if (real) {
  root.render(<p className="boot">Loading {real}…</p>);
  loadRealData(real).then(
    ({ dataset, scoreboards }) =>
      root.render(
        <StrictMode>
          <App
            dataset={dataset}
            scoreboards={scoreboards.length ? scoreboards : fixtureScoreboards}
            sampleScores={scoreboards.length === 0}
          />
        </StrictMode>,
      ),
    (err: Error) =>
      root.render(
        <p className="boot">
          {err.message} Run <code>node web/scripts/real-data.mjs {real}</code> after the matcher, then reload.
        </p>,
      ),
  );
} else {
  root.render(
    <StrictMode>
      <App dataset={fixtureDataset} scoreboards={fixtureScoreboards} sampleScores />
    </StrictMode>,
  );
}
