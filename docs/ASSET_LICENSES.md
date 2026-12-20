# WarmRoute Frontend Asset & Font Licenses

All assets used on `mnss` are either original procedural geometry/SVG created in this repository or permissively licensed open-source packages installed via npm. No proprietary website assets or third-party paid 3D models are embedded.

| Asset / Package | Creator / Source | License | Version / Date | Usage |
|---|---|---|---|---|
| Miniature winter 3D scene (`WinterWorldCanvas.tsx`) | Original procedural Three.js geometry (MNSS) | Repository license | 2026-12-20 | Landing page alpine mountains, instanced trees/snow, depot, curved road, vehicle, shelters, network |
| 2D fallback winter diorama (`ExperienceFallback.tsx`) | Original inline SVG (MNSS) | Repository license | 2026-12-20 | WebGL unsupported and `prefers-reduced-motion` fallback |
| M1 concept moodboard (`assets/warmroute-m1-moodboard-triptych.png`) | Original AI-generated concept exploration (M1) | Concept-only (not shipped in `frontend/dist`) | 2026-12-19 | Design research reference only |
| Space Grotesk (`@fontsource/space-grotesk`) | Florian Karsten / Fontsource | SIL Open Font License 1.1 (OFL-1.1) | `^5.1.1` | Locally bundled display headings |
| Inter (`@fontsource/inter`) | Rasmus Andersson / Fontsource | SIL Open Font License 1.1 (OFL-1.1) | `^5.1.1` | Locally bundled UI body typography |
| IBM Plex Mono (`@fontsource/ibm-plex-mono`) | IBM / Fontsource | SIL Open Font License 1.1 (OFL-1.1) | `^5.1.1` | Locally bundled tabular metrics, IDs, versions, timestamps |
| Icons (`lucide-react`) | Lucide Contributors | ISC License | `^0.468.0` | Operational UI & navigation icons |
| Three.js / React Three Fiber / Drei | mrdoob / Poimandres | MIT License | `three@^0.170.0`, `@react-three/fiber@^8.17.10`, `@react-three/drei@^9.117.3` | Lazy-loaded 3D winter landing experience |
| GSAP + ScrollTrigger (`gsap`) | GreenSock | Standard "No Charge" GSAP License (public non-commercial/hackathon use; verify commercial licensing if ever sold) | `^3.12.7` | Landing page scroll progress binding |
| Recharts (`recharts`) | Recharts Group | MIT License | `^2.15.0` | Live snapshot inventory & shelter demand bar charts |
