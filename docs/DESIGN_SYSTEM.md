# WarmRoute Design System — Draft 0.1

**Status:** M1 proposal for approval · 2026-12-19  
**Owner:** MNSS · **Branch target:** `mnss`

This system is shared across the cinematic landing page and Mission Control. The landing page can use atmospheric depth and warm/cold transitions; operational controls must use solid surfaces, readable typography and clear statuses.

## 1. Brand foundation

- **Name:** WARMROUTE
- **Tagline:** Every blanket. Every mile. Every life matters.
- **Core idea:** From Frost to Warmth.
- **Personality:** human, dependable, calm under pressure, clear and quietly optimistic.

## 2. Colour tokens

The five primary colours below come from the supplied master brief. Semantic tokens are proposed additions and must be contrast-checked in implementation.

| Token | Value | Use |
|---|---|---|
| `--wr-midnight` | `#07111F` | App background, deepest sky / header. |
| `--wr-glacier` | `#142C46` | Secondary surfaces, navigation, elevated dark panels. |
| `--wr-ice-cyan` | `#69DDF5` | Interactive accent, route line, focus accent where contrast permits. |
| `--wr-warm-amber` | `#FFAD55` | Human warmth, selected CTA, warning / attention accent. |
| `--wr-snow` | `#F1F5F9` | Main light text / light surface. |
| `--wr-success` | `#35C58B` | Proposed success state; validate contrast with text. |
| `--wr-warning` | `#FFAD55` | Warning state; pair with dark text / icon and a label. |
| `--wr-error` | `#F06B72` | Proposed error state; validate contrast and avoid colour-only signalling. |
| `--wr-muted` | `#9AAABD` | Secondary text on dark surfaces; validate contrast at actual font size. |
| `--wr-line` | `#2A4058` | Borders / separators on dark surfaces. |

### Surface hierarchy

- `--surface-app`: midnight.
- `--surface-navigation`: glacier.
- `--surface-panel`: glacier lifted with a subtle border; avoid translucent glass behind dense data.
- `--surface-panel-hover`: slightly lighter glacier / neutral overlay.
- `--surface-light`: snow for high-contrast forms or documents when a light context is useful.

Do not use cyan or amber as small body text on a light surface until contrast is verified. Status must always include text or an icon plus a label; colour alone is insufficient.

## 3. Typography

| Role | Family | Treatment |
|---|---|---|
| Display / hero | Space Grotesk | Bold, tight line-height; large only on landing story. |
| Application / body | Inter | Neutral, highly readable; normal weight for forms and tables. |
| Metrics / IDs / timestamps | IBM Plex Mono | Tabular figures; use for IDs, quantities, versions and timestamps. |

Fallback stack: `system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif`.  
Do not rely on font loading before navigation or controls become usable.

## 4. Spacing, sizing and shape

Use a 4 px base scale:

`4, 8, 12, 16, 24, 32, 40, 48, 64, 80`

- Main desktop content max width: 1440 px; use fluid gutters rather than fixed page widths.
- Desktop sidebar: approximately 240 px; compact variant approximately 72 px only if labels remain accessible.
- Main content: 12-column grid at wide desktop; collapse progressively.
- Card / panel radius: 10–12 px; form fields and buttons: 8 px; pills reserved for compact statuses.
- Borders: 1 px neutral line; shadows soft and sparse.
- Buttons: 44 px minimum height; mobile touch targets should be comfortably larger where possible.
- Tables: readable row height, sticky header where useful, and a stacked semantic alternative on narrow screens.

Avoid excessive rounded cards, decorative glass, dense neon and emoji-based navigation.

## 5. Components and states

### Shared components

- `AppShell`, `SidebarNav`, `MobileNav`, `TopStatusBar`
- `PageHeader`, `SectionHeader`, `MetricTile`
- `StatusBadge`, `AlertBanner`, `InlineNotice`, `EmptyState`, `ErrorState`, `LoadingSkeleton`
- `DataTable`, `ResponsiveRecordList`, `FilterBar`
- `ConfirmDialog`, `SideDrawer`, `BottomSheet`
- `PrimaryButton`, `SecondaryButton`, `DestructiveButton`, `IconButton`

