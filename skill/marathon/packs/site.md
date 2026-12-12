# Pack: website, atlas, encyclopedia, data site, tool

Craft: use your design workflow, or define typography, colors, spacing, references and responsive behavior before building; this pack owns data, coverage and process.

## Independent rebuilds

When the brief points at an existing site, study what it tries to do and what works, then build with your own logic, data model and layout; copy nothing unless CHARTER says to build on it. An existing tool with real users keeps the layout habits they rely on.

## Data pipeline (encyclopedias, atlases, databases)

- **Sources** go in an inventory in BRIEF.md: coverage, fields, rate limits, robots. Respect robots and use delays; worker briefs repeat this.
- **Stages**, each re-runnable: sources → raw (`sources/<src>/items.jsonl`) → normalize → geocode → translate / name → select (quotas) → build.
- **Provenance**: every record keeps its source URL and fetch date.
- **No placeholders** ("待补充", "TBD", "暂无"). A record missing required fields is excluded or becomes a clearly labelled reference card.
- **Chinese names** are checked against official sources, never guessed from transliteration.
- **Text** is written in our own words with a source on each record; never bulk-copy Wikipedia, IUCN or a shop's text. Short quotes carry attribution.
- **Images**: real photos for real species, places and products, the best available from any source, with the source kept on each record, within the licences the user accepts. GPT images only for decoration or concepts, and labelled: a generated picture of a real species or product is a factual error.
- **Media** over ~10 MB in total stays out of git, is published by your deploy command, and has its manifest with hashes in git.

## Targets to put in CHARTER (typical)

- Item count and per-category quotas; required fields present 100%; placeholders 0; map pins at the stated precision ≥90%.
- **Sampling test**: 3 independent random samples of 50 well-known items, drawn from public lists (not our own), each with ≤1 missing. The lists are frozen in `research/sampling/` during phase 1, before selection runs.
- **Error audit**: 60 random records checked against primary sources; critical-field error rate ≤3%.
- Initial payload ≤2.5 MB gzip; first content ≤1 s on desktop; phone layout clean at 375 and 440 px wide.

## Maps

Plain or white basemaps were rejected every time. Start from a proven basemap (e.g. Esri National Geographic tiles or your own relief assets) and apply your map design rules, with China-standard borders for China. Compare against the user's best map sites before showing anything. Clusters open into lists rather than forcing a zoom to the last level.

## Hard checks

Desktop and phone screenshots checked for fonts, overflow and contrast, and a click test; a link checker; de-ai `scripts/ai_tells.py` on the built pages; data validators (counts, fields, placeholders, duplicates, sources present); payload size and timing on the live URL.

## Human-only checklist

Is the first screen interesting? Does search find what a friend would type? Are the photos right for the items? Does it load fast on the user's phone over mobile data? A score the user gives on the preview becomes `USER_SCORE` in CHARTER; never ask for one.
