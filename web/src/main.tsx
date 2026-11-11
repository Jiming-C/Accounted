import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "leaflet/dist/leaflet.css";
import "./styles.css";
import App from "./App";
import { fixtureDataset } from "./fixtures";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App dataset={fixtureDataset} />
  </StrictMode>,
);
