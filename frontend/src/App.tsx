import { Suspense, lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { MissionControlShell } from "./components/layout/MissionControlShell.tsx";
import { OverviewPage } from "./features/coordinator/OverviewPage.tsx";
import { InventoryPage } from "./features/inventory/InventoryPage.tsx";
import { AssignmentsPage } from "./features/assignments/AssignmentsPage.tsx";
import { RedistributionPage } from "./features/planner/RedistributionPage.tsx";
import { SheltersPage } from "./features/shelters/SheltersPage.tsx";
import { DemoEvidencePage } from "./features/demo/DemoEvidencePage.tsx";

// Strictly lazy-loaded so /app/* Mission Control never downloads Three.js / R3F / GSAP.
const LandingPage = lazy(() => import("./experience/LandingPage.tsx"));

function StoryLoadingFallback() {
  return (
    <div
      style={{
        minHeight: "100vh",
        display: "grid",
        placeItems: "center",
        background: "#07111F",
        color: "#F1F5F9",
        padding: 24,
        textAlign: "center",
      }}
    >
      <div>
        <p className="wr-eyebrow" style={{ color: "var(--wr-ice-cyan)" }}>
          WARMROUTE
        </p>
        <p style={{ marginTop: 8, color: "var(--wr-muted)" }}>
          Preparing miniature winter world...
        </p>
      </div>
    </div>
  );
}

export default function App() {
  return (
    <Routes>
      <Route
        path="/"
        element={
          <Suspense fallback={<StoryLoadingFallback />}>
            <LandingPage />
          </Suspense>
        }
      />

      <Route path="/app" element={<MissionControlShell />}>
        <Route index element={<OverviewPage />} />
        <Route path="inventory" element={<InventoryPage />} />
        <Route path="assignments" element={<AssignmentsPage />} />
        <Route path="redistribution" element={<RedistributionPage />} />
        <Route path="shelters" element={<SheltersPage />} />
        <Route path="demo" element={<DemoEvidencePage />} />
      </Route>

      {/* Legacy M2 route redirects into /app */}
      <Route path="/inventory" element={<Navigate to="/app/inventory" replace />} />
      <Route path="/assignments" element={<Navigate to="/app/assignments" replace />} />
      <Route path="/redistribution" element={<Navigate to="/app/redistribution" replace />} />
      <Route path="/shelters" element={<Navigate to="/app/shelters" replace />} />
      <Route path="*" element={<Navigate to="/app" replace />} />
    </Routes>
  );
}
