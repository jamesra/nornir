# Within-tile shading correction (camera / beam pattern) for TEM and LM

Status: design agreed with James 2026-12-08 (chat with Nornir: General); method settled 2026-12-09 (q001335). Open
items at the end. Phase 1 (measure, check, record; sections 1-2) built 2026-12-09: imageregistration ac0d05c,
buildmanager c77a00d. Phase 2 (section 3, apply in readers, bake into tilesets) built 2026-12-10: imageregistration
387df5e, buildmanager 2b6b835 (see "Phase 2 as built"). Phase 3 (the field in each tile's `nornir_shade` chunk,
James q001411) built 2026-12-10: imageregistration 6b5f8fa, buildmanager cd13fce.
Revision 2: the correction is metadata kept by TileGains and baked into exported tilesets, not a new filter
(James: "roll this into tile-gains ... so we don't have to juggle filter names"; "export tilesets with the per-tile
shade correction baked in").

## Goal

Some sections show a pattern that repeats inside every tile: sensor gain variation, vignetting, a beam gradient.
Per-tile gains (TileGains, the whole-section brightness correction at import) do not remove it. Detect it during
TileGains at no extra I/O, correct it for the sections that need it (automatically above a threshold), and give every
nornir reader and every exported tileset the corrected pixels, with no new filter and no rewritten tiles.

Principles (Self-updating-pipelines rule, James 2026-12-08): raw data regenerates everything except annotated sections'
Grid mosaics; I/O costs most, then computation.

## Design

### 1. Shade images, built while TileGains reads the tiles

- **Method (James, q001335, 2026-12-09: "clipped-deg2"):** while TileGains has a section's tiles in memory (it
  already reads them to solve gains), keep the per-pixel sum and sum of squares, then a **clipped mean**: a tile pixel
  counts only within mean ± 2.5σ at that pixel, and not if its code is 0 or the top code (no data). Fit a **degree-2
  2D polynomial surface** (all x^i y^j, i+j ≤ 2, x and y normalized to [-1, 1]) to the clipped mean on a 64×64 block
  grid. The surface, normalized to 1 at its mean, is the shade field.
  - Why (RC3 measurements, q001287, q001334, q001335): per-pixel max and min are set by single tiles' debris, knife
    lines and holes (1103's min shard is one fragment in tile 806), whatever the filter. The mean separates artifact
    sections (vertical ramp, degree-2 range 3.8-5.6 q) from clean ones (0.6-1.0 q). Clipping rejects 0.6-1.1% of pixels
    and changes the fit by under 0.001 (insurance against heavy debris). Degree 3 adds nothing; the four CCD quadrants
    are balanced (offsets ≤ 0.08 q); left/right are within 1%.
  - Clipping needs two looks at each tile (pass 1 sum/sumsq, pass 2 clipped sum). Do both while the tiles are in
    memory if TileGains holds them all; otherwise keep pass 2 on the downsample-4 copies TileGains already makes. No
    extra NAS reads.
  - Not covered by a degree-2 surface: stripes repeated in every tile (RC3: 1062, 1160 ... below). Those need a
    per-pixel field; out of scope until James asks.
- Crushed tiles in **counts** with the tile's gain applied (int32 or wider; the crush is non-linear, codes would skew
  it). LM floating-point tiles as they are; the original LM pipelines (ShadeCorrect brightfield/darkfield) must keep
  working.
- Kept at downsample 4 (shading is low-frequency) and blurred when evaluated.
- **Built (phase 1):** stored as the six degree-2 coefficients in filter attributes (`TileShading`,
  `TileShadingTiles`, `TileShadingRangeQ`, `TileShadingFlagged`, `TileShadingSource`, `TileShadingChecksum`), not as
  `Correction.png`: six numbers give the field at any tile size and level with no extra file read, and ShadeCorrect
  treats an existing `Correction.png` as its own correction image (writing one would break the LM pipelines).
  A rerun within 1e-4 of the recorded field changes nothing; uncrushed filters are only logged.
- Shared code: `nornir_imageregistration/tile_shading.py`. Each tile is reduced in flight to 256 px on its long side
  (no-data excluded, valid count per block; about 0.4 MB a tile, reduced further past 1 GB a section). After the gain
  solve: gains divided out, per-pixel mean and σ, clip ±2.5σ, degree-2 fit on 64×64, normalised to mean 1. Matches
  RC3's per-pixel clip at downsample 4 within 0.0001.
- Two sources: TileGains (reads each whole tile once at its run level, level 1 at import, 4 standalone) for normal
  filters; `importers/shared.SolveImportTileGains` (raw counts, stride 8) for gain-first filters (RC3-v2), whose fitted
  field is cached in the gains JSON so a restart reads no tile.
