# Pack: game

Use the project's game tools and agreed benchmarks. Track progress in STATE.md. If a design scorecard exists, use it as evidence for `visual_art`.

## Art pipeline (decided in phases 1–2, before art-dependent work)

Choose a visual approach that fits the brief, including procedural graphics when appropriate.

1. Research: benchmark screenshots plus real photos of real places → `research/benchmark/`.
2. Compare draft scenes or a small style board against the target. Use a fresh reviewer on the selected platform when needed. Keep previews local unless sharing is authorized.
3. Use project assets, original work or permitted libraries. Track third-party sources and the permissions needed for the requested distribution.
4. For asset batches record progress and inspect a sample before committing to long runs.

Code that doesn't depend on art (physics, AI, missions, save, QA bots, perf harness) starts in phase 1 with greybox assets.

For an existing game, inspect earlier tests and reported issues. Reuse material within the project scope and permissions.

## Targets to put in CHARTER (typical)

Core loop completable end to end, bot-verified (e.g. 12/12 missions); content counts (levels, enemies, bosses, items); desktop ≥60 fps and phone ≥30 fps in busy scenes; draw-call and triangle budgets (e.g. desktop ≤300 calls / ≤800k triangles, phone ≤150 / ≤300k); first playable screen ≤5 s; 0 console errors; the agreed visual target.

## Hard checks

Mission / completability bots; a performance capture per game state on desktop and on phone (390×844, touch); console errors; a contact sheet of the key views; save and restart with no state leaking between runs.

## Human-only checklist

- **Controls**: sprint, jump and interact keys exist and are shown; the cursor is styled and captured only while playing; touch controls don't overlap.
- **Onboarding**: what to do next is always clear (quest marker, objective text); skill and enemy guides (图鉴) exist.
- **Readability**: ranges, health, damage numbers, HUD hierarchy; text legible on a phone.
- **Feel**: camera at speed, the weight of driving or movement, hit feedback, audio mix, water and foliage pop-in.
- **Difficulty**: the first 10 minutes are neither trivial nor frustrating; difficulty modes exist.

Find what you can yourself with a scripted playthrough and screenshots; list the rest for the user.

## Playable link

Make the first playable build available locally. Publish only after approval and release checks; keep the latest playable link in STATE `link`.

## UE / desktop builds

- **Smoke test**: `UnrealEditor-Cmd.exe <project> -nullrhi -unattended -nosplash` from the found install, plus a packaged build that launches, windowed and unfocused.
- **Hands off**: never capture the user's cursor or focus. Test windowed, unfocused or offscreen, with no audio.
- **Builds**: package into the project; large binaries go to GitHub Releases or your artifact host, not git. The game must not depend on an editor MCP server.
