import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "leaflet/dist/leaflet.css";
import "./styles.css";
import App from "./App";
import { fixtureDataset, fixtureScoreboards } from "./fixtures";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App dataset={fixtureDataset} scoreboards={fixtureScoreboards} sampleScores />
  </StrictMode>,
);
