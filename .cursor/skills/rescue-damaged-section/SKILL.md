---
name: rescue-damaged-section
description: >-
  Repair the MOSAIC (.mosaic: the tile layout inside one section) of a damaged section (torn, folded,
  misjoined, fragmented, tissue moved so tiles stop overlapping) without touching production until the
  result is proven: triage checks, then a damage-type -> method -> tool table (placement-only fixes,
  breakdown fragments, adjacent tile-pair rounds into ManualOffsets.csv and Translate), isolated copy,
  prune, diagnostics that separate real displacement from noise, then install and lock the result and
  re-assemble its images. Worked example: RC2 section 1240. Use when a section's Translated/Grid mosaic
  has tiles piled up or scattered, misjoined blocks, large dark folds or white tear regions, or the user
  asks to rescue a damaged mosaic. Not for section-to-section registration (.stos): that is the
  repair-section-registration skill. Asking James on the review service: review-service-questions skill.
---

# Rescue a damaged section's mosaic (.mosaic)

This skill fixes the tile layout inside one section. Registration between sections (`.stos`: a whole section rotated
or folded against its neighbours, stale pairs after a repair, Pyre hand registration) is
[repair-section-registration](../repair-section-registration/SKILL.md); James, 2026-12-03: "other than using phase
correlation the overlap is less than one would expect". Questions for James go through
[review-service-questions](../review-service-questions/SKILL.md); the mosaic-specific question rules are in "Review
questions for mosaics" (references/mosaic-review-questions.md). The build sessions' method reports behind the decision procedure are in
[`references/method_reports.md`](references/method_reports.md).

## Decision procedure (from the build sessions' method reports, 2026-12-03)

James (2026-12-03) asked for repair to be "fairly algorithmic with a healthy toolset for various edge cases". Run the
triage, pick the method from the table, and end every round with the same metrics.

### 1. Triage: cheapest checks first

1. **Corrupt or missing raw tiles.** ImportIDoc drops a tile whose pixel data does not decode, records it in
   `UndecodableTiles.json` beside the import caches and imports the section again without it; missing tiles are
   dropped too. So a section imports, but with holes (RC2-v2: section 3 has 43 zlib-corrupt TIFs, section 19 one of
   813, corrupt on backup1 too; RC3: 0-byte raw TIFs, 84 tiles rebuilt from 2022 Raw8). Read `UndecodableTiles.json`
   and the import log before anything else: a hole from a dropped tile needs the tile restored (another copy, or
   rebuilt from an older Raw8), not a rescue.
2. **Tile sets dropped per stage** (Stage, Prune, Translated, Grid): "Check what was dropped at each stage" below. A
   section that only lost a few tiles needs those put back, not a rescue.
3. **Gain clip.** Clipped tiles from a gain over-correction are an import fault, not a placement one (RC3 1666: fixed
   by TileGains in buildmanager `0eecd77`, then re-import; placement still open after that). Fix the import, then
   triage again.
4. **Whole-section rotation means a stos problem** (RC3 258: not misjoined, the whole section is rotated about 110°).
   Hand it to [repair-section-registration](../repair-section-registration/SKILL.md); no mosaic repair.
