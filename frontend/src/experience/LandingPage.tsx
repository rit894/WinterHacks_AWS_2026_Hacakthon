import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  Eye,
  GitBranch,
  HeartHandshake,
  ShieldCheck,
  Snowflake,
  Sparkles,
  Truck,
} from "lucide-react";

import { ExperienceFallback } from "./fallback/ExperienceFallback.tsx";

const WinterWorldCanvas = lazy(() => import("./scenes/WinterWorldCanvas.tsx")
  .then(module => ({ default: module.WinterWorldCanvas }))
  .catch(() => ({ default: SceneUnavailable })));

function SceneUnavailable({ onWebGLError }: { onWebGLError: () => void }) {
  useEffect(onWebGLError, [onWebGLError]);
  return <></>;
}


interface StoryScene {
  readonly id: string;
  readonly number: string;
  readonly eyebrow: string;
  readonly title: string;
  readonly body: string;
  readonly align: "left" | "right" | "center";
  readonly badge?: string;
}

const SCENES: readonly StoryScene[] = [
  {
    id: "scene-1-cold",
    number: "01",
    eyebrow: "Scene 01 · The Cold",
    title: "Every blanket. Every mile. Every life matters.",
    body: "When temperatures drop, warm relief depends on coordination that holds steady under pressure. Scroll to follow one winter relief run — or enter Mission Control immediately.",
    align: "left",
  },
  {
    id: "scene-2-problem",
    number: "02",
    eyebrow: "Scene 02 · The Humanitarian Problem",
    title: "Donations, shelter needs, and routes must stay synchronized.",
    body: "Isolated shelters face shifting demand while supplies sit at collection depots. Without authoritative coordination, multiple volunteers claim the same stock and surplus disappears when plans change.",
    align: "right",
  },
  {
    id: "scene-3-depot",
    number: "03",
    eyebrow: "Scene 03 · The Collection Centre",
    title: "Donations become traceable whole bundles before anyone claims them.",
    body: "Coordinators register blankets and jackets with explicit quantities and server-owned versions. Every item is accounted for from the moment it enters the depot.",
    align: "left",
  },
  {
    id: "scene-4-journey",
    number: "04",
    eyebrow: "Scene 04 · The Journey",
    title: "Atomic whole-bundle claims move warmth onto the road.",
    body: "When two volunteers try to claim the same bundle at once, atomic database transactions let exactly one volunteer win and ask the other to refresh. Pickup marks the bundle as on the way.",
    align: "right",
    badge: "Illustrative scenario — not live data",
  },
  {
    id: "scene-5-change",
    number: "05",
    eyebrow: "Scene 05 · The Unexpected Change",
    title: "The plan changed. The blankets did not disappear.",
    body: "Illustrative example: 50 blankets are already in transit when Shelter A's target drops from 50 to 20. Static plans leave 30 blankets stranded. WarmRoute keeps all 50 conserved and flags the route for coordinator review.",
    align: "left",
    badge: "Illustrative scenario — 50 in transit · A: 50 → 20",
  },
  {
    id: "scene-6-intelligence",
    number: "06",
    eyebrow: "Scene 06 · Intelligence in Motion",
    title: "A recommendation is a preview. A human coordinator commits.",
    body: "The deterministic planner proposes splitting the load: Shelter A receives 20, Shelter B receives 30, with zero shortage and full freshness checks. Nothing commits until the coordinator reviews and approves.",
    align: "right",
    badge: "Preview — nothing changed yet · Illustrative A / 20, B / 30",
  },
  {
    id: "scene-7-warmth",
    number: "07",
    eyebrow: "Scene 07 · Warmth Delivered",
    title: "Every item accounted for. Every delivery confirmed.",
    body: "Shelter managers confirm partial or full deliveries against remaining stop quantities. Duplicate-protection keys ensure a dropped connection never counts blankets twice.",
    align: "left",
    badge: "Illustrative scenario — confirmed receipts unlock delivered state",
  },
  {
    id: "scene-8-mission",
    number: "08",
    eyebrow: "Scene 08 · Mission Control",
    title: "One shared mission. Three focused workspaces.",
    body: "Dedicated views for Coordinators, Volunteers, and Shelter Managers — backed by clear shared rules, safe retry checks, and live inventory only.",
    align: "center",
  },
];

