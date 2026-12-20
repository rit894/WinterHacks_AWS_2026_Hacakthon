# WarmRoute — MNSS Design Research (M1)

**Project:** Winter Hacks 2026 · WarmRoute / Blanket Run  
**Owner:** MNSS / Manasa  
**Working branch:** `mnss`  
**Phase:** M1 — Design research  
**Status:** Proposal prepared for review; implementation not started  
**Date:** 2026-12-19

> Every blanket. Every mile. Every life matters.

## 1. Design objective

WarmRoute should feel like one connected experience with two deliberately different modes:

1. **The story:** an atmospheric, cinematic winter landscape that makes the humanitarian problem understandable and emotionally legible.
2. **The operation:** a dependable, data-driven control centre where each role can act quickly and understand what is committed, in transit, under review, or delivered.

The landing page can be expressive. Mission Control must be clear first. The operational experience must remain usable when WebGL, animation, external assets, maps, or optional data sources fail.

## 2. Reference research and adaptation

These are technique references, not assets or templates to copy.

| Reference | Observed pattern | WarmRoute adaptation | Do not copy |
|---|---|---|---|
| [Bruno Simon](https://bruno-simon.com/) | A continuous Three.js world with spatial discovery, camera interaction, and explicit quality / control options. Its live page documents keyboard, touch, tablet and gamepad controls. | Build one coherent winter environment and use camera movement to connect collection, travel and shelter scenes. Keep navigation and mission entry obvious. | Do not make the user drive a vehicle to access the application. No hidden tasks, game controls or essential content locked behind exploration. |
| [Lusion](https://lusion.co/) | A studio-led approach to visual storytelling that combines motion, 3D, design and development into a consistent art direction. | Use a designed visual language across the world: shared lighting, materials, camera grammar, typography and transitions. | Avoid visual effects that compete with the purpose or require heavy assets for every scene. |
| [Apple](https://www.apple.com/iphone/) | Strong headline hierarchy, clear calls to action, product-focused visual pacing and repeated section structure. | Use concise story copy, one message per scene, deliberate visual breathing room and a clear route into Mission Control. | Do not turn the operational dashboard into a marketing page. |
| [Active Theory](https://activetheory.net/) | Listed in the supplied brief as a reference for immersive transitions and interactive experiences. The current page was not text-inspectable in this review. | Keep it as an inspiration reference for transitions; inspect supplied animation examples before selecting specific techniques. | Do not claim a specific implementation technique from a page that could not be inspected. |
| [GSAP ScrollTrigger](https://gsap.com/docs/v3/Plugins/ScrollTrigger/) | Scroll-linked timelines, scrub, pinning, callbacks and responsive setups; the documentation explains that triggers can be tied to scroll progress without requiring scroll-jacking. | Use labelled timeline segments and reversible scroll progress. Limit pinning to a short, carefully tested story sequence. | Avoid forced scroll completion, nested scrollers and long pinned sections that block the user from entering the application. |
| [React Three Fiber performance](https://r3f.docs.pmnd.rs/advanced/scaling-performance) | Documents on-demand rendering, instancing, level of detail and adaptive quality. | Render only while the scene changes, instance repeated snow / trees, and reduce pixel ratio, particles and effects on weaker devices. | Do not keep a full-frame render loop running behind a static dashboard. |
| [Three.js resource cleanup](https://threejs.org/manual/pages/how-to-dispose-of-objects.html) | Geometry, material and texture resources require explicit disposal when no longer used. | Define clear asset ownership and cleanup for scene exit, route changes and fallback activation. | Do not accumulate scene resources across repeated entry / exit. |
| [MDN reduced motion](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/At-rules/%40media/prefers-reduced-motion) | `prefers-reduced-motion` is a widely supported preference for reducing or replacing non-essential motion. | Provide a reduced-motion path with static illustrated panels and short fades; never make story completion mandatory. | Do not rely on animation to communicate status or a required action. |

## 3. Three visual interpretations

### Direction A — Cinematic Alpine Realism

**Mood:** documentary winter film; distant mountain scale, atmospheric fog, realistic snow, road reflections, warm shelter windows and a vehicle travelling through the valley.

- **Strengths:** strongest cinematic impact; immediately communicates cold, distance and urgency.
- **Risks:** realistic assets and lighting can become expensive to produce and optimize; heavy environments are harder to adapt for lower-end phones.
- **Implementation complexity:** Very High.
- **Mobile risk:** High unless the scene is aggressively simplified and has a static fallback.
- **Best use:** a short hero / opening shot, not the entire multi-scene world.

### Direction B — Miniature Winter World (recommended)

**Mood:** a carefully art-directed, handcrafted snow diorama. Sculptural mountain layers, miniature pine trees, a small collection depot, a winding road, a van, and shelters with amber-lit windows. The world feels tangible and human rather than toy-like.

- **Strengths:** distinctive and ownable; closely matches the supplied original conceptual illustration; shared miniature assets can be reused across all eight scenes; the same road and nodes can transform into the route network.
- **Risks:** needs strong art direction to avoid looking childish; material, scale and lighting consistency must be controlled.
- **Implementation complexity:** High.
- **Mobile risk:** Medium; geometry can be deliberately simple and repeated elements instanced.
- **Best use:** the main WarmRoute visual identity and continuous landing-page environment.

### Direction C — Abstract Holographic Relief Network

**Mood:** midnight-blue terrain, cyan connection lines, data nodes, amber shelter markers, contour surfaces and a moving logistics path.

- **Strengths:** naturally communicates connectivity, demand and redistribution; relatively light asset requirements; transitions cleanly into analytical Mission Control.
- **Risks:** can feel generic or overly technical; weaker emotional connection to blankets, people and shelters.
- **Implementation complexity:** Medium–High.
- **Mobile risk:** Low–Medium if effects are restrained.
- **Best use:** the final intelligence / network scene and subtle dashboard visualizations, rather than the whole landing page.

### Recommended hybrid

Use **Direction B as the primary world**, borrow the cinematic lighting and atmospheric depth of A, and let the landscape gradually reveal the network language of C in Scene 6. Keep the operational application flat, crisp and data-first.

The generated triptych in `assets/warmroute-m1-moodboard-triptych.png` is an original concept moodboard for comparing these three visual directions. It is not a final UI screenshot, 3D asset, or implementation proof.

## 4. Eight-scene landing storyboard

A single imaginary valley carries the story. Scroll progress moves the camera and changes the environment; scrolling backwards reverses the transitions. All example numbers are visibly marked **Illustrative scenario — not live data**.

| Scene | Visual composition | Story copy / message | Motion and transition | Data truth rule |
|---|---|---|---|---|
| 1. The Cold | Wide diorama: layered snowy mountains, dark blue sky, distant village, slow snowfall; WarmRoute wordmark in foreground. | **Every blanket. Every mile. Every life matters.** CTA: **Enter Mission Control**. | Slow camera drift; soft snow; title enters with restrained opacity / position movement. | No statistics. CTA must be usable immediately and with keyboard. |
| 2. The Humanitarian Problem | Camera moves closer to separated shelters; empty storage areas and different demand markers. | Donations, shelter needs and delivery routes must stay coordinated—even when needs change. | One shelter's amber need marker grows while available supply remains elsewhere. | Do not invent shortage totals, locations or impact metrics. Keep this as qualitative storytelling. |
| 3. The Collection Centre | Warm-lit depot, blankets and jackets stacked into clearly separated bundles, collection-point sign and van. | Donations become traceable bundles before anyone claims them. | Bundles appear / load into the vehicle; warm light blooms inside the depot. | Props are illustrative only; do not imply actual stock counts. |
| 4. The Journey | A curving road winds between trees and shelters. The van travels along a clear route through the valley. | A claim reserves a whole bundle; pickup moves it onto the road. | Camera follows the van briefly; route line traces the same road. Scroll remains reversible. | No GPS or real road-distance claim. Route is an illustration unless approved coordinates / routing are later supplied. |
| 5. The Unexpected Change | A destination's demand marker visibly changes while the van remains on the road. | **The plan changed. The blankets did not disappear.** Show the example: 50 in transit; Shelter A target changes from 50 to 20; 30 need another destination. | A's allocation visually separates into 20 retained and 30 awaiting a new destination. | Prominently label all values **Illustrative scenario**. Do not animate these values as observed API evidence. |
| 6. Intelligence in Motion | The diorama road and shelter lights become a clean network of nodes and connected paths. A proposed split appears: A / 20, B / 30. | A recommendation is a preview. A coordinator reviews and approves before the backend commits a new route. | Route branches form; proposal panel enters; approval is represented as a separate human action, not an automatic animation. | Label **Preview — nothing changed yet**. Never show a proposal as committed. |
| 7. Warmth Delivered | Amber lighting spreads to the destination shelters; the vehicle reaches a lit shelter; packages are received. | **Every item accounted for. Every delivery confirmed.** | Cold blue transitions to warm amber after a delivery is represented as confirmed. | Landing illustration only. In the app, warm / delivered states appear only after confirmed API responses and receipts. |
| 8. Mission Control | The network resolves into a restrained interface frame showing coordinator, volunteer and shelter-manager workspaces. | **One shared mission. Three focused workspaces.** CTA: **Open Mission Control**. | Camera settles; 3D world fades behind a solid application shell. | Role previews are illustrative, not live. Actual dashboards fetch role-scoped `/board` data. |

### Narrative controls

- Keep a persistent **Skip to Mission Control** link visible during the story.
- Use natural document scrolling; do not trap the wheel or force the user through every scene.
- Keep the primary CTA available in Scene 1 and Scene 8.
- Keyboard focus must never enter a hidden / off-screen scene.
- On reduced motion or unsupported WebGL, render a polished static / lightly animated sequence with the same copy and CTAs.

## 5. Mission Control information architecture

### Shared application shell

- **Desktop:** fixed left navigation, top identity / connection strip, scrollable main workspace, contextual right drawer when reviewing a selected item or assignment.
- **Mobile:** compact top bar, role-aware bottom navigation or a simple menu, stacked sections, full-width primary actions and accessible sheets for detail / confirmation.
- The application shell is independent of the 3D canvas. Navigating to `/app` must not load the full cinematic bundle.
- Shared top status: current role, local / deployed indicator, connection state, last refreshed time, refresh action.
- Explicit UI states: loading, empty, error, retry, stale, conflict, confirmation and unknown mutation outcome.

### Desktop coordinator wireframe (1440 px intent)

```text
┌──────────────────┬──────────────────────────────────────────────────────────────┐
│ WARMROUTE        │ Mission Control         LOCAL DEMO   Connected   Updated 10s │
│                  ├──────────────────────────────────────────────────────────────┤
│ Overview         │ Overview                                                    │
│ Inventory        │ [Available] [Reserved] [In transit] [Delivered]              │
│ Donations        │                                                              │
│ Assignments      │ ┌──────────────────────────────┐ ┌────────────────────────┐ │
│ Redistribution   │ │ Relief network / route view │ │ Needs review            │ │
│ Shelters         │ │ points + current assignments│ │ Assignment / changed need│ │
│ Analytics        │ └──────────────────────────────┘ │ [Open review]           │ │
│                  │                                  └────────────────────────┘ │
│ Demo evidence    │ Inventory & bundles  |  Active assignments  |  Shelter needs │
│                  │ Search / filters / semantic tables with status and versions  │
└──────────────────┴──────────────────────────────────────────────────────────────┘
```

**Coordinator priorities:** authoritative inventory totals, donation registration, shelter demand and over-allocation visibility, assignments, and a high-salience review queue. The redistribution drawer must show original allocation, changed need, outstanding load, proposed allocation, explanation, exact shortage, freshness and explicit approval.

### Volunteer mobile wireframe (390 px intent)

```text
┌──────────────────────────────────┐
│ WARMROUTE             Volunteer  │
│ Connected · Refreshed just now   │
├──────────────────────────────────┤
│ Your mission                     │
│ [Available bundle: B1]            │
│ 50 blankets · Collection point C1│
│ Suggested destination: Shelter A │
│ [Claim entire bundle]             │
├──────────────────────────────────┤
│ Your assignments                 │
│ Assignment #… · RESERVED         │
│ Shelter A · 50 blankets           │
│ [View details] [Pick up]          │
│                                  │
│ If needsReview=true:              │
│ ROUTE UNDER REVIEW                │
│ Pickup is temporarily unavailable│
├──────────────────────────────────┤
│ Home       Bundles      Activity │
└──────────────────────────────────┘
```

**Volunteer rules:** show available whole bundles and eligible requests; claim once; disable duplicate clicks while pending; on a 409 show conflict, refresh availability and offer alternatives. Show only the volunteer's own assignments. If `needsReview === true`, show **Route under review** and disable pickup / disallowed actions until the committed route is refreshed.

### Shelter-manager mobile wireframe (390 px intent)

```text
┌──────────────────────────────────┐
│ WARMROUTE        Shelter manager │
│ Shelter A · Connected            │
├──────────────────────────────────┤
│ Your shelter                     │
│ Blanket request                  │
│ Target 20 · Allocated 20         │
│ Delivered 0 · Remaining 20       │
│ Urgency: High                    │
│ [Update need]                    │
├──────────────────────────────────┤
│ Incoming deliveries              │
│ Assignment #… · Shelter A        │
│ Item: Blanket                    │
│ Outstanding: 20                  │
│ [Confirm receipt]                │
├──────────────────────────────────┤
│ Recent confirmations             │
│ Receipt #… · 10 blankets         │
│ Confirmed                         │
├──────────────────────────────────┤
│ Requests       Incoming     More │
└──────────────────────────────────┘
```

**Shelter-manager rules:** only own requests / own shelter stops are displayed; show the item, outstanding quantity and receipt amount; support valid partial receipts; prevent receiving more than outstanding; preserve the receipt confirmation even if a completed assignment disappears from the active board.

### Mobile coordinator wireframe (390 px intent)

```text
┌──────────────────────────────────┐
│ WARMROUTE           Coordinator  │
│ LOCAL DEMO · Connected           │
├──────────────────────────────────┤
│ Inventory                        │
│ Available  Reserved  In transit  │
│ Delivered                        │
├──────────────────────────────────┤
│ Needs attention                  │
│ Route under review               │
│ A target changed · 50 in transit │
│ [Review proposal]                │
├──────────────────────────────────┤
│ Active assignments               │
│ Status · volunteer · bundle      │
│ [Open assignment]                │
├──────────────────────────────────┤
│ Overview  Inventory  Review More │
└──────────────────────────────────┘
```

## 6. Interaction and status language

| State | Visual treatment | Required wording / behaviour |
|---|---|---|
| Available | Neutral / cyan accent | Available stock; show current bundle and version. |
| Reserved | Blue / outlined | Reserved; do not count as available. |
| In transit | Cyan route marker | In transit; count only outstanding quantity in inventory totals. |
| Delivered | Semantic success | Delivered only after a confirmed receipt / backend state. |
| Needs review | Amber warning banner | **Route under review**; no pickup / receive action where backend blocks it. |
| Proposal READY | Outlined preview panel | **Preview — nothing changed yet**; Approve only if READY and exact `requestBody` exists. |
| Insufficient capacity | Warning / error explanation | Show exact shortage; no Approve action. |
| Limit exceeded | Warning | Explain planner limit reasons; do not mislabel as a shortage. |
| Stale snapshot / 409 | Warning + refresh affordance | Refresh and recompute; require a renewed review if the intent changed. |
| Unknown outcome / 503 | Persistent neutral warning | Preserve the original identity, exact payload and idempotency key; retry the same intent only. |

## 7. Technical implementation direction (for later approved phases)

- React + Vite + strict TypeScript; preserve the existing lockfile / architecture once M2 inspection begins.
- React Router for routes; TanStack Query for server state and cache isolation; central typed API client based on Rith's `openapi.yaml`.
- React Three Fiber + Drei for the scene; GSAP / ScrollTrigger for cinematic scroll progression; CSS or Motion for ordinary UI transitions.
- Keep animation state separate from server data. No optimistic inventory transfers.
- Lazy-load the cinematic experience and route-split the main app so the dashboard does not load the large 3D bundle.
- One persistent WebGL canvas where practical; pause or render on demand when idle; use instancing for repeated trees / snow, adaptive quality, LOD, compressed textures and explicit resource cleanup.
- WebGL failure, missing models, low-power devices and reduced motion must fall back to usable 2D illustrations and normal HTML content.
- No real shelter coordinates, map routes, live weather or GPS tracking until approved sources and supported fields exist. Fictional / abstract geography must be labelled.

## 8. Asset and licensing plan

| Asset | Preferred approach | Guardrail |
|---|---|---|
| Mountains, road, terrain | Procedural low-poly geometry / layered shapes | Keep silhouette and camera composition consistent across scenes. |
| Depot, shelters, van, bundles | Original low-poly GLB / glTF models or simple procedural meshes | Reuse assets; optimize geometry and textures. |
| Trees and snow | Instanced geometry / particle system with density tiers | Reduce count on mobile; do not let particles obscure text. |
| Route lines and network nodes | Procedural curves, simple emissive materials and HTML labels | Abstract unless approved coordinate data exists. |
| Textures / HDRI / models | Original, Poly Haven, or explicitly licensed sources | Record creator, source URL, license, modifications and usage in `docs/ASSET_LICENSES.md`. Verify every downloaded asset individually. |
| Fonts | Space Grotesk, Inter, IBM Plex Mono if licensing / hosting is verified | Prefer locally hosted files with recorded source and license; maintain robust system fallbacks. |
| Moodboard | AI-generated concept exploration supplied with this M1 package | Concept-only; not an actual screenshot or an asset sourced from the reference websites. |

## 9. Risks and mitigations

| Risk | Mitigation |
|---|---|
| 3D story delays functional dashboard | Build the app shell and core routes first in M2 / M3; landing scene is a separate lazy-loaded route. |
| Mobile GPU / battery cost | Low particle count, lower DPR, fewer shadow casters, LOD, on-demand rendering and static fallback. |
| Motion discomfort | `prefers-reduced-motion` mode; no forced camera travel; direct skip CTA. |
| Visual polish implies false operational state | Keep illustrative story data separate from API data; show preview / committed labels explicitly. |
| Planner transport unresolved | Do not wire a browser subprocess or invent an endpoint. Wait for Rith / Vamsi agreement. |
| API contract changes | Treat Rith's current `openapi.yaml` as reference; record discrepancies and request a team decision rather than editing it independently. |
| Role/cache leakage | Clear or isolate TanStack Query cache on role change and refetch the scoped board; server authorization remains authoritative. |
| Missing / fictional map coordinates | Use an abstract network or labelled fictional map; no real shelter locations without an approved source. |

## 10. M1 review gate

**Recommended direction:** Direction B — Miniature Winter World, with cinematic lighting from A and the network transition from C.

Please approve or revise these design choices before M2:

- [ ] Approve Direction B as the primary art direction.
- [ ] Approve the eight-scene narrative and the immediate Mission Control entry / skip link.
- [ ] Approve the split: cinematic landing experience, clean operational app.
- [ ] Confirm any additional animation references from Rith when available.
- [ ] Confirm with Rith and Vamsi the planner transport and safe branch synchronization method before M4 integration.

**M1 status:** design proposal prepared. No application code, API integration, planner integration, branch synchronization, push, deployment or AWS resource changes have been made.
