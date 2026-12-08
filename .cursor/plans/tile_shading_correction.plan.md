# Within-tile shading correction (camera / beam pattern) for TEM and LM

Status: design agreed with James 2026-12-08 (chat with Nornir: General); open items at the end. Not built.

## Goal

Some sections show a pattern that repeats inside every tile: sensor gain variation, vignetting, a beam gradient.
TileGains (per-tile brightness) does not remove it. Detect it during import at no extra I/O, correct it for the sections
that need it (automatically above a threshold), and make every later stage and Viking use the corrected tiles without
copying data.

Principles (Self-updating-pipelines rule, James 2026-12-08): raw data regenerates everything except annotated sections'
Grid mosaics; I/O costs most, then computation. So: statistics are gathered while tiles are in memory, corrected tiles
are written once, and nothing is copied for trials.

## Design

### 1. Accumulate at import (no extra read pass)

While import has each tile's pixels in memory (after crush for Quantized), add them to per-section accumulators:

- **sum** (int64 for crushed counts, float64 for LM floating-point tiles) and **count**, per pixel, for the mean;
- **max** and **min** per pixel, as today's ShadeCorrect computes (James: the max shows the brightest a pixel can be,
  which exposes sensor gain issues; the best shading reference is a blank, textureless tile, the brightest one);
- at a reduced size: downsample by 4 (shading is low-frequency), then blur when evaluating.

Crushed tiles are accumulated as **counts** (`noise_crush.uncrush`), not codes: the crush is non-linear. LM float
images accumulate as they are (the original pipelines' behaviour must keep working).

At the end of the section, save the mean, max and min images under the filter, next to where ShadeCorrect already keeps
its `ShadeCorrection` image node (`Correction.png`), with the tile count and the check result as filter attributes.

### 2. Check (cheap, from the saved images)

- Compare the four corners **and the edge midpoints against the centre** of the blurred mean (four-corner equality
  alone misses symmetric vignetting).
- Tolerance in crush quanta (one or two steps; the step scales with noise). LM: a fraction of the image's dynamic
  range (to be set).
- Skip the check below a minimum tile count (about 50): with a handful of tiles the mean is tissue, not shading.
- Log and record the result on every section (flag). This is a production check on code we trust, used to flag
  potential problems to the user, not a verify pass.

### 3. Correct (automatically above a threshold)

- A threshold argument (James approved this option) makes import correct a flagged section at once; below it, the
  section is only flagged. No advantage in waiting.
- The correction re-reads the section's level-1 tiles once (unavoidable: the mean needs all tiles first; keeping a
  section's tiles in RAM is ~32 GB on RC3), divides by the normalised shade image (normalised to median 1), and for
  crushed tiles re-crushes with the same step and keeps the `nornir_crush` chunk (step, gain).
- Shade image source: keep ShadeCorrect's max-based brightfield model (from practice); add the mean as an alternative
  only if data shows it is better. Darkfield (min) stays for LM.
- Output: a new filter `ShadeCorrected<Filter>` (e.g. `ShadeCorrectedQuantized`), for the corrected sections only
  (storage). Then TileGains runs on the new filter (its edge-shading constants should fall to about 0: a test of the
  code, not a production check).

### 4. Mosaic input filter (per section)

- A `MosaicInputFilter` attribute on the section's Channel node names the filter that Prune, Mosaic, Assemble,
  AssembleTiles, BuildTilePyramids and AdjustAssembledContrast read. Unset means today's filter.
- It is the default for those pipelines' `-InputFilter` / `-Filters`; an explicit argument still wins. Pipelines.xml
  must resolve it per section inside the section loop (today `-InputFilter` is one value for the run).
- A small pipeline sets it (`SetMosaicInputFilter -Sections ... -Filter ...`); the correction step sets it itself for
  the sections it corrects.
- Why not a regex union like `(Quantized|ShadeCorrectedQuantized)`: steps that read level-1 tiles (Assemble,
  AssembleTiles, BuildTilePyramids, TEMAlign's ChannelToVolume Assemble) would process both filters in a corrected
  section. Steps that read assembled images (Blob, AlignSections, refine) would be unaffected, since only one filter
  has an assembled image.
- Existing Translate/Grid placement: see open item 2.

### 5. Output filter for Viking (no copy)

- A per-channel `OutputFilter` reference in the metadata: a name that is the same in every section (e.g. `Output`)
  and points at the filter whose tiles are served (Quantized or ShadeCorrectedQuantized). No files are copied or
  linked on disk; CreateVikingXML resolves the reference and writes the real filter's path under the common name.
- Viking needs per-filter contrast settings either way (James: Viking will need per-filter adjustment).
- AdjustAssembledContrast keeps writing `Leveled` whatever its input, so TEMAlign's Blob / AlignSections / refine
  chain needs no change.

## Skill (for build agents), after the code exists

1. Import as usual; read the shading flags in the import log / filter attributes.
2. Sections above the threshold were corrected by import; others flagged: decide with the user (review site, with
   the mean/max images and the corner-vs-centre numbers).
3. To correct a flagged section later: run the correction step for those sections; it sets MosaicInputFilter.
4. Re-run the normal pipelines (TEMBuild, then TEMAlign); stale outputs rebuild themselves. Annotated sections: Grid
   stays locked (rule 3 of build-agent-rules).
5. Report which sections were corrected; no backups beyond the standard pre-build metadata backup.

## Open items (James)

1. "Whole-section shading correction at import" = today's TileGains (per-tile gains with edge-shading constants)?
2. After a section switches to the corrected filter: keep its existing Translate/Grid (default; annotated sections
   keep theirs anyway), or re-register unannotated ones?
3. LM check tolerance (a fraction of dynamic range?) and the default auto-correct threshold.