### WarmRoute-specific components

- `InventoryMetric`: Available / Reserved / In transit / Delivered, backed by the current board response.
- `BundleCard`: item, whole bundle quantity, collection point, current version and claim eligibility.
- `AssignmentCard`: status, volunteer scope, bundle, stops and review warning.
- `NeedsReviewBanner`: explicit warning; disables actions blocked by backend state.
- `RouteProposalPanel`: before / after allocation, explanation, shortage, freshness and preview label.
- `ReceiptForm`: outstanding quantity, received amount, partial / full state and confirmation.
- `ConnectionState`: local / deployed, connected / disconnected, last refresh.

### Interaction rules

- Every mutation button has pending, success, validation error, conflict and unknown-outcome states.
- Disable duplicate clicks while a mutation is pending.
- A successful write invalidates / refreshes relevant board data; do not optimistically transfer inventory.
- Unknown outcome must preserve the original idempotency key and exact request body for retry.
- Use server-returned IDs and versions; do not invent identifiers in operational views.

## 6. Motion principles

| Motion | Default | Reduced-motion alternative |
|---|---|---|
| Landing camera | Slow, scroll-linked, reversible | Static framed illustration / direct section changes. |
| Snow | Sparse ambient motion | Static snow layer or none. |
| Vehicle | Short camera-follow segment | Static route diagram and position marker. |
| Network transition | Lines draw / nodes illuminate | Immediate final diagram with a brief fade. |
| Dashboard feedback | 120–180 ms opacity / colour transition | Immediate state update; no scale / slide requirement. |
| Success confirmation | Short check / highlight after server response | Static success icon and text. |

Use GSAP / ScrollTrigger for the story timeline only. Use CSS or one lightweight motion system for normal controls. No scroll traps, forced completion, large parallax on all content, or animated status without confirmed data.

## 7. Accessibility

- Semantic HTML and a logical heading structure.
- Full keyboard navigation, visible focus and correct focus management for drawers / dialogs.
- Labels and accessible names for icon-only controls.
- Live announcements for meaningful async state changes (conflict, route review, receipt success, failed request).
- Colour is never the only status carrier.
- Respect `prefers-reduced-motion`; keep all actions available without the 3D scene.
- Provide a non-canvas text alternative for the journey / route illustration.
- Validate contrast for normal text, large text, controls, focus rings and status labels during M2 / M8.

## 8. Responsive breakpoints and test widths

Test at: **360, 390, 768, 1024, 1440 and 1920 px**.

- `<= 767`: single column, compact navigation, stacked records, full-width primary actions.
- `768–1023`: compact rail / drawer navigation; cards use two columns only where the content remains readable.
- `1024–1439`: desktop sidebar and main workspace; right drawer may overlay rather than squeeze content.
- `>= 1440`: full dashboard grid with a contextual drawer and generous data-table width.

Breakpoints are implementation starting points, not a substitute for testing real content.

## 9. Performance and fallback principles

- Lazy-load 3D assets and scene code; application shell and route navigation load first.
- Use instancing, LOD, compressed textures, adaptive DPR and on-demand rendering when the environment is idle.
- Dispose geometries, materials, textures and listeners on scene lifecycle changes.
- Pause rendering when the canvas is hidden or the user is in Mission Control.
- Offer an attractive 2D fallback for unsupported WebGL and reduced motion.
- Measure performance on representative devices; targets from the brief are targets, not achieved results.

## 10. Licensing and governance

- Verify each model, texture, sound, HDRI and font license individually.
- Record source URL, creator, license, download / version date, modifications and intended usage in `docs/ASSET_LICENSES.md`.
- Do not download or embed proprietary website assets or copy reference-site code.
- Do not change the API contract in this design phase. Rith's current `openapi.yaml` is the frontend reference until the team agrees to a versioned change.