function detectWebGLSupport(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl")),
    );
  } catch {
    return false;
  }
}

export default function LandingPage() {
  const containerRef = useRef<HTMLDivElement>(null);
  const [progress, setProgress] = useState(0);
  const [activeScene, setActiveScene] = useState(0);
  const [webglFailed, setWebglFailed] = useState(() => !detectWebGLSupport());
  const [preferStatic, setPreferStatic] = useState(() =>
    typeof window !== "undefined"
      ? window.matchMedia("(prefers-reduced-motion: reduce), (max-width: 640px)").matches
      : false,
  );

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const listener = (event: MediaQueryListEvent) => setPreferStatic(event.matches);
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, []);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let frame = 0;
    function update() {
      frame = 0;
      if (!el) return;
      const { top, height } = el.getBoundingClientRect();
      const fraction = Math.max(0, Math.min(1, -top / Math.max(1, height - window.innerHeight)));
      setProgress(fraction);
      setActiveScene(Math.min(SCENES.length - 1, Math.floor(fraction * SCENES.length)));
    }
    function schedule() {
      if (!frame) frame = window.requestAnimationFrame(update);
    }
    update();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
      window.cancelAnimationFrame(frame);
    };
  }, []);

  const useFallback = webglFailed || preferStatic;

  function scrollToScene(id: string) {
    document.getElementById(id)?.scrollIntoView({
      behavior: preferStatic ? "auto" : "smooth",
    });
  }

  return (
    <div ref={containerRef} className="wr-story-root">
      <Link className="skip-link" to="/app">
        Skip directly to Mission Control
      </Link>

      {/* Persistent 3D or Static 2D Diorama Backdrop */}
      <div className="wr-story-canvas-layer" aria-hidden="true">
        {useFallback ? (
          <ExperienceFallback
            progress={progress}
            reason={
              webglFailed
                ? "2D Winter Diorama active (WebGL unavailable)"
                : "2D Winter Diorama active (static mode)"
            }
          />
        ) : (
          <Suspense fallback={<div role="status">Loading winter scene...</div>}>
          <WinterWorldCanvas
            progress={progress}
            onWebGLError={() => setWebglFailed(true)}
          /></Suspense>
        )}
      </div>

      {/* Persistent Header with Immediate Skip CTA */}
      <header className="wr-story-header">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Snowflake size={22} style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
          <div>
            <strong style={{ fontFamily: "var(--font-display)", letterSpacing: "0.14em", fontSize: 15 }}>
              WARMROUTE
            </strong>
          </div>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button
            type="button"
            className="wr-btn wr-btn-ghost"
            style={{ minHeight: 38, fontSize: 12, padding: "0 12px" }}
            disabled={webglFailed} onClick={() => setPreferStatic((prev) => !prev)}
          >
            <Eye size={14} aria-hidden="true" />
            {webglFailed ? "2D mode" : useFallback ? "Enable 3D World" : "Static 2D Mode"}
          </button>

          <Link to="/app" className="wr-btn wr-btn-primary" style={{ minHeight: 40 }}>
            Skip to Mission Control
            <ArrowRight size={15} aria-hidden="true" />
          </Link>
        </div>
      </header>

      {/* Scene Progress Rail */}
      <nav className="wr-story-progress" aria-label="Story scenes">
        {SCENES.map((scene, idx) => (
          <button
            key={scene.id}
            type="button"
            className="wr-story-dot"
            aria-label={`Jump to ${scene.eyebrow}`}
            aria-current={activeScene === idx ? "step" : undefined}
            onClick={() => scrollToScene(scene.id)}
          />
        ))}
      </nav>

      {/* Eight Reversible Storyboard Scenes */}
      <main className="wr-story-scenes">
        {SCENES.map((scene, idx) => (
          <section
            key={scene.id}
            id={scene.id}
            className={`wr-scene ${
              scene.align === "right"
                ? "wr-scene-right"
                : scene.align === "center"
                  ? "wr-scene-center"
                  : ""
            }`}
          >
            <article className="wr-scene-card" style={scene.align === "center" ? { maxWidth: 820 } : undefined}>
              <p className="wr-eyebrow" style={{ color: "var(--wr-ice-cyan)" }}>
                {scene.eyebrow}
              </p>

              {scene.badge && (
                <div style={{ marginTop: 10 }}>
                  <span className="wr-pill wr-pill-warn">{scene.badge}</span>
                </div>
              )}

              {idx === 0 ? (
                <h1 style={{ margin: "12px 0", fontSize: "clamp(30px, 4.4vw, 46px)", lineHeight: 1.08 }}>
                  {scene.title}
                </h1>
              ) : (
                <h2 style={{ margin: "12px 0", fontSize: "clamp(24px, 3vw, 34px)", lineHeight: 1.15 }}>
                  {scene.title}
                </h2>
              )}

              <p style={{ margin: 0, fontSize: 15, lineHeight: 1.65, color: "#d4e0ec" }}>
                {scene.body}
              </p>

              {/* Scene 1 Immediate CTA */}
              {idx === 0 && (
                <div style={{ display: "flex", gap: 12, marginTop: 22, flexWrap: "wrap" }}>
                  <Link to="/app" className="wr-btn wr-btn-primary">
                    Enter Mission Control
                    <ArrowRight size={16} aria-hidden="true" />
                  </Link>
                  <button
                    type="button"
                    className="wr-btn wr-btn-secondary"
                    onClick={() => scrollToScene("scene-2-problem")}
                  >
                    Explore the winter journey
                  </button>
                </div>
              )}

              {/* Scene 6 Explicit Approval Illustration */}
              {idx === 5 && (
                <div
                  style={{
                    marginTop: 16,
                    padding: 14,
                    borderRadius: 10,
                    background: "rgba(20, 44, 70, 0.72)",
                    border: "1px solid rgba(105, 221, 245, 0.35)",
                    display: "grid",
                    gap: 6,
                    fontSize: 13,
                  }}
                >
                  <div style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--wr-warm-amber)", fontWeight: 700 }}>
                    <Sparkles size={15} aria-hidden="true" />
                    Illustrative Split Proposal (Preview Only)
                  </div>
                  <div className="mono" style={{ color: "#e2edf8" }}>
                    Shelter A: 20 blankets · Shelter B: 30 blankets · Shortage: 0
                  </div>
                </div>
              )}

              {/* Scene 8 Three-Workspace Entry */}
              {idx === 7 && (
                <div style={{ display: "grid", gap: 18, marginTop: 22 }}>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(200px, 1fr))", gap: 12, textAlign: "left" }}>
                    <div className="wr-panel" style={{ padding: 14 }}>
                      <GitBranch size={18} style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
                      <h3 style={{ margin: "8px 0 4px", fontSize: 15 }}>Coordinator</h3>
                      <p style={{ margin: 0, fontSize: 12, color: "var(--wr-muted)" }}>
                        Full board conservation, donation bundles, and redistribution approvals.
                      </p>
                    </div>
                    <div className="wr-panel" style={{ padding: 14 }}>
                      <Truck size={18} style={{ color: "var(--wr-success)" }} aria-hidden="true" />
                      <h3 style={{ margin: "8px 0 4px", fontSize: 15 }}>Volunteer</h3>
                      <p style={{ margin: 0, fontSize: 12, color: "var(--wr-muted)" }}>
                        Whole-bundle claims, race-safe reservation, pickup, and route updates.
                      </p>
                    </div>
                    <div className="wr-panel" style={{ padding: 14 }}>
                      <HeartHandshake size={18} style={{ color: "var(--wr-warm-amber)" }} aria-hidden="true" />
                      <h3 style={{ margin: "8px 0 4px", fontSize: 15 }}>Shelter Manager</h3>
                      <p style={{ margin: 0, fontSize: 12, color: "var(--wr-muted)" }}>
                        Demand targets, incoming stops, and idempotent delivery receipts.
                      </p>
                    </div>
                  </div>

                  <div style={{ display: "flex", justifyContent: "center", gap: 12, flexWrap: "wrap" }}>
                    <Link to="/app" className="wr-btn wr-btn-primary">
                      <ShieldCheck size={16} aria-hidden="true" />
                      Open Mission Control
                      <ArrowRight size={16} aria-hidden="true" />
                    </Link>
                    <Link to="/app/demo" className="wr-btn wr-btn-secondary">
                      Open AWS Demo Evidence
                    </Link>
                  </div>
                </div>
              )}
            </article>
          </section>
        ))}
      </main>
    </div>
  );
}