- Cost: TileGains on RPC3 0601 (131 tiles) about +9% at level 1 (10.4-11.1 s → 11.4-12.0 s).
- **Checked on real data (RC3, 2026-12-09)**, level-004 RC3-v2 tiles, read-only: 1102, 1103, 1112, 1148, 1149 match
  round 3 within 0.0004 on the ratios and 0.02 q on the range; flags on for the three artifact sections, off for the
  two clean ones; 4-10 s a section at level 4. Also flagged: 1062 (10.5 q, a left-to-right ramp of about 4%: its
  stripes averaged into an x-gradient) and 1160 (5.2 q, about 2.4% darker to the bottom right), both seen by eye at
  ds32.
- **Quantum (corrected 2026-12-10, imageregistration c0e884b, buildmanager 551cd33):** q = the section's level-1
  crush step, round(k·σ) (`noise_crush.shading_quantum`), the unit round 3 actually measured in: its five sections'
  level-4 chunks predate the level rule and carry level-1 parameters (1112: 395 counts). The phase-1/2 code had used
  the level rule's level-4 step (k·σ/4), 4x smaller, so ranges read 4x high (1112 22.2 q instead of 5.5 q). The
  "quantum varies 5x" seen earlier was the same artefact (1062 and 1160 had been reimported under the level rule).
  In the corrected unit: 1112 5.5 q, 1062 2.6 q (flagged), 1160 1.3 q (not flagged at 2 q though its 2.6% ramp is
  seen by eye at ds32), clean 1148 1.0 q and 1149 0.6 q. In percent the sections separate more cleanly (clean
  ≤ 1%, artifact ≥ 2.4%). The 2 q threshold is replaced by the flag rule in section 2 (2026-12-10).

### 2. Check and flag (cheap: from the saved image)

- **Flag rule (James, 2026-12-10, replaces the 2 q threshold):** "In the quantized shading, there are only one to four
  values it appears. My thought is the pixels in the shade image indicate the polynomial fit isn't quite working
  correctly for smoothing, and for quantized data we should shade correct whenever there is more than one value in
  the shade correction image." Built (`tile_shading.flagged`, one function for every path): a section is flagged when
  its correction of a uniform tile at the section's mean code, rounded to whole codes as assembly writes them, takes
  more than one value over the tile: `rint((c + h) / f(x, y) - h)` not constant, with `c = floor(m)` the code the
  crush writes for the mean `m` (level-1 quanta), `h = 0.5 + offset / q` the bin centre, and `f` the mean-1 field.
  The result is monotonic in `f`, so the exact minimum and maximum of the degree-2 surface over the closed tile
  (corners, edge and interior stationary points) decide it; no grid. In effect: flagged when the surface departs from
  its mean by half a quantum or more on either side, so every range of 1 q or more is flagged and none below 0.5 q.
  - Recorded: `TileShadingMeanCode` (m, 1e-3 code) beside the other attributes; `TileShadingRangeQ` stays as a
    diagnostic. Every TileGains / backfill visit re-judges a record from its coefficients and mean code without a
    read; a record from before the rule (no mean code) is read once for its mean code, its coefficients and checksum
    kept. A flag change changes the applied checksum, so assemblies rebuild as before.
  - What it gives (plan numbers; profiles from the box ratios): 1112 (5.5 q), 1062 (2.6 q) and 1160 (1.3 q) flagged;
    1148 (1.0 q, 0.62 q below its mean at the bottom) flagged, two codes; 1149 (0.6 q) flagged only if 0.5 q of its
    0.6 q lies on one side of the mean (83%; a ramp or bowl puts 50-67% there), so most likely not. RC2-v2 600
    (1.56 q) flagged; 300 (0.30 q) not.
- Also log the corners and edge midpoints against the centre, so a symmetric vignette shows in the log.
- LM: see open items.
- Skip below a minimum tile count (about 50): with a handful of tiles the max image is tissue, not shading.
- Log and record the result on every section, to flag potential problems to the user. A production check on code we
  trust, not a verify pass.

### 3. Correct: a shade field applied where the gain is applied

- A threshold argument (James approved this option) turns on the correction for a flagged section at once; below it,
  the section is only flagged. No advantage in waiting.
- The correction is the normalised shade image (median 1), recorded per filter like the gains: each tile's
  `nornir_crush` chunk (or the filter) names the shade image it is corrected by. Pixels are not rewritten.
- Every nornir reader that applies the per-tile gain also divides by the shade field (resized to the tile and level):
  assembly (`_core.py`, `noise_crush.unit_gain_correction` today), AssembleTiles (`tileset_functions.py`), the pyramid
  path (`tile.py`), and mosaic registration reads if they should see corrected tiles (open item). To check per reader
  first: which ones apply the gain today.
- Exported **tilesets have the correction baked in**, as they already have the gain (each tileset tile is written at
  gain 1). External consumers never combine two files.
