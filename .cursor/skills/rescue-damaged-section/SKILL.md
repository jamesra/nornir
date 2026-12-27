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
questions for mosaics" below. The build sessions' method reports behind the decision procedure are in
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
   4. `scripts/install_rescue.py <volume> <section> <translated.mosaic> <grid.mosaic>` (try `--dry-run`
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

## Installing a repair into RC2-mirror (dev container; one section, in order)

**Why we install into the mirror (James, 2026-11-19).** RC2-mirror accumulates repairs until James is ready and makes
it live; nothing is written to live RC2. Annotations are moved at go-live, not at install: the Viking session exports
each section's annotations through the OLD mosaic and writes them through the new one then. So an install does not
wait for the export, but the OLD Grid and Translated files and the backup must be kept until the remap is confirmed.
**Anchor.** The default for a mirror that accumulates repairs is to install unanchored (`install_rescue.py --no-anchor`).
Shifting the new mosaic so its centre tile keeps its old coordinates only mattered while annotations were going to
stay where they were; the remap handles any shift. On a live, annotated volume (RC1) the anchor is James's call:
read the `--dry-run` and show it to him (on a torn section one anchor fixes only one half, and a shift below zero
makes Assemble crop the image).
**Order used on RC1 54** (live volume): rescue copy; annotation transfer (old and new mosaics, remap); James's OK,
including unlocking the section; backup to `_nornir_backups`; `install_rescue.py` dry run, then install; post-install
(pyramid, Assemble 16/32/64 + Mask, AssembleTiles, Blob 16/32/64); neighbour scoring; alignment. The old files and
the backup stay until the remap is confirmed; rescue-folder copies are deleted only when James says (the
claude-transfer share is James-only too).
Whatever the install changes, the section's registrations to its neighbours become stale: re-register them once,
after all the section installs are settled, then run SliceToVolume once.

`NB="/opt/venv/bin/python /workspace/nornir-buildmanager/nornir_buildmanager/__main__.py"`,
`V=/storage4/RC2-mirror`, scripts from `scripts/`, `NORNIR_COMPUTATIONAL_LIBRARY=numpy` throughout.
1. Translated pair: if only the Grid changed, move the same tiles of the installed Translated by the same vectors.
2. Annotation map: copy the new pair to `<work>\section<NNNN>\annotation_transfer\{Grid,Translated}_new.mosaic` (keep
   the previous as `*_new_<tag>.mosaic`) and run `remap_mosaic_points.py <old> <new> --sample <prefix>` for each (`--tile-shape H W` for Translated).
3. `backup_section.sh $V <NNNN>` (refuses to overwrite; checks sizes).
4. Missing Leveled tiles: `RESCUE_PRODUCTION_SECTION_DIR=$V/TEM/<NNNN>/TEM RESCUE_MINMAX=<min,max> RESCUE_GAMMA=<g>
   rebuild_leveled_tiles.py $V/TEM/<NNNN>/TEM <tiles>`, with the values from `Leveled/VolumeData.xml`. James (#167,
   2026-11-21): rebuild Leveled tiles when the volume is not quantized; for quantized (crushed) volumes, build Leveled
   assembled images only if needed.
5. Prune: delete `Raw8/PruneScores_*` (they are in the backup), `$NB SetPruneCutoff ... -Value <c>`, `$NB Prune ...
   -DefaultThreshold <c>`; check the Prune mosaic equals the rescue copy's and holds every Grid tile.
6. `install_rescue.py $V <N> <translated> <grid> --annotation-rescue-report <tiles.json.report.txt> --no-anchor`
   (the VikingAU `remap-from-tiles --dry-run` report; run the real `remap-from-tiles` after this step)
   (`--create-translated-node` when the channel lacks Translated_Prune). Record the Grid's sha256.
7. `$NB -computational_library numpy Assemble ... && CreateBlobFilter ... && AssembleTiles ...` (step 8.6 values), in
   the background. **Run one pipeline at a time per volume:** parallel runs on the same volume collide on
   `StageTimings.json` and `VolumeData.xml.backup.xml` (CIFS lock, `BlockingIOError`), and the chain can stop after
   Assemble while still exiting 0. Grep the log for `Traceback` as well as the stage timings.
8. Verify: the mirror's `Leveled/Images/016` image against an `assemble_mosaic.py` render of the new Grid (mean
   absolute difference about 1.5 grey levels, against more than 2.5 for the old Grid).