5. **Filter.** Set `RESCUE_FILTER` (Leveled or Quantized; below). A crushed (Quantized) section needs ds4 float means
   of the tiles (QuantMean) for the crosscheck: on RC3-v2 874 that separated near pairs (0.64-0.78) from far pairs
   (p95 0.4) where the ds16 codes did not. Write it with `scripts/prepass_quantmean.py` (reads the Quantized
   level 001 codes, from the volume when the copy has none), then run every correlation script with
   `RESCUE_FILTER=QuantMean`: they score QuantMean at ds4 and every other filter at ds16
   (`rescue_images.score_ds`), and the crosscheck TSV's `ds` column tells pair_rounds which level to read.
   `overlap_frac` keeps its unit (a ds16 tile's area) at either scale. On RC3-v2 1619 the repo crosscheck
   matches RC3's local ds4 variant to 1e-4 NCC (2026-12-05).
6. **Far-pair noise floor vs near pairs.** `crosscheck_pairs.py` + `crosscheck_summary.py` (step 4 below). When the
   immediate neighbours' NCC at the layout does not separate from the far-pair p95, correlation cannot repair the
   section: stop and flag it to James early (RC3 516: far p95 0.58, no method separated tissue from noise; James
   called it unsalvageable and removed it from the metadata).
7. **Stacking / Stage-pitch pile-up.** `tile_overlap_stats.py` on the layout against the section's own nominal
   overlap (step 3 below), with the pitch taken from the Stage mosaic, never from a piled layout (RC3 1619: the 2022
   layout piles tiles too, and a pitch taken from it was a dead end). Run it before building any question: on 1506, 12
   of 14 kept marks sat where pieces were stacked. `breakdown.py` never trusts a join that stacks two tiles over half
   of each other.
8. **Classify every flagged seam before asking James.** Align the whole tile against each neighbour (the
   crosscheck's all-offsets masked NCC at ds16, extrema-masked, sharpened at ds4) and score each candidate placement by
   the quality of its overlapping region, whatever the size of that region: a small overlap with a strong score counts
   as much as a large one, and two captures of almost the same field are placed by their peak like any other pair. No
   overlap size sets a cut-off. A placement is scored when its masked region has textured pixels to correlate. For each
   pair take the best-scoring placement and the score at the layout. All cut-offs are relative to the section's own
   noise floor (p95 of the far-pair scores from the crosscheck, step 6, measured over placements of every overlap
   size, so a small overlap that chance scores highly is judged against a floor that includes such chances), never
   fixed numbers; the RC2 values in brackets are examples.
   - **Aligned.** The best placement sits at the layout's offset, or the score at the layout is close to the best and
     well above the noise floor. Nothing to ask. (RC2: 0.7 or more.)
   - **Local fix.** The best placement lies elsewhere with a score clearly above the noise floor, and two or more
     neighbours agree on the same correction for the tile. Move the tile rigidly (placement only, no grid step) with
     every other tile pinned, then show it. A near-identical capture belongs here, placed by its peak. (RC2: 0.6 or
     more.)
   - **Across a tear or capture pass.** No placement scores above the noise floor, or the neighbours disagree. These
     go to James as one `layout_merge` question per region (rigid fragments he can place), never one question per
     tile. (RC2: best score below about 0.45.)
   Report the counts per class with the question. When one tile agrees with its other neighbours and disagrees with
   one, the piece is what is offset: move or leave the whole piece.

### 2. Damage type -> method -> tool -> stop check

All moves are placement-only on the Translated layout (James, 2026-11-20: no grid step in repairs).

| Damage | Method | Tool | Stop check |
|---|---|---|---|
| Single tile off, its neighbours agree | neighbour-consensus rigid move (2+ agreeing neighbours), or an earlier layout's offset James says was right | `place_tiles.py diagnose` / `apply`; two-tile `image_overlap` when unsure | `seam_table.py`: no other seam of the tile worse |
| Block misplaced (a confirmed placement breaks the tile's other strong seams) | move its breakdown fragment as a block; **never single-tile conflict moves** (515: 955 and 1170 kept breaking strong seams; fragment f010 931/955/975/989 moved +413,-152 took its 6 external seams from 0 to 0.53-0.94) | `breakdown.py split`, one `layout_merge_batch.py` question (at most 8 multi-tile pieces) | `seam_table.py` on the fragment's external seams |
| Fragmented or misjoined (many fragments, loose tiles) | breakdown + adjacent-pair rounds | `breakdown.py`, `pair_rounds.py` -> `<OutputTransform>_ManualOffsets.csv` -> Translate | `pair_rounds.py status` "ready", then crosscheck |
| Capture-column narrow-step gaps (RC1: stage step 2626-2695 px vs a ~3360 px pitch, every peak at the 5% minimum overlap, Grid packs the join 700-1200 px too tight) | ask 2-3 cross-join pairs plus 2-3 block ties on the review site first; cut only the gap edges and check connectivity: if the block stays connected, a rigid move would tear good joins | two-tile `image_overlap`; `block_split.py` (RC1's build2 script, not in this folder) | James's pairs: on RC1 all were correct as installed, no move |
| Two-half capture join (one straight line of tiles where two separately shot halves meet; can look like a white stripe while gains and raw counts are flat; translate bends the join, so residuals to the best peaks ramp along it) | pin the join's clean crosscheck peaks (best ≥ 0.40, best − second ≥ 0.10, on the line of peaks) as ManualOffsets, then Translate; **stop there**: pinning interior peaks too made it worse, because the halves need a rotation or deformation translation-only can't express; let James choose old vs new (rigid rotation of one half is unbuilt method work) | `crosscheck_pairs.py` -> `<OutputTransform>_ManualOffsets.csv` -> Translate; `approve_images` question | join mean NCC (RC3-v2 1231: 0.09 -> 0.43) plus the distance counts below, judged against the old layout's counts, not against zero |
| Tear with no shared tissue (loose pieces across a tear) | James's placement, or placement from the adjacent sections (147, 825) | `piece_overlap_batch.py` / `layout_merge_batch.py`; **adjacent-section placement tool not built yet** | James's answer; crosscheck |
| Prune wrong (blank tiles in, live tiles out; translate piles tiles) | re-prune (step 2 below), or a `prune` question | `prune_check.py`, `rebuild_leveled_tiles.py` | Prune mosaic = "score >= cutoff"; `tile_overlap_stats.py` |
| Holes from tiles correlation could not place | put them back where neighbours agree | `replace_tiles.py plus` / `solve`, `islands.py` | crosscheck; no unconfirmed fill tiles |
| Grid refine "converged" with large max vertex moves (850: mean displacement converged while max vertex moves were 59-85 px) | flag it; choose per seam between the old and the repaired layout | `seam_table.py` on both mosaics; per-seam questions | the seams where the old layout beat the repair are fixed |

### 3. Every round ends with crosscheck + hole-area metric

After every applied answer set, install or Translate rerun: `crosscheck_pairs.py` + `crosscheck_summary.py` on the new
layout, and the interior hole area (uncovered ds16 px inside the tissue; 515 went from 123k to 276k, which then had to
be checked as true gaps or not). No hole-area script here yet. Report both with the round.

**Misplacement is a distance, not an NCC drop.** Count clean pairs (best ≥ 0.40, best − second ≥ 0.10) more than 64 px
and more than 128 px (full res) from their best peak. Don't use "NCC at layout < best − 0.2": the ds4 peak is so
narrow that a normally relaxed layout (median 14 px off its peaks) fails it on about 930 of 1,734 pairs (RC3-v2 1231,
every layout including 2022). Accept a new layout when its counts are no worse than the old layout's.

**Every repair leaves `RepairNotes.md` in the section's folder** (James, q001367, 2026-12-10: "keep notes in that
section's folder with a summary of the corrections we performed. (Which tiles were removed, overlaps that were
problematic, etc...)"). Write it whenever a section's mosaic is repaired or recalculated, even when a batch ledger
also exists; it is the one file allowed beside the volume's normal-form data. Read it first when a section comes back.

### 4. Ranking methods

Compute is cheap (crosscheck of ~1800 tiles 2.5 min, `layout_merge_batch.py` 1-3 min); James's attention is the cost.
Rank methods, and judge a round, by:
1. James's attention: answers asked, and question churn (superseded or withdrawn questions: 147 had 19 answered and 55
   superseded, 515 24 answered and ~110 superseded, mostly from wrong question formats);
2. reruns (installs, Translate runs);
3. accuracy (seam and crosscheck metrics, hole area);
4. compute.

Lessons that follow (method reports):
- Classify flagged pairs as aligned / local fix / cross-tear before asking James; most "misplaced" pairs (far peak
  over 640 px) are false peaks on repeating texture or seams across tears. Cross-tear needs his placement, not a
  solver.
- One region per question with all its related pieces (half a region let him stack pieces; 825's r2 and r3 as
  separate questions put 11 pairs on the same body tiles). Go straight to breakdown from Translated.
- Relaxation (Translate with the ManualOffsets) after each manual round.
- Kept "no overlap" answers cut false links, and can split the translate graph (RC3v2 1506 r07, 2026-12-08: the
  largest translate group went from 851 to 402 tiles, the main matching block from 363 to 233, and the linked body
  stayed flat, 566 to 561; r06 had cost 14 answers for -5 body tiles). When the graph splits, or the body grows fewer
  than 10 tiles in two rounds, stop pair rounds: they only add edges inside groups. Ask one `layout_merge` across the
  translate groups instead (largest fixed, up to 7 movable multi-tile groups, boundary pairs history-checked), after
  any open layout question on those tiles is answered.
- A cut edge can give an automatic body tie two peaks (RC1_Crush 54, 2026-12-08: 38-35, peaks ~600 px apart). Ask
  James to place that piece as a `layout_merge` and don't apply the tie; his second placement (after he rejected
  the first) moved the piece +721 px from the layout. The whole section was rigid placement: body fixed, two pieces
  (11 and 4 tiles), one ManualOffsets row, `install_rescue.py --no-annotations --no-anchor` on the unpruned
  Stage → Translated_Stage → Grid chain. Volume-space ds16 block NCC to both neighbours beat the neighbour-to-neighbour
  control (0.353, 0.253 vs 0.151), so no re-registration was needed.
- After an install, run the rebuild stepwise (BuildTilePyramids → Assemble per level → AssembleTiles →
  CreateBlobFilter) when storage2 is busy: one chained Assemble lost 10 coarse tiles to EAGAIN beyond the write
  retry, and the stepwise rerun was clean (RC1_Crush 54).
- Measure before captioning an image (147's black blocks were uncovered gaps, not dark tiles).
- Check each candidate mosaic against its `annotation_transfer/Grid_new.mosaic` SHA before calling it the repair
  (75 and 510 had the wrong version picked once).

## Toolset

Scripts in [`scripts/`](scripts/) (run from there with `RESCUE_SECTION_DIR` and `RESCUE_FILTER` set). Stos scripts
(`rebrute_pairs.py`, `score_stos.py`, `pose_check.py`, `similarity.py`) moved to repair-section-registration.

| Script | Purpose | When |
|---|---|---|
| `rescue_images.py` | which filter to read and how (Leveled vs crushed Quantized) | imported by the others |
| `prepass_quantmean.py` | a crushed section's QuantMean filter (ds4/ds16 block means of the level-001 codes) | once per crushed section, before the crosscheck |
| `crosscheck_pairs.py` | masked NCC of every tile pair within 4 pitches (ds16; ds4 for QuantMean) -> TSV; Stage tiles the layout lacks are left out and listed (removed by James in pair_rounds answers, or other) | triage; end of every round |
| `crosscheck_summary.py` | median NCC at layout, poor edges, misplaced pairs, culprit tiles; the noise floor per overlap size and the triage counts (aligned, peak elsewhere, below the noise floor) | after each crosscheck |
| `tile_overlap_stats.py` | pairs overlapping > 15/25/50/90% | stacking check; after Translate |
| `prune_check.py` | Prune mosaic vs scores, flat tiles kept, old vs new prune | prune step |
| `rebuild_leveled_tiles.py` | Leveled tiles for tiles the old prune dropped | before translate/install |
| `retranslate.py` | Translate on the isolated copy with a report | after prune; after ManualOffsets |
| `place_tiles.py` | per-neighbour corrections; rigid group moves with the rest pinned | single tile off |
| `seam_table.py` | seam NCC before/after for a tile set | hard check of every move |
| `replace_tiles.py` | `plus` (add missing Prune tiles) and `solve` (re-place suspects above the noise floor) | full poor-edge check |
| `find_missing_tiles.py` | read-only: names the tiles the mosaics hold but the level lacks (a short import) and finds them in earlier imports of the same section, marking a hit USABLE only when its quantization and gains equal this filter's; installs nothing (James, 2026-12-31: warn, and look for the tiles) | an import left tiles out |
| `islands.py` | wide search for unresolved tiles; islands laid out below the section | after `solve` |
| `rotation_study.py` | detection-only rotation check for loose tiles (log-polar) | pass 2 study |
| `breakdown.py` | split into trusted fragments; propose merges; split a "not aligned" fragment; `seams`: cut where James marked | misjoined sections |
| `mosaic_parts.py` | connected parts of a layout (disconnected parts move on their own) | used by the builders |
| `pair_rounds.py` | adjacent tile-pair rounds -> ManualOffsets.csv | fragmented or misjoined sections |
| `seam_cuts.py` | experimental, first slice of the seam-cut process: cut low-score and loop-closure seams from the translate graph (dry run; `--write` a CSV copy with `seam cut` rows, `--question` a seam_cut batch, `apply` his answer); RC3 commands in its docstring. List every overlapping tile pair in `payload.pairs`, not only the translate graph's edges: on 1506, 1259 of 2787 overlaps were missing and James could not mark the wrong ones among them (the view now draws unlisted overlaps dashed grey, unscored, and marks cuts on them `unlisted: true`) | split translate groups (RC3-v2 1506) |
| `layout_merge_batch.py` | `layout_merge` questions (at most 8 multi-tile pieces); `apply`: answer -> scored ManualOffsets rows | a few fragments |
| `piece_overlap_batch.py` | `image_overlap` questions placing a piece on the main body | one piece |
| `tile_place_frames.py`, `render_context.py` | candidate frames and neighbourhood renders for "where does this tile go?" | `approve_images` questions |
| `review_page.py` | before/now/fixed seam review page | static review aid |
| `pyre_merge_pack.py` | per-piece images and identity `.stos` for Pyre | legacy; James rejected Pyre for placement |
| `refine_half.py`, `refine_mosaic.py` | grid refine of one half / a whole translated mosaic | rebuild the Grid after placement |
| `assemble_mosaic.py` | assemble a mosaic of the copy to PNG | before/after images |
| `detect_white_stripe.py` | screen sections for the white-stripe seam | triage of a volume |
| `remap_mosaic_points.py` | map annotation points old -> new mosaic | annotation transfer map |
| `install_rescue.py` | install and lock Translated/Grid (anchor, checks) | install |
| `backup_section.sh` | back up one section's channel before an install | install into a mirror |
| `remap_entry.py` | add a section to the batch annotation-remap folder | after every install |
| `review_kit/` (`build_questions.py`, `nudge_placement.py`, `envelope.py`) | review question builders (the client is installed separately) | see review-service-questions |
| `test_breakdown.py`, `test_layout_merge_batch.py`, `test_pair_rounds.py` | tests | after editing those scripts |

## Setup

Everything up to **Install** happens on an isolated copy under `C:\Temp\Nornir\<section>_retranslate\`.
Nothing in the volume changes until the result is proven and backed up. The standing rules apply:
[Questions-and-proving-fixes](../../rules/Questions-and-proving-fixes.mdc) (evidence before "fixed"),
[Shared-checkout-safety](../../rules/Shared-checkout-safety.mdc), and the line-ending rules for any file you commit.

Scripts are in [`scripts/`](scripts/). They read `RESCUE_SECTION_DIR` (the channel folder of the copy,
`<copy>\TEM\<section>\TEM`) and write beside it, and `RESCUE_FILTER`, the filter whose tile pyramid they read:
`Leveled` for a classic volume, `Quantized` for a crushed one (James, 2026-12-02: "The filter should be set by the
questioner, and it should know whether it is quantized or leveled"). There is no default. The scripts tell the two
apart from the tiles' `nornir_crush` PNG chunk (`scripts/rescue_images.py`): a crushed tile's codes are scaled to
0..255 by the section's largest code, code 0 counts as tissue (not padding), and pictures for people are stretched
by the section's own percentiles. Run Python as `venv\pyre314\Scripts\python.exe`.
`NORNIR_COMPUTATIONAL_LIBRARY=numpy` for refine and assemble (see Pitfalls). Long jobs: run them in the
background and wait on the log; they take minutes to tens of minutes.

## What the damage looks like

Section 1240: the tissue tore into two halves that moved apart, plus a white tear strip, black fold
wedges and a flat resin hole. Translate treated the tear-strip tiles as real tissue and scrunched them
onto each other (13 tile pairs overlapped by more than 50%); pruning left 77 dead tiles in and 33 live
tiles out; and no tile pair across the tear shares any tissue. Tiles on either side of a tear **cannot
be registered by correlation**; they need James's placement (`layout_merge`).

## Procedure

1. **Isolated copy.** `robocopy` the section folder to the scratch root, leaving out the full-resolution
   levels you do not need (`Raw8\TilePyramid\001,002`, `Leveled\TilePyramid\001,002`, `Registered_TEM`).
   ds4 tiles (`...\004`) are what translate and refine read. For the pipelines to run on the copy, give it a
   volume root `VolumeData.xml` (copy of the volume's) and a block `TEM\VolumeData.xml` holding only the
   section's `Section_Link`. Robocopy preserves the original dates, so a later "older than two weeks"
   temp cleanup will catch the copy: exclude it.
2. **Prune properly** (this was the first big win). The 2015 prune left both mistakes in:
   - Modern `image_stats.Prune` scores are the 2015 scores **times about 217** (1008..8032 instead of
     4.7..36). A stored cutoff of 10 therefore removes nothing, and a stored score file with the new
     cutoff removes everything. **Move the old `PruneScores_*` files aside** (not `Histogram_*`, that is the
     intensity histogram Leveled's contrast came from) so the pipeline regenerates them.
   - Pick the cutoff from the histogram: look for the empty valley between the blank-tile cluster and
     real tissue, then **look at the tiles on both sides** (Raw8 ds4) with the user. 1240: valley at
     1,535-1,710, but a kept tile at 2,416 and a cut tile at 1,920 put the line between them; 2200 (old
     10 on the new scale is 2,169) matched the user's judgement. Score-only does not catch every blank
     tile: add the **flat-tile rule** (intensity std below 8 over non-zero pixels on Leveled ds16).
     On RC3-v2 quantized sections the scores do not separate blank tiles from tissue (Build2, 2026-12-02): choose the
     tile set with a `prune` question.
   - `nornir-build SetPruneCutoff <volume> -Sections N -Channels TEM -Filters Raw8 -Value 2200`, then
     `nornir-build Prune <volume> -Sections N -Channels TEM -InputFilter Raw8 -Downsample 4 -DefaultThreshold 2200 -overlap 0.1`.
     Check that the written `Prune_Thr2200.0.mosaic` equals "score >= cutoff".
   - **The old prune dropped live tiles.** The 2015 mosaic held 33 tiles scoring below 10 and lacked 33
     scoring above (up to 29.9). Compare the tile set against the scores. Dropped tiles have no Leveled
     image. Rebuild them with `scripts/rebuild_leveled_tiles.py` (Raw8 level 1 through the section's
     min/max/gamma, then 2x shrink per level). Validate the method first on tiles that do have images:
     it matched RC2's within 1-2 grey levels, not bit-for-bit.
3. **Re-translate on the pruned set** (`scripts/retranslate.py <tag> Stage.mosaic`) with the section's own
   `Translated_Prune_Settings.json`. Extrema masking is on by default; leave it. Read the report: groups,
   matched groups, failed pairs, `needs_review`. A good result for a torn section is **two groups** (the two
   halves), no failed pairs, no joins flagged, and `scripts/tile_overlap_stats.py` showing no pair over 15%
   (nominal overlap is about 12%). Worse than that means tiles are being placed on each other: fix the prune
   first. 1240 went from 13 pairs over 50% to none just by pruning correctly, with no translate changes.
   **Nominal overlap differs by section.** 825 was recaptured with 20% overlap, so over 1,600 of its pairs are
   over 15% and only pairs over about 50% are suspect. Work out the section's own overlap from the Stage mosaic
   (tile pitch against tile size) or its capture notes before reading the threshold.
4. **Diagnose with an all-pairs NCC** (`scripts/crosscheck_pairs.py`, ds16 (ds4 for QuantMean), every pair within 4 stage
   pitches, about 39k pairs, 3-4 minutes on 16 cores). Run it with `CROSSCHECK_EXTREMA=1`.
   - Use a **masked** NCC defined from 300 px of overlap at ds16 and a variance floor, judged against the noise floor
     of its own overlap size (Triage step 8); without the
     floor flat regions return NCC far above 1.
   - Estimate the noise floor from pairs more than 12,000 px apart (their best peak is noise). Then
     "strong peaks that disagree with the layout" should be compared with the count the noise floor predicts:
     at 1240 they matched, so there was **no evidence** of far-displaced tiles.
   - Immediate-neighbour pairs scoring at or below 0.3 at the layout are the real problem tiles. At 1240
     all of them were tear-strip tiles; one pair (805/806, NCC 0.93 one tile pitch away from where the layout
     put it) was a true misplacement and was fixed by moving the tile.
   - Without extrema masking, large black or white regions produced spurious 0.99 matches (noise floor 0.69
     instead of 0.49). Always mask them.
   **Standard for every repair (user, 2026-11-05): the full poor-edge check.** Every tile whose edges correlate poorly
   where the layout puts them (half or more of its neighbour edges at NCC <= 0.3), and every tile in two or more
   misplaced pairs, is searched against **all** tiles within the radius, and re-placed when the evidence clears this
   section's own noise floor (`scripts/replace_tiles.py solve`: clusters of 2+ peaks above the far-pair 95th percentile,
   or a single peak 0.05 above the far-pair maximum). Repeating textures raise the floor a lot (section 11: far pairs
   p95 0.77, max 0.86), so never use fixed thresholds. Then re-run the cross-check on the result and compare. Tiles
   the evidence cannot place stay out (user: no unconfirmed fill tiles). Tile overlap is not a fault (Assemble keeps the
   pixels closest to a tile centre); judge only alignment.
   **Placement rules (user, 2026-11-05, after 515 and 1034; built into `replace_tiles.py solve`):**
   - **Settled tiles never move.** A tile whose edges with its immediate neighbours all correlate above the noise floor's
     p95 at the layout, and which is in no misplaced pair, is aligned; no far peak overrides that. Every other tile
     (poor edges, misplaced pairs, not placed) is a suspect and goes through the wide search.
   - **Short moves (under a quarter of the section's own pitch, measured from the crosscheck; ~900 px on RC2) need edge confirmation only:** two or more neighbours' peaks
     agreeing on the new place above the noise floor (or one very strong peak).
   - **Far moves need independent agreement:** three or more different tiles agreeing within the tolerance, each peak
     at least 0.05 above the floor's p95, or two agreeing tiles that confirm the new spot from opposite sides. Tiles
     confirmed earlier in the same solve count as support, not only tiles settled at the start (515 has only 492 of
     1,789 settled; requiring settled-only support blocked its correct 470-710 px moves of 1688, 1689, 2018, 621).
   - **Hard check:** a move is undone when the tile's median edge NCC at the new place, measured on the images, is lower
     than at the old place by more than 0.02 (515's tile 975 went from 0.72 to -0.15 on a "supported" far move).
   - **The solve makes no move under 128 px;** those corrections are left to the grid refine. ds16 peaks are too coarse
     for them: in 515, 15-70 px solve moves made 742 edges better and 693 worse (poor edges 170 -> 243).
   - Short-move estimates may come from neighbours that are themselves suspects (515's 1688: 1687 never settled because
     its tear-side neighbours are suspects too); far moves accept support only from settled or already-confirmed tiles.
   - Unresolved tiles: `scripts/islands.py` searches them against every tile (3+ settled tiles agreeing), then lays the
     rest out as islands (connected by confirmed mutual pairs) and singletons in rows below the section, and tries each
     island as one rigid group; it writes review mosaics only (1034: 217 unresolved under the first solve, 37 under the
     final rules, none placeable above the noise floor). 515's black holes came from single 0.93-0.95 peaks
     on fold/tear texture that threw tiles 2,000-7,000 px; 1034's group moves of 5,800-7,500 px were real (displaced
     torn tissue: edges rose from about 0.0-0.5 to 0.5-0.9 after the move).
   - **Coverage never decides placement.** A torn section can move during capture, leaving regions uncaptured (real
     holes) and others captured twice (duplicate tissue, often rotated). Do not add rules that keep or revert a tile
     because of the hole or overlap it creates; a strong match at a large overlap with a settled tile is a valid
     placement. crosscheck_pairs.py scores every offset from about 0.5% of a tile (300 px at ds16) up, large overlaps included: the `best_*` columns cover 4.6% and above as always, and the `small_*` columns and `layout_ncc_any` cover the smaller placements.
   - **Pass order:** pass 1 places loose tiles by translation only (wide search, high overlaps included). Pass 2, only
     for tiles still unplaced, tries rotation: log-polar (StosBrute path, `search_scale=False`, optional +/-5% scale
     only as an off-by-default fallback) against the tile's 2-4 nearest settled tiles, then NCC at that angle, accepted
     with the same multi-neighbour standard. Pass 2 is under study (`scripts/rotation_study.py`, detection only, writes
     no mosaic; log-polar costs 15-130 s per pair at ds8). The normal translate path never produces rotation; rotation
     is only ever for the repair path.
   - Memory: the workstation runs at its commit limit; set `MAX_PYTHON_THREADS=8` and start heavy jobs only with 20-25 GB
     of commit free. A MemoryError/1455 result is not real: wait and re-run.
5. **Refine each half on its own** (`scripts/refine_half.py left|right`): `RefineGridMosaic` with the Mosaic
   pipeline's grid settings (cell 128, mesh 8x8, 10 iterations, threshold 0.25, ds4). Merge the two results
   into one `Grid_*.mosaic` (disjoint tile sets). Both halves converged in 4 passes (mean displacement
   about 1.3-1.6 px down to 0.15-0.19). Large single-vertex shifts (up to 160 px) sat over blank regions
   (folds, white tear strip) and did not move the tissue; look at before/after crops before worrying.
6. **Review the assembled image** (`Assemble` at ds8/ds16 from the copy, or `tile_overlap_stats`) before
   installing. Put images on `Y:\Volumes\_nornir_work\<section>\` and give the `Y:` path: do not upload images to
   chat (30 MiB and 8000 px limits, and the user reads from another device). **Standard (user, 2026-11-04):**
   deliver a before/after pair at ds16: `before_Grid_2015_ds16.png` (the section's current production Grid) and
   `after_Grid_repaired_ds16.png`, both from `scripts/assemble_mosaic.py`.
7. **Annotations first (policy, set by the user 2026-11-04 for every repaired mosaic).** Before a repaired
   mosaic is installed, the section's annotations are rescued: their mosaic-space positions are mapped from the
   old mosaic coordinates to the new ones, through the tiles both mosaics share
   (`scripts/remap_mosaic_points.py`), and volume-space positions are recomputed afterwards from the
   volume transform. `install_rescue.py` enforces this: a real install needs `--annotation-rescue-report` (the
   `remap-from-tiles --dry-run` report below, `tiles.json.report.txt`) or `--no-annotations` after the user confirms
   the section has none. Order: `remap-to-tiles` (old mosaic) and the `--dry-run` against `Grid_new.mosaic`, then
   install with that report, then `remap-from-tiles` without `--dry-run`. The real report only exists after the
   install, so it cannot be the one install takes. `install_rescue.py` only checks that the file exists: read it
   first. The
   centre-tile anchor below is only a stopgap; with annotation rescue it is not needed and the mosaic can sit at
   its new coordinates.
   The mapping is `nornir_imageregistration.mosaic_remap.MosaicPointRemapper`: a point at old mosaic position p in
   tile t goes to `new_t.Transform(old_t.InverseTransform(p))` (`Transform` is tile pixels to mosaic,
   `InverseTransform` the reverse). Where tiles overlap it uses the closest-centre tile, as Assemble does. Each
   point comes back MAPPED, EXTRAPOLATED (inside a tile outline but off its image: warp edge) or NO_SHARED_TILE
   (no tile in both mosaics covers it; look at these by hand), plus an overlap disagreement: how far apart two
   overlapping tiles put the same point in the new mosaic, which exposes annotations drawn where the old mosaic
   was misregistered. On 1240 the sample round trip for MAPPED points was 0.20 px median. Run
   `scripts/remap_mosaic_points.py --sample` first when no annotation export exists yet. Decision (user, 2026-11-04): annotations are **not exported**. The mapping is applied in place by a
   VikingAU option / an Update-Volume-Positions-style tool (gRPC or WPF service) that, for one section, maps every
   location's mosaic geometry old mosaic -> tile pixel -> new mosaic through the saved `Grid_old.mosaic` and
   `Grid_new.mosaic` of the annotation transfer map (tiles do not change, so positions stay stable), then rewrites the
   volume cache under the default transform. Built as two Viking `VikingAU` verbs (review rights; same tile rule as
   `MosaicPointRemapper`):
   `VikingAU remap-to-tiles -v <VolumeXML url> -s <section> --mosaic Grid_old.mosaic -o tiles.json` (reads the server,
   writes every vertex as tile, x, y), then
   `VikingAU remap-from-tiles -v <url> -s <section> --mosaic Grid_new.mosaic -i tiles.json --dry-run` and, after reading
   `tiles.json.report.txt`, the same without `--dry-run`. A location with a vertex no shared tile covers, or edited
   after the export, is left unchanged and listed in the report. Follow Viking's `mosaic-annotation-remap` skill
   (`D:\src\git\Viking\.cursor\skills\mosaic-annotation-remap\SKILL.md`) for the checks, which mosaics to use, the
   report and undo.
   **Standard output of every repair (user, 2026-11-04): an annotation transfer map.** When a repaired mosaic is
   finished, whether or not it will be installed soon, build the map from the section's *current production*
   Translated and Grid mosaics (the old mosaics) to the repaired ones: keep a copy of both old mosaics next to the
   new ones (`Translated_old.mosaic`, `Grid_old.mosaic`), run `remap_mosaic_points.py <old> <new> --sample <prefix>`
   for each pair (add `--tile-shape H W` for the Translated pair: the section's full-size tile shape from its first
   tile's header, since translations carry no tile box), and deliver the folder `Y:\Volumes\_nornir_work\<section>\annotation_transfer\` with the old and new
   mosaics, the sample reports and a short `README.txt` (tile counts, shared tiles, points with no shared tile).
   Applying the map to real annotations later needs only those files. Do this before asking to install. The
   sample reports show the map is sound; `install_rescue.py --annotation-rescue-report` takes the VikingAU
   `--dry-run` report on the real annotations (above).
8. **Install in production** (needs the user's approval for the section, and step 7 done).
   1. Back up everything you will change to `Y:\_nornir_backups\RC2\<date>-section<N>-rescue\` with the same
      relative layout: the channel `VolumeData.xml` (and `.backup.xml`), `Stage`, `Prune_*`,
      `Translated_Prune_Max0.5.mosaic`, `Grid_*.mosaic`, `ChannelToVolume*`, `Raw8` prune files and metadata,
      `Leveled` and `Mask` metadata and `Images`. Verify sizes against the source.
   2. Generate the missing Leveled tiles in the volume at every level (new files only). Use a drive-letter path.
   3. Move the old `Raw8\PruneScores_*` files aside, then `SetPruneCutoff` and `Prune` as above.
   4. **Next rescue only: try a plain folder copy first, on one section** (James via the Dispatcher,
      2027-01-01, q002622). When the repaired copy was built by the pipeline from the same inputs as the target
      section and its coordinates did not move, copy the section folder, with its `VolumeData.xml`, into the
      volume. Then check three things: the next pipeline run does not rebuild the Grid, the node checksums
      match, and sample annotations sit on the same tissue. If all three hold, report it, so
      `install_rescue.py` can be cut down to the anchor and the annotation gate. Otherwise restore from the
      backup (step 1) and use `install_rescue.py`; report what failed.
      `scripts/install_rescue.py <volume> <section> <translated.mosaic> <grid.mosaic>` (try `--dry-run`
      first). It refuses a mosaic that uses a tile missing from the new Prune mosaic, **anchors the centre
      tile** (below), copies the files, re-points each node at its input's current checksum (`SetTransform`),
      recomputes checksums, and locks `Translated_Prune` and `Grid`.
   5. **Anchor the centre tile before anything is installed.** Annotations are stored in mosaic coordinates, so
      the new mosaic is shifted rigidly (every tile's target space translated by one vector) until the centre
      tile has the coordinates it has in the mosaic being replaced. Tile 0 is the centre tile for these
      montages; if tile 0 is not in both mosaics (pruned, or not placed) the script anchors on the common tile
      nearest the old mosaic's centre and says so. The shift is computed separately for Translated and Grid
      (each against its own predecessor), so both stay in the old frame; the mosaic origin is then usually not
      (0, 0). `--anchor-tile N` picks the tile, `--no-anchor` installs at the new coordinates.
      Always read the dry run first. Two things can make anchoring wrong:
      - **Negative coordinates.** `Assemble` draws from (0, 0) and keeps only the part at non-negative
        coordinates (`_warn_if_mosaic_origin_is_negative` in `tile.py`, limit -64 px). The script refuses when
        the shifted mosaic starts below that, unless `--allow-negative-origin` (cropped assembled images).
      - **Two pieces.** If the new translate places the halves differently from the old one, one anchor tile
        fixes only its own half; the other half's coordinates still differ from the old by the change in the
        relative offset. Section 1240: anchoring on tile 83 meant a shift of (-75,325, +224) px, putting
        the origin at (-75,325, 224) and the other half wrong anyway. The better solution is then to
        **translate the annotations from the old mosaic coordinates to the new** (one affine/rigid per piece,
        from matching tissue), and install at the new coordinates with `--no-anchor`. Ask the user which.
      Record in the section's repair notes which of the two was done: installing without the anchor leaves
      existing annotations displaced.
   6. `nornir-build Assemble <volume> -Sections N -Channels TEM -Downsample 8,16,32,64 -Filters Leveled -Transform Grid`.
      This also rebuilds the `Mask` images. Then regenerate `Blob` with the values `scripts/TEMAlign.sh`
      uses (they are not recorded in the metadata): `CreateBlobFilter <volume> -Sections N -Channels TEM
      -InputFilter Leveled -Levels 16,32,64 -OutputFilter Blob -Radius 9 -Median 7 -Max 3` (about 3 minutes
      for 1240). Back up the old `Blob\Images` first.
   7. Rehearse steps 3-6 on the copy first. The rehearsal on 1240 reproduced the same Prune checksum and node
      checksums as production.
9. **After install.** `ChannelToVolume_Untranslated` / `ChannelToVolume` and the section's stos files were
   built from the old Grid and are stale. Do not run `MosaicToVolume` or later steps blindly: they rewrite
   `ChannelToVolume.mosaic`. The user merges the two halves and registers the section to its neighbours in
   Pyre; slice-to-volume follows from that. Re-registering the section to its neighbours (stale pairs, hand fixes in
   `Grid32/Manual`, scoring poses) is [repair-section-registration](../repair-section-registration/SKILL.md).

## The body of an annotated section (James, 2026-12-28, q002548)

"The ground truth for the body is it is formed by the tiles that can retain the same coordinates as the original
.mosaic. So once you identify the largest layout of tiles that do not need to be adjusted, that identification needs to
flow through all subsequent steps." Use this when annotations sit on the section's installed mosaic.

1. **Identify it once, from the original mosaic** (the installed one the annotations were drawn on), before any repair
   step: the largest set of tiles joined by good overlaps at their original coordinates, so none of them needs to move.
2. **Write the tile list and the original mosaic's sha256 to `body_tiles.json`** in the rescue copy. Every later step
   (pair rounds, merge questions, placement, install) reads that list.
3. **The body keeps its original coordinates throughout.** Pieces are placed onto it. A placed piece is linked to the
   body and does not join the list: a body that grows with each merge drifts from the original.
   "Linked to the body" in `pair_rounds.py` is that wider group, counted afresh each round; it is not the body.
4. **Move pieces with `place_tiles.py apply`**, which pins every other tile. Translate relaxes all tiles together, so
   its output is a measurement of the pieces' offsets here, not the layout to install.
5. **Check before install:** each body tile's transform in the new mosaic equals the original's, after removing the
   one uniform whole-section shift when James chose one for the install (annotations then move by that shift). When a body tile turns
   out to need moving, take it off the list and check again from the original mosaic; the list only shrinks.

## Placement-only fixes and Pyre merge packs (user, 2026-11-20: no grid step in repairs)

- `scripts/place_tiles.py diagnose <layout> <tiles>` measures each tile against its neighbours within +-600 px, judging
  each score against the noise floor of its own overlap size when `CROSSCHECK_TSV` names the section's crosscheck TSV
  (otherwise a fixed 0.45);
  `apply <layout> <out> <plan.json>` moves groups rigidly, every other tile pinned: by the neighbours' agreed
  correction (2+ agreeing), or `"fixed"` to the offset a reference tile had in another layout (pairs the user says
  were right before; the group's first tile is the one matched). Section 11 (2026-11-21): the strip 29-31/47-49 above a
  crack and tile 148 went back to their 2015 offsets against 46 and 131. Check whether to move the small side or the
  large one from the per-tile displacement (new minus old) relative to each side of the crack.
- Pieces across a tear (no correlation) are never moved by guess: a tile or fragment inside one mosaic is an
  `image_overlap` or `layout_merge` question for James, never Pyre (James, 2026-12-02, q000280).
- Sections whose Grid names a Translated_Prune node the channel lacks (510, 1034): `install_rescue.py
  --create-translated-node` adds it (input Prune).
- `remap_mosaic_points.py` needs `NORNIR_COMPUTATIONAL_LIBRARY=numpy` (on CuPy, `mosaic_remap` hits an implicit
  CuPy-to-NumPy conversion).
- **Hard check every proposed move, including moves relayed from a review or a plan:** `scripts/seam_table.py <tiles>
  <before.mosaic> <after.mosaic>`. A move that fixes its own seam but breaks the tile's other seams is not evidence
  (515, 2026-11-21: all three proposed pair fixes did that); skip it and say why with the numbers.

## Read at the step that needs it

- **Before posting a mosaic question to James, or applying his answer:** [Review questions for mosaics](references/mosaic-review-questions.md).
- **Before installing a repair or writing `RepairNotes.md`:** [Installing a repair into RC2-mirror, and RepairNotes.md](references/install-and-notes.md).

## Check what was dropped at each stage

Compare tile sets Stage, Prune, Translated, Grid before deciding what is wrong. A drop can be correct (blank
tiles) or a fault. Section 75: Prune 782, Translated and Grid 627, so 155 tiles survived the prune and never
reached the translation. Section 152 (not damaged): Stage = Prune = Translated = 1,164 but Grid 1,158, six
low-texture tiles lost in the grid refine. A section like 152 needs only those tiles put back (re-run the grid
refine with them, or add them with their translation), not a full rescue. Pair each dropped tile with its prune
score and whether it has a Leveled image (`.cursor/skills/rescue-damaged-section/scripts` has no helper yet;
the comparison is a few lines over `MosaicFile.Load(...).ImageToTransformString` and the `PruneScores` file).

## Pitfalls met on 1240

- `RefineGridMosaic` on the default CuPy backend raises `Implicit conversion to a NumPy array is not allowed`
  in `_prewarp_tile_for_grid_refine` (CuPy array into SciPy `map_coordinates`). Use
  `NORNIR_COMPUTATIONAL_LIBRARY=numpy`. Not investigated; may affect pipeline runs.
- `ConvertImagesInDictGpu` drops one leading backslash of a UNC path. Use `Y:\...` or stage files locally.
- `CreateExtremaMask` summed region sizes over labels `0..nLabels-1`, so the last region was always masked
  however small. Fixed in `nornir-imageregistration` `d878af3`; tests in `tests/test_extrema_masking.py`.
- Stage mosaics have negative Y; `MosaicTileset.AssembleImage` renders from origin (0, 0), so assembling a
  stage mosaic returns a sliver. Assemble translated or grid mosaics.
- The prune pipeline reuses an existing score file whatever its scale. A stale scale gives "All tiles removed".
- Editing `Stage.mosaic` invalidates the Prune node's input checksum and the pipeline then cleans its data.
  In the volume, never edit `Stage.mosaic`; keep Stage original and express extra rules in the Prune mosaic.
  The 1240 flat-tile exclusion (tile 314) lives only in the translated and grid mosaics, so the installed
  Prune mosaic has one more tile than they do.
- `nornir-build` prints a spinner; filter output with `grep` for `Error|Traceback|Removed|Cleaning`.
- Brute-forcing a rotation between the two halves (`StosBrute`, log-polar, `search_scale=False`) gave scores at
  the noise level (1.6-1.7; real match 3-4) and inconsistent angles. Per-tile StosBrute on healthy pairs works
  (angle about 0, weight 2.5-3.7, about 8 s per pair at ds8) but is too slow to run broadly. Skip both.
- Do not stop a pair search early on a "good" score when the tile has a fold: a constant-width fold matches
  itself at many offsets.
- The workstation GPU also drives the display and is shared; keep one GPU job at a time.
