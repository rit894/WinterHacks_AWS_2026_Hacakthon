# WarmRoute | Winter Hacks 2026

Two volunteers see the same 50 donated blankets. Both try to claim them. By the time the winning volunteer collects the bundle, the shelter needs only 20. How do we redirect 30 blankets without promising the same stock twice?

WarmRoute follows donations from campus collection to shelter receipt. A conditional DynamoDB transaction gives one volunteer the reservation. A reduction in demand flags the route for review while the entire load stays accounted for. Our planner ranks eligible requests and proposes a split that respects remaining capacity and previous deliveries. The coordinator sees the quantities, checks the latest board and approves the change. Each shelter manager confirms only their own stop.

In our two-session run, one claim returned HTTP 200 and the other returned 409. Shelter A received 20 and B received 30. Replaying the final receipt returned the original result. All 50 blankets were delivered exactly once. This could help volunteer teams prevent duplicate trips and direct scarce winter supplies where they are still needed. Field impact remains unmeasured.

**AWS use.** AWS SAM CLI builds our Python 3.12 Lambda package and validates the infrastructure template. The local HTTP adapter invokes the handler with simulated identities. The AWS SDK for Python runs conditional transactions against DynamoDB Local. The project runs locally. Cloud deployment, real Cognito login and AWS isolation remain unverified. The next steps are field testing and extending version checks for destinations removed from a plan.

**Team.** Rith (V. Nagarithwik) built the backend and integrated the system. Manasa built the React dashboard. RVVK built the allocation and redistribution planner.

**AI assistance.** OpenAI Codex and Antigravity with Gemini assisted with code, testing, review and documentation. ChatGPT assisted with planning and review.

**Third-party credits.** Python, Java, AWS SAM CLI, boto3, DynamoDB Local, React, Vite, TypeScript, TanStack Query, Tailwind CSS, Three.js, GSAP, Recharts, Lucide, Fontsource, pytest, Vitest, Playwright and axe. See [asset attribution](ASSET_LICENSES.md), [Python dependencies](../backend/requirements.txt) and [frontend lockfile](../frontend/package-lock.json).