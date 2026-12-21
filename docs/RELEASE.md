# Local release and submission checklist

## What runs

WarmRoute brings the React dashboard, Python planner and transaction backend together on one Windows machine. The [quick start](../README.md) is the current runbook. Earlier team planning documents record individual milestones.

| Verification | Local result |
|---|---|
| Combined Python tests, including the preview transport | 424 passed in 186.37 seconds |
| Randomized inventory checks | 50 seeds, 5,000 steps, 5,500 primary operations, 500 concurrent pairs. The independent ledger accepted 461 serial outcomes and 39 legal conflicts. |
| Competing claims | 50 handler races and 20 HTTP races returned one winner and one conflict apiece |
| Mutation tests | 7 backend guards, 68 further backend mutations and 15 planner mutations caught. Two further backend mutations classified equivalent. |
| Package | SAM build and lint passed. The artifact matched the ten application modules and excluded demo authentication. |
| Live local transaction story | Two Edge sessions competed for B1. Pickup, target reduction, coordinator review, two receipts and a duplicate final receipt succeeded. Malformed previews were blocked. The automatic preview matched the planner CLI and left the board unchanged. |

## Limits

- All data and identities are fictional. Only use on a trusted computer with inbound network access blocked. Never expose the demo to the internet.
- Local transactions and injected faults exercise the guards. Real cloud concurrency, native AWS transaction conflicts, token verification and IAM enforcement remain unverified.
- A preview does not reserve stock. When a plan drops outstanding stops, send exactly their request IDs and original snapshot versions in `removedVersions`. Omit the field otherwise. The server rejects incomplete coverage with 400 and version drift with 409. Refresh the board and obtain fresh approval after a conflict.
- Visual route diagrams are schematic. No real-world travel time, weather data, GPU frame rate or measured social impact is claimed.

## Submission checklist for the team

The [Winter Hacks overview](https://www.wemakedevs.org/aws/winter) explicitly includes local SAM CLI projects. The [rules](https://www.wemakedevs.org/aws/winter/rules) require showing AWS use in the video. Submit once for the team before midnight IST at the end of Sunday, 20 December 2026. Follow the form countdown.

- [ ] Each teammate confirms registration, event check-in and individual eligibility. Student verification is mandatory and may be completed before or after submission.
- [ ] Confirm the names, AI tools, media rights and third-party credits in the [write-up](WRITEUP.md) with all contributors.
- [ ] Verify the [public source](https://github.com/rit894/WinterHacks_AWS_2026_Hacakthon) opens signed out and shows the final integrated version.
- [ ] Review the captioned walkthrough, add narration if desired, and upload the final video to YouTube as public or unlisted. Keep it under three minutes. Verify playback while signed out.
- [ ] Submit the repository link, video link and short write-up using the official form once. Save the confirmation. Stop development at the event cutoff.
## Frontend verification

The clean lockfile install, TypeScript check, ESLint and production build passed. All 26 frontend tests passed. Five Playwright checks used a simulated board for layout and accessibility. A separate Edge walkthrough used DynamoDB Local and the actual planner. The landing page bundle still triggers a size warning.