9. `remap_entry.py <batch remap folder> /storage4/RC2 $V <N> "<note>"`, notes in the section's `REVIEW.md`, review
   page with `review_page.py <spec.json>` under `/storage4/MosaicRecovery/RC2/<N>/` (served as
   http://rogue1.codepharm.net/MosaicRecovery/RC2/<N>/...), then report: sha, backup path, review URL.
10. Re-register the section's pairs to its neighbours, then SliceToVolume:
    [repair-section-registration](../repair-section-registration/SKILL.md).

## RepairNotes.md: the notes and the accepted files of a section

Each section under repair has two records, each with one job:

| Record | Holds | Maintained by |
|---|---|---|
| Channel `VolumeData.xml` | The live state of the transform nodes: path, content `Checksum`, input chain (`InputTransform`, `InputTransformChecksum`), `Locked`, dates, `cmd`, manual-offsets checksum, prune threshold, filter and tileset links | the pipeline and `install_rescue.py`, automatically |
| `RepairNotes.md` (in `<work>\section<NNNN>\`) | The story of the repair in words, and the table of accepted files with their SHA-256 | the repairing session; `scripts/repair_manifest.py` rewrites the table |

`RepairNotes.md` is the one file a section keeps beside its normal-form data (James, q001367). It has two parts:
- **Notes:** which tiles were removed, which overlaps were problematic, which methods were tried and which worked.
- **Accepted files:** a table inside a marked block, with the acceptance, each file's SHA-256, what it replaced and where it was installed.

**What the table holds**
1. The acceptance: who accepted, on which question id and date, and why (James's answer or the deciding metric).
2. Every accepted file, including the ones that are not transform nodes: `manual-offsets` (`Translated_*_ManualOffsets.csv`), `settings` (`Translated_*_Settings.json`), `annotation-old` (Grid_old and Translated_old for the remap), `stos-manual` (GridM16/Manual, StosBrute64/Manual), `overlay` (About.xml, 131 taurine), `gain-table`, and the three node files `translated`, `grid`, `prune` as accepted before install.
3. The file's SHA-256 as accepted, so an install uses exactly the file James approved even though many variants (`Grid_v3`, `Grid_v4`, `Grid_final`) sit in the rescue copy.
4. What each file replaced (the old Grid's hash) and where and when it was installed.
5. Known gaps, for example tiles placed at their 2015 position and not confirmed by correlation.

**How it is kept**
- A file is authoritative when it is in the table. The other files in the rescue copy are candidates; they are deleted, not backed up (`repair_manifest.py unlisted` lists them; delete by exact path).
- The pre-install backup of the OLD installed files (`backup_section.sh`) stays until the annotation remap is confirmed, then it is deleted too.
- Derived outputs (Tileset, TilePyramid, Mask, Blob, assembled images) are rebuilt by the pipeline and stay out of the table; the "pixels are right" checks cover them.
- Whenever an accepted file changes, `repair_manifest.py update` rehashes it, so the table matches the file.
- Before an install: `repair_manifest.py verify <RepairNotes.md>`. A missing file or a hash mismatch stops the install.
- After an install: `repair_manifest.py verify <RepairNotes.md> --xml <channel VolumeData.xml>` prints `installed` for each node file whose XML `Checksum` equals nornir's checksum of the accepted file, so the XML stays the single record of node state. Write the installed Grid's SHA-256 and the date on the `Installed in:` line.

**Layout**
```markdown
# Section 0075 repair notes
(the story: tiles removed, problematic overlaps, methods tried)

## Accepted files
Base: Y:\Volumes\_nornir_work\rescue_rc2\TEM\0075\TEM
Accepted by: James, rc2-75 q000123, 2026-12-01 (what he approved)
Installed in: RC2-mirror, 2026-12-02, Grid sha256 <first 12>
<!-- repair-files:begin -->
| File | Role | SHA-256 | Updated | Why |
|---|---|---|---|---|
| Grid_v4.mosaic | grid | ... | 2026-12-01 | 655 tiles; the 120 unconfirmed fill tiles left out (James 11-05) |
<!-- repair-files:end -->

## Known gaps
```
`scripts/repair_manifest.py` (stdlib; the XML check needs the nornir venv) rewrites only the table block and keeps the file's own line endings: `init <RepairNotes.md> --base <folder>` adds the empty block to an existing notes file, `add <RepairNotes.md> <file> --role grid --why "..."`, `update <RepairNotes.md> [file ...]`, `verify <RepairNotes.md> [--role R] [--installed ROLE=PATH] [--xml <channel VolumeData.xml>]` (exit 1 on MISSING or MISMATCH), `unlisted <RepairNotes.md> <folder>`. Tested on a throwaway section with Windows line endings, and the XML check on section 22 (`installed` in RC2-mirror, `NOT INSTALLED` in live RC2).

## Review questions for mosaics

How to ask James, the question types, what each answer means, nudging placements, and the build / submit / answers /
applied / finalize procedure: [review-service-questions](../review-service-questions/SKILL.md). The rules below are
specific to mosaics. Section-pair (`.stos`) questions, the Pyre task included, are in
[repair-section-registration](../repair-section-registration/SKILL.md).

- **Tile placement questions use the translated layout, never Grid** (James, 2026-12-02, q000410/q000411: "We
  should never use grid for these question related to translating a tile into position"). `image_overlap`,
  `layout_merge` and candidate frames render from the rigid Translated layout (Assemble/render with
  `Translated_*.mosaic`), so every tile is one rigid piece. Apply the answer as a rigid move of those tiles in the
  Translated layout, then re-run refine to rebuild the Grid.
- **What James placed is fixed input; never ask it again** (James, 2026-12-08: "Once I set the offset I should not be
  asked again. It is fine if relaxation nudges it in the final output mosaic later"). Every tile pair he placed or
  answered "no overlap", and every piece he placed (`image_overlap` piece, `layout_merge`), goes into the section's
  ManualOffsets CSV as rows at once, and every later round, layout and question starts from it. Neither a layout nor a
  relaxation that moved the tiles is a reason to ask again. A piece answer becomes rows on every overlapping pair across
  the piece's edge, scored as for kept pieces. Before posting, check each question against his earlier answers,
  pieces included. A `layout_merge` piece must not split what his answers already join: join those tiles into one
  piece, or leave out a piece his answer ties to another. Re-ask only when the pair's images changed (a reimport),
  and then say so in the question and start from his earlier offset.
- **"No overlap" answers are kept too** (James, 2026-12-08: "I want those kept _unless_ a new layout relaxation shows
  there should be overlap"). A pair's "no overlap", or a piece's (every Stage pair across its edge), becomes a
  `nan nan no overlap` CSV row and is never asked again. Leave out only the edge pairs that he answered again later.
  A pair he placed at any time keeps the placement over any "no overlap", earlier or later (James, Dispatcher #252:
  "If I gave a placement once, and no overlap another time, use the placement, otherwise newer placement is fine").
  The single exception is a relaxed layout built after his answer that puts the two tiles in overlap that matches:
  crosscheck `ncc_at_layout` passes the section's calibrated threshold. Overlap alone isn't enough, because Translate
  places tiles near their Stage neighbours whatever the rows say. Then re-ask with the text "you answered no overlap
  in qNNN; the relaxed layout overlaps them by H x W px and the texture matches (NCC n)", starting at the layout.
- **A tile fits partly in each candidate place, or two layouts (e.g. installed and first repair) are each partly
  right**, and only a few multi-tile fragments are involved (at most 8 movable, no single tiles; anything bigger goes
  to adjacent-pair rounds below): `layout_merge`, not a "which place" question (James, 2026-12-02: the merge of the tiles underneath is
  wrong, and that is what he fixes). Split the region into its rigid fragments (tile groups that are right among
  themselves in either layout); `pieces` = one transparent PNG per fragment with `start` = its origin in the
  installed layout, `fixed: true` on the main body; `versions` = each layout's fragment origins; `focus` = the tile
  that raised it. `placed` gives every fragment's origin: move each fragment's layout tiles by (answer −
  layout_origin), then re-run refine. `no overlap` (James, 2026-12-05, q000874): no movable piece shares tissue with the fixed body or
  another piece; write no join rows, leave them where they are, and don't ask again. In a `placed` answer, `groups`
  also holds pieces that merely touch a piece he moved where he left it; only `grouped` is his own Group selected.
  Score a derived pair (masked NCC) before writing its rows, and drop it when the overlap does not match (RC3 1619
  q000875: f040 sat next to the moved f028, NCC −0.03 to 0.10 on every overlap). Withdraw any open `approve_images` tile-place question it replaces (`supersedes`).
  Builder: `scripts/layout_merge_batch.py <spec.json>` (spec in its docstring: regions of pieces with `tiles`,
  `fixed`, `offset`; `versions` as moves; `focus`); it writes batch.json for `review_client.py submit` and
  pieces.json with each piece's `layout_origin`, so move = answer origin − layout_origin. It refuses a region with
  more than 8 movable pieces or any single-tile movable piece (after splitting disconnected parts) and points to
  `pair_rounds.py`.
  Apply: `layout_merge_batch.py apply <pieces.json> <answers> <offsets.csv> [<region> ...]` (relay answers JSON or
  `review_client.py answers` lines) writes "James qNNN (layout_merge A-B)" ManualOffsets rows for the overlapping tile
  pairs between `moved` (+ his `grouped`) pieces and the fixed or other moved ones, never the derived `groups`;
  replaces that question's earlier rows, leaves other rows alone, and scores each row (masked NCC, best within
  ±400 px), warning when a piece pair is all under the calibrated threshold. A movable piece he left where the
  question put it is kept: its overlap rows ("layout_merge kept A-B") are written only where they reach the
  threshold, so an unmoved piece's place counts as confirmed only where the tissue matches (RC3-v2 1506 q000951: he
  moved body_2 and left p001 at r05, the place he was asked to check; a version answer that moves nothing reads the
  same). Rules in its docstring.
- **Place one piece on the main body** (one tile or a fragment): `image_overlap` (rules in the shared skill);
  builder `scripts/piece_overlap_batch.py <spec.json>`.
- **Which tiles a section keeps** (prune; James, 2026-12-02, q000232: a prune question is its own type): `prune`.
  `tiles` = every Stage tile {id, x, y, w, h in full-res stage px, score from PruneScores, image = its Quantized
  016 tile}, or one `layout` image of the whole Stage under them; `presets` = the candidate sets (legacy, current
  Prune_Thr400 with its `threshold`, all) as {value, label, kept}. He slides the threshold along the score
  histogram and taps tiles to toggle them. The answer `kept` gives `data.kept` (the final tile ids), `threshold`
  (null after a preset without one), `preset` and `toggled` (ids he set by hand). Install that tile set as the
  section's prune result and re-run from there; never compose tile sets in `approve_images` frames.
- **Disconnected parts always move on their own (hard rule)** (James, 2026-12-02: "I 100% need a rule that
  disconnected portions of a .mosaic (not overlapping layouts) are always movable independently in the views"):
  tiles that do not overlap the rest of their piece or body in the layout are a separate part, and every part is a
  separate movable piece in the question. Only the largest part of the body is fixed. The builders do this
  (`scripts/mosaic_parts.py`): `layout_merge_batch.py` splits every piece and the fixed body into parts, and
  `piece_overlap_batch.py` sends a piece to `layout_merge_spec.json` instead of an image_overlap question when B or A
  has more than one part. Never post a question that moves several disconnected parts as one image.
- **One layout question per section** (James, 2026-12-03: "There should only be one, with all accumulated layouts
  that need manual alignment"; 1506 and 516 had 7 each): when a section's open pieces fit a small layout question (at
  most 8 movable pieces, each of several tiles), put them all into a single `layout_merge` question, superseding the
  section's open layout and piece questions; a new round replaces it, never adds a second one beside it. **A bigger
  merge is never one layout question** (James, 2026-12-03, on q000645: "too many tiles to align ... Don't show the
  question type above with a large number of individual tiles. It is too hard for me to get all of the offsets
  balanced with all neighbors"): it goes to adjacent-pair rounds (below), and so does any single loose tile.
- **Which pairs James is asked about.** Three numbers appear in this section and only the first decides that:
  1. *Accepted without asking, checked after registration:* a clean pair (best >= 0.40 and best - second >= 0.10), or
     a pair whose peak agrees with the layout (within `breakdown.MAX_PEAK_SHIFT` of it, best >= 0.50). James, RC1
     repair, 2026-12-27: "1. Yes" to each. He has not said whether this holds for every repair: ask him at the start
     of another one until he does.
  2. *Trust floor* (the placement null's p99, never below 0.5): which joins hold a fragment together. A pair below it
     is not proven; it is not bad.
  3. *Peak-start bar* (the best-over-map null's p99): whether a question opens at the peak or at the Stage position.
     It says nothing about whether the pair is right.
  A pair that is neither clean nor in agreement, and is needed to connect a fragment, is asked. After registration, a
  pair more than 150 px from its accepted offset, or below the trust floor, goes back to James (the RC1 session's
  check; PROVISIONAL, not surveyed). Report how many far pairs pass the clean test: they are its false positives
  (RC1 0120: 480 of 34,234, 1.4%).
- **Adjacent-pair rounds for misjoined or fragmented sections** (James, 2026-12-03: "broken down into adjacent pairs.
  Keep collecting offsets (or no overlaps) until you can build a relaxation grid that is run as part of the
  translation step"). `scripts/pair_rounds.py` (rules and config in its docstring) asks two-tile `image_overlap`
  questions about Stage neighbours (no diagonals) across the boundaries between fragments (once a boundary has a
  placed pair, the pairs that overlap with that placement applied, start "joined"), and turns the answers into
  the section's `<OutputTransform>_ManualOffsets.csv` (e.g. `Translated_Prune_ManualOffsets.csv`), which the Translate
  pipeline reads: a placed pair is a known offset (10x weight in the relaxation), a "no overlap" pair is the row
  `A B nan nan no overlap`, and translate drops that pair's measured offset. Changing the CSV changes its checksum, so
  the next Translate rebuilds the mosaic.
  1. `crosscheck_pairs.py` on the current Translated layout; optionally `breakdown.py split` (fragments.json).
  2. `pair_rounds.py plan <config.json>` (with `RESCUE_SECTION_DIR` / `RESCUE_FILTER` set as for crosscheck, so it
     can phase-correlate): the next round (at most 24 pairs). Every fragment not linked to the main body gets
     evenly spaced independent pairs (no shared tile) on one boundary, a single tile 1; versions `stage`,
     `phase correlation <NCC>` and `layout` (only when the layout overlaps the two tiles). Then
     `build_questions.py <out>/round_NN.spec.json` and `review_client.py submit <out>/round_NN`.
     plan reads the review site's answer history first (James, 2026-12-08; `REVIEW_KIT_URL`, stops if unreadable): it
     never asks a pair he answered, or one crossing a piece he placed; carries answers missing from the CSV into the
     answers file; holds a stale piece placement, or a single derived row, under newer answers for James; leaves a
     pair an open question asks waiting on it, and carries no rows of an answer an open question re-asks; re-asks
     pairs whose tiles were reimported from his offset; and prints those counts. Rules: `pair_rounds.py` docstring, "Answer history first".
     It keeps every "no overlap" (a piece's covers its Stage edge pairs) as `nan nan` rows, re-asking one only when
     a layout newer than the answer overlaps the tiles and `ncc_at_layout` passes the calibrated threshold; honours
     pairs the answers file marks `"held"`; and prints one decision line per piece-edge pair (with its px off the
     layout). An open pair re-ask makes only its pair wait; an overlap above 80% of a tile is flagged "possible duplicate".
  3. `review_client.py answers --batch <batch>-rNN > answers.jsonl`, then `pair_rounds.py collect <config.json>
     answers.jsonl` (placed or version → offset; no overlap; remove → the tile is left out; unsure and the rest are
     asked again later, at most twice). Read every note it prints.
  4. `pair_rounds.py offsets <config.json>` writes the CSV (rows it wrote before are rewritten; hand rows stay).
  5. Re-run Translate through the pipeline (`nornir-build` on the copy), crosscheck the new layout, and go back to 2.
     `pair_rounds.py status <config.json>` says how many tiles are linked to the body, which groups are open, and
     "ready: rerun Translate, then crosscheck" once every tile is linked.
  Groups with nothing left to ask are listed as stuck: prune or remove them, or one small `layout_merge` question if
  they are multi-tile.

  **Start, spacing and settling** (James, 2026-12-03: "I'd like it if for pairs, phase correlation could be run and
  the suggested offset be the starting point. Run with no limits on min overlap or max overlap"; "If the phase
  correlation is not reasonably higher than stage placement in terms of the overall phase correlation scores of the
  mosaic, then use stage placement when prompting for pairs"; "Large fragments accumulate warping errors that mean two
  attachments at opposite ends can vary widely. We probably want a selection of evenly spaced attachments to feed
  into the relaxation algorithm to distribute the error across many tiles instead of a single overlap"). Each asked
  pair is phase-correlated at the crosscheck's ds (16; 4 for QuantMean) (nornir's FFT phase correlation, no overlap limits), and the peak and the Stage
  offset are scored with crosscheck's masked NCC. The question starts at the peak only when its NCC clears the
  section's trust threshold for its overlap and beats stage by the section's margin (null p99 minus null median of
  that bin, at least 0.1; RC2 1240: 0.22-0.28); otherwise at stage, and the description says which and why. A layout
  that puts the tiles far apart is not shown (q000652, RC3 1506: the layout start (-6998, -6252) put 654 and 655 far
  apart; stage (-3604, 0) was right). A boundary gets about one pair per 4 tiles along it (2-6), spread by
  farthest-point sampling, the clearest pair at each spot. It is settled with 2 answers when they agree within 150
  px, with 3+ when every answer lies within 150 px of the linear trend of the others along the boundary (a smooth
  warp is fine; an outlier is not, and gets one more pair beside it). Every answer stays its own ManualOffsets row, so
  translate's relaxation spreads the error. Rules and numbers: `pair_rounds.py` docstring.

  **Trust is calibrated per section.** `crosscheck_pairs.py` writes `stage_dist`; pairs more than 1.5 Stage pitches
  apart never overlapped, so they are the section's null. Trust asks whether the NCC at the layout's placement is
  high enough, so its null is each far pair scored at a near pair's layout offset (`null_ncc`, `null_frac`), not the
  far pairs' best over the whole NCC map (`best_ncc`): that is a maximum over every placement and sits far higher
  (RC3-v2 1506, crushed: best p99 0.82, which 5 of James's 19 placements cleared, and breakdown left 726 single
  tiles of 868; at join placements the far pairs reach p99 0.33 on 1619 and 0.68 on 1506's smooth tiles). `breakdown.py` and `pair_rounds.py` trust a join only at or above the placement null's p99
  for its overlap_frac (bins <0.07, 0.07-0.10, 0.10-0.15, >=0.15, never below 0.5), and print which rule they used.
  The best-over-the-map null still gates pair_rounds' phase-correlation start and breakdown's proposals, whose peaks
  may lie anywhere. A TSV without `null_ncc` (before 2026-12-05, or RC3's `crosscheck_peak2_local.py`) trusts at the
  fixed 0.5: rerun `crosscheck_pairs.py`. Each round, read `pair_rounds.py status`'s calibration line: James's placements
  should sit high in the null, and any 'no overlap' answer on a trusted join means the rule is too loose. Investigate
  that before the next round. `calibrate.py <config.json>` gives the full table; set
  `RESCUE_SECTION_DIR`/`RESCUE_FILTER` to score placements the layout doesn't match yet.
- **Breakdown loop for misjoined sections** (James, 2026-12-02: "a consistent approach, one that continues to break
  down the problem until we can start rebuilding, with as much automation help as possible without introducing
  mistakes"). `scripts/breakdown.py` (rules in its docstring):
  1. `crosscheck_pairs.py` on the current layout (on a section whose translate is unusable, start from the best
     earlier layout, e.g. a 2022 Translated_Prune, plus Stage for the rest, as RC3 did for 1619).
  2. `breakdown.py split <tsv> fragments.json`: fragments = groups of links: trusted joins (strong peak, layout
     scores as well, peak on the layout) and James's placed ManualOffsets rows that the layout honours (layout offset
     within 150 px of the row). It prints placed rows the layout does not honour; they stay untrusted. "nan nan" rows
     (no overlap, cuts) are never links. The CSV is the pair_rounds config's `offsets_csv`, else
     `RESCUE_SECTION_DIR/Translated_Prune_ManualOffsets.csv`. On RC3-v2 1619 trust alone scattered the seed's 99-tile
     body over 18 fragments (body 41); with his 170 placed rows the body is 73 (2026-12-05).
  3. `breakdown.py propose <tsv> fragments.json proposals.json`: merges that two or more strong joins agree on and
     none contradicts. Never apply them unasked.
  4. A few multi-tile fragments (at most 8 movable, no single tiles): one `layout_merge_batch.py` question, the largest
     fragment fixed, the others movable, the proposals as a version "automatic" next to "layout", so a right proposal
     is one click. More fragments or loose tiles: adjacent-pair rounds (`pair_rounds.py`, above) into
     ManualOffsets.csv and Translate, instead.
  5. Apply his `placed` / `version` answer (or re-run Translate with the new offsets), then go back to 1 with the new
     layout.
  6. "not aligned" on a fragment (or `unsure` saying part of it is wrong): `breakdown.py split <tsv> fragments.json
     <name>` halves it at its weakest joins (no part keeps over half its tiles: a binary search for the
     bad seams). In the next round's question all its parts are movable except one anchor: the part his note says
     is right, else the largest.
     A single tile cannot be misjoined, so the loop always ends; a single tile goes to the pair rounds.
     When his answer shows where it is wrong (the question's region, or bad-seam marks: `data.marks[].tiles`), pass
     those tiles instead: `breakdown.py split <tsv> fragments.json f002:55,56,87` cuts only the links touching
     them and leaves the rest whole (James, 2026-12-03). Don't keep a marked join because it scores well: he saw it wrong.
     A fragment's links are all its neighbour pairs (layout or Stage, no diagonals), not only trusted joins: its
     membership says its tiles are right together. So cutting a few `a-b` joins usually leaves it one fragment (the
     `nan` rows still drop those offsets); a real cut needs a line across it. Breakdown finds the Stage mosaic in a
     pair_rounds config naming the TSV, or `RESCUE_SECTION_DIR/Stage.mosaic`, and fills `stage_dist` from it.
  7. "Cut at marks and redo" (`approve_images` `cut`, or marks/lines on `needs work`; James, 2026-12-03, q000702):
     save the question (`curl <server>/api/questions/<qid>` or an `answers --context` line) and run
     `breakdown.py seams <tsv> fragments.json <answer.json>`. It cuts `data.cuts` (his marks' two nearest tiles and
     the neighbour joins his lines cross, resolved by the page) plus every crosscheck join whose centre segment
     crosses a line, prints the `split` targets (`f001:9-10,28-45`: joins; `split` takes `a-b` items as well as tile
     numbers) and the ManualOffsets rows `a b nan nan` (comment `cut by James qNNN`): add those so Translate drops
     the measured offsets, then redo translate, relax and grid-refine on the pieces. A line that crosses no join is
     reported and cuts nothing. The frames need `tile_centres` (build_questions.py frame `"mosaic"`).
  Same rules for every section; report each round as open fragments, largest sizes and proposals accepted.
- **After a `mismerge` answer** (James, 2026-12-02: "I'd like a follow up where I manually place the overlapping
  tiles, then you generate a new translate layout. While this is happening, remove other questions I have not
  answered that are likely involved in the mis-merge and will possibly be fixed by the new layout."):
  0. Better: give candidate questions `payload.seams` (each seam between two tiles: `label` "886|899", `point` its
     middle in full-res frame [y, x], `frame` when it differs per candidate, `a`/`b` the two tiles' frames, `start`
     their current offset). Then his marks open a placement per seam on the page (item 101, 2026-12-02) and the
     `mismerge` answer carries `placements` [{seam, answer, transform}]; re-translate from those (step 3).
  1. Without `seams`: post one `image_overlap` per marked seam (the two tiles, with `hires`), `parent` = the mismerge question.
     Map each mark to the nearest seam between two tiles in that frame. Older candidate questions have no marks;
     there, take the edges from his note ("top edge", "bottom left").
  2. Withdraw the open questions in that region that the new layout will redo, and say which ones in the follow-ups'
     description.
  3. Re-translate with his placements fixed. Then ask again about the region's seams on the new layout.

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

## Record of the 1240 run (2026-11-04)

Prune cutoff 2200 plus the flat-tile rule; 1,363 tiles of 1,441. Translated: two groups (699 and 664),
0 failed pairs, median NCC 0.914, no overlaps over 15%. Grid: both halves converged. Installed and locked
in `RC2\TEM\1240\TEM\` **at the new coordinates, not anchored** (that run predates the anchor step; a dry run
of the anchor afterwards gave a shift of -75,325 px in Y, so annotations on 1240 would need to be translated
from the old mosaic coordinates); backup in `Y:\_nornir_backups\RC2\2026-11-04-section1240-rescue\`; working files
and images in `Y:\Volumes\_nornir_work\section1240\`. `Blob` regenerated at levels 16/32/64 with the TEMAlign values.
Open: manual merge of the two halves in Pyre, stos to the neighbours (a manual StosBrute, so the Blob images
matter less).