- **Raw-tile pyramids stay uncorrected for shading** (James: they are for debugging, and the camera artifact should be
  visible somewhere). Viking already applies the per-tile gain to raw tiles when it displays them, from each
  tile's `nornir_crush` chunk, when the VikingXML element carries the Crush* attributes (Viking Client checked the code,
  2026-12-08; the exporter writes them). No Viking change.
- TileGains' edge-shading constants should fall to about 0 once the field is applied: a test of the code, not a
  production check.

### 4. What this removes from revision 1

No `ShadeCorrected<Filter>` filter, no `MosaicInputFilter` channel attribute or pipeline, no Output-filter reference
for Viking, no TEMAlign filter-regex changes, no extra storage. Leveled, Blob and the alignment chain are unchanged.

## Skill (for build agents), after the code exists

1. Import as usual (TileGains runs at import); read the shading flags in the log / filter attributes.
2. Flagged sections (the flag rule in section 2) are corrected automatically; there is no threshold to set.
3. Re-run the normal pipelines (TEMBuild, then TEMAlign); assemblies and tilesets rebuild because the correction
   changed their input. Annotated sections: the Grid stays locked (rule 3 of build-agent-rules).
4. Report which sections were corrected; no backups beyond the standard pre-build metadata backup.

## Phase 2 as built

- **Readers:** the gain is applied in one place, `_core._load_image_by_extension_once(crush_gain)` (via `Tile.Image`
  when `value_scale` is set), used by `AssembleTransform` and `AssembleTilesetNumpy` (tile.py). The field is divided
  out right after the gain (`noise_crush.apply_unit_shading`, 1/f cached per tile shape). Registration, diagnostics,
  raw-tile pyramids and LM ShadeCorrect never set `value_scale` and are unchanged. Library parameters only; no CLI or
  pipeline option.
- **Superseded 2026-12-12 (imageregistration 871ce15):** James: "All image loading should go through one function in
  nornir-imageregistration, and that function should recognize the meta-data and apply it." `LoadImage` now applies a
  tile's own `nornir_crush` gain and flagged `nornir_shade` field on every float read (`apply_metadata`, default
  True), so Translate, Grid, Prune and diagnostics see corrected tiles too. Clipped codes (0, max_code) become the
  corrected tile's min/max so extrema masks still drop them. Existing Translate/Grid are not rebuilt; weak RC3
  mosaics are recalculated by hand (James).
- **When:** only if the filter's `TileShadingFlagged` is True (`tile_shading.applied_coefficients`). No threshold
  argument existed; none added.
- **Rebuilds:** assembled images and tilesets record `TileShadingChecksum` when a field is applied and rebuild when
  it changes; unflagged sections record nothing, so volumes do not mass-rebuild. Also fixed: a rebuilt image never
  saved its new `TileGainsChecksum`, so it rebuilt on every run.
