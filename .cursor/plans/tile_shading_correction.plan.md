# Within-tile shading correction (camera / beam pattern) for TEM and LM

Status: design agreed with James 2026-12-08 (chat with Nornir: General); open items at the end. Not built.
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

- While TileGains has a section's tiles in memory (it already reads them to solve gains), keep the per-pixel **max**
  and **min** over the tiles, as today's ShadeCorrect computes (James: the max shows the brightest a pixel can be, which
  exposes sensor gain issues; the best shading reference is a blank, textureless tile, the brightest one). No mean
  image (James: don't collect one unless it already exists; it doesn't).
- Crushed tiles in **counts** with the tile's gain applied (int32 or wider; the crush is non-linear, codes would skew
  it). LM floating-point tiles as they are; the original LM pipelines (ShadeCorrect brightfield/darkfield) must keep
  working.
- Kept at downsample 4 (shading is low-frequency) and blurred when evaluated.
- Saved under the filter where ShadeCorrect already keeps its `ShadeCorrection` image node (`Correction.png`), with
  the tile count and the check result as filter attributes; TileGainsChecksum-style bookkeeping makes it rebuild when
  the tiles change.
- To verify first: that TileGains reads whole tiles (not only overlap strips) at the level it runs on; if only strips,
  the max image needs the import-time read instead.

### 2. Check and flag (cheap: from the saved image)

- Compare the four corners **and the edge midpoints with the centre** of the blurred max image (min for darkfield).
  Four-corner equality alone misses symmetric vignetting.
- Tolerance in crush quanta (one or two steps; the step scales with noise). LM: see open items.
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
2. Sections above the threshold are corrected automatically; flagged ones below it: show the user the max image and the
   corner-vs-centre numbers on the review site, and turn the correction on for the sections they choose (re-run
   TileGains with the threshold for those sections).
3. Re-run the normal pipelines (TEMBuild, then TEMAlign); assemblies and tilesets rebuild because the correction
   changed their input. Annotated sections: the Grid stays locked (rule 3 of build-agent-rules).
4. Report which sections were corrected; no backups beyond the standard pre-build metadata backup.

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
     Method question to James: q001287.
   - Camera shading still visible at ds32 after the 1.7.47 gain reimport (RC3, 2026-12-09): 1160, 1156, 1181, 1069,
     1068, 1053, 1051, 1062 (strongest: vertical stripes in every tile), 1063 (faint). 1114 is even. Bright round beam
     spots in 1069, 1068 and 1053 are specimen features, not tiling.