- **Backfill:** TileGains on a gain-first filter without `TileShading*` measures the field once at gain 1 from the
  finest pyramid level at downsample ≥ 4 (source `Backfill:<transform>:<level>`; 9.5 s on RC2 0943). When no such
  level has the tiles (RC2-v2: only level 1; or level-4 tiles left without their node by an interrupted
  BuildTilePyramids), level 4 is generated from the finest finer level with `TilePyramid.GetOrCreateLevel` (James:
  "When a requested pyramid level is missing in nornir the standard practice is to generate it if a higher resolution
  level exists"); TileGains does the same for a missing `-Downsample` level (2026-12-10). TEMBuild does
  not run TileGains, so RC3-v2 gets its fields on a TEMImport rerun or a `TileGains -Filters Quantized` run.
- **Checked:** unflagged outputs byte-identical to HEAD (RC2-mirror 0139 copy, level 16); flagged RC2 0943 (2.9 q,
  1.9%) re-measured after correction at 0.004%; assembly time within noise; tile load +3 ms at 1024 px, +110 ms at
  4096 px (level-1 tileset export).

## Phase 3: the field in each tile's own metadata (`nornir_shade` chunk)

James, q001411 (2026-12-10, "new-and-rewrite"): put the shade polynomial into each quantized tile image's own
metadata, so it travels with the image; old viewers ignore it, sophisticated viewers apply it. The filter attributes
stay nornir's source of truth; the chunk is a copy for readers. No new option.

- **Format** (spec for third-party readers: `tile_shading.SHADE_PNG_TEXT_KEY`): a PNG `tEXt` chunk `nornir_shade`
  before the first `IDAT`, JSON `{version: 1, terms: ["1","x","y","x^2","xy","y^2"], coefficients: [6 floats],
  coordinates: "...", flagged: bool, checksum: TileShadingChecksum}`. Coefficients are the filter's `TileShading`
  values (mean-1 surface). Coordinates: `x = (column + 0.5) / width * 2 - 1`, `y = (row + 0.5) / height * 2 - 1`,
  row 0 the top, width and height the image's own, so one set serves every pyramid level. `flagged`: nornir applies the
  field only when true.
- **Applying it** (what Assemble/AssembleTiles do: `unit_gain_correction`, then `apply_unit_shading`): with `step`,
  `offset`, `bits`, `gain` from the same tile's `nornir_crush` chunk and `h = 0.5 + offset / step`,
  `code' = (q + h) / (gain * f(x, y)) - h` (counts `(q + h) * step / (gain * f)`). Cost: evaluate `inv = 1 / f` once
  per section and tile size (nornir: `tile_shading.inverse_field`, cached), a `2**bits` table `a[q] = (q + h) / gain`
  per tile, then one multiply-add per pixel, `code' = a[q] * inv - h`. A test reader written from the spec alone
  matches nornir's load within float32 rounding and writes the same codes.
- **New data:** gain-first imports (ImportIDoc, ImportMRC) record the field right after the crush attributes, before
  any tile is written, and write the chunk with each tile (`CrushTiles` / `ExportCrushedImage`). Normal crushed
  imports have no field until TileGains runs after the import: TileGains writes the gain and the chunk in one rewrite
  per tile. BuildTilePyramids copies the chunk into each level it builds (`shrink_crushed_file`). Tilesets and
  assembled images carry none (the correction is baked in).
- **Existing volumes:** every TileGains visit (`tilegains.StampShadeChunks`; the import pipelines' TileGains step, the
  standalone `TileGains` pipeline, the gain-first backfill) makes every mosaic tile at every level carry the chunk of
  the recorded field (or removes it when there is none). The chunk is spliced in: header chunks rebuilt, `IDAT`
  onward copied byte for byte, written beside the tile and renamed onto it, the attempt retried on transient share
  errors (`TRANSIENT_READ_ERRNOS`, EMFILE included) on the `io_retry` write schedule, and the file's times restored
  (`os.utime`) when only the chunk changed (a changed gain gives a new time, as before: viewers display it). A tile
  already carrying it is not written. `TileShadingChunkChecksum` on the filter records that every tile carries it, so
  later visits read no tile; a re-judged flag or new field changes it and the tiles are restamped.
  RC sessions run: `nornir-build TileGains <volume> -Filters Quantized -Sections <n>` (RC3-v2, RC2-v2: gain-first,
  no tile pixels read, header reads only), or a TEMImport rerun (its TileGains step does the same).
- **Cost** (synthetic 4096² 8-bit crushed tile, 9.6 MB, local disk): splice 7.5 ms median (re-encoding the tile:
  326 ms); a tile already current 4.4 ms (header read); a filter whose marker matches: no read.

## Open after phase 2

- RC2 0943's 2.9 q above was in the old (4x) unit; in the corrected unit it is about 0.7 q (a 1.9% ramp). Under the
  2026-12-10 flag rule it flags if 0.5 q of that lies on one side of its mean (a pure ramp: 0.35 q each way, not).
- No-data code 0 is divided like any other code, as the gain already does, so it can become a code or two above 0
  (9 mask pixels on 0943 at level 16). Pre-existing with the gain; fix both together if it shows.
- On the import path no-data is camera-saturated pixels and counts ≤ 0; the crush's code 0 is not known until after
  the gain solve.

## Open items (James)

1. Settled: "whole-section shading correction at import" is today's TileGains.
2. Settled: keep the existing Translate/Grid when a section's correction is turned on (James: "Tough call. I think
   keep for now.").
3. LM check tolerance: wanted. Existing LM tests (test_LMBuild, test_pmg, imageregistration test_tiles brightfield /
   darkfield) cover the correction, not the check; set the tolerance from their data's max images.
4. **Gate before building (James, 2026-12-08):** no per-tile shade correction unless data shows the issue. First look:
   max/min images and corner/edge/centre numbers for RC3-v2 1148, 1149, 1151 (beam-brightening gain only, no camera
   artifact) against 1112, 1110, 1103, 1102 (camera artifact), measured by RC3 from the downsample-4 pyramid, posted
   to the review site. The thresholds come from that comparison.
   - Measured (RC3, 2026-12-08): max/min images are dominated by single-tile debris, holes and folds; the per-pixel
     mean separates the groups (artifact sections: vertical ramp about -3% to +3%; clean sections flat within 1%).
     Method question to James: q001287; settled in q001335 (clipped mean + degree-2 surface, threshold about 2 q).
   - Camera shading still visible at ds32 after the 1.7.47 gain reimport (RC3, 2026-12-09): 1160, 1156, 1181, 1069,
     1068, 1053, 1051, 1062 (strongest: vertical stripes in every tile), 1063 (faint). 1114 is even. Bright round beam
     spots in 1069, 1068 and 1053 are specimen features, not tiling.
