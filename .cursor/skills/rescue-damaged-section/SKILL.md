---
name: rescue-damaged-section
description: >-
  Rebuild the mosaic of a damaged section (torn, folded, tissue moved so tiles stop overlapping)
  without touching production until the result is proven: isolated copy, a prune that actually
  drops blank tiles, translate and per-half grid refine, diagnostics that separate real
  displacement from noise, then install and lock the result as the section's transforms in the
  volume and re-assemble its images for manual registration in Pyre. Worked example: RC2 section
  1240 ("bad tear in section", 2026-11-04). Use when a section's Translated/Grid mosaic has tiles
  piled up or scattered, large dark folds or white tear regions, or the user asks to rescue a
  damaged mosaic.
---

# Rescue a damaged section's mosaic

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
be registered by correlation**; plan on a manual merge in Pyre.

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
4. **Diagnose with an all-pairs NCC** (`scripts/crosscheck_pairs.py`, ds16, every pair within 4 stage
   pitches, about 39k pairs, 3-4 minutes on 16 cores). Run it with `CROSSCHECK_EXTREMA=1`.
   - Use a **masked** NCC with a minimum overlap (3,000 px at ds16) and a variance floor; without the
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
   - **Short moves (under a quarter pitch, ~900 px) need edge confirmation only:** two or more neighbours' peaks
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
     placement. crosscheck_pairs.py scores every offset with at least 3,000 px of overlap, large overlaps included.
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
   report that script writes) or `--no-annotations` after the user confirms the section has none. The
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
   for each pair, and deliver the folder `Y:\Volumes\_nornir_work\<section>\annotation_transfer\` with the old and new
   mosaics, the sample reports and a short `README.txt` (tile counts, shared tiles, points with no shared tile).
   Applying the map to real annotations later needs only those files. Do this before asking to install; the
   report is what `install_rescue.py --annotation-rescue-report` takes once real annotations have been mapped.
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
   Pyre; slice-to-volume follows from that.

## Placement-only fixes and Pyre merge packs (user, 2026-11-20: no grid step in repairs)

- `scripts/place_tiles.py diagnose <layout> <tiles>` measures each tile against its neighbours within +-600 px;
  `apply <layout> <out> <plan.json>` moves groups rigidly, every other tile pinned: by the neighbours' agreed
  correction (2+ agreeing), or `"fixed"` to the offset a reference tile had in another layout (pairs the user says
  were right before; the group's first tile is the one matched). Section 11 (2026-11-21): the strip 29-31/47-49 above a
  crack and tile 148 went back to their 2015 offsets against 46 and 131. Check whether to move the small side or the
  large one from the per-tile displacement (new minus old) relative to each side of the crack.
- `scripts/pyre_merge_pack.py <layout> 8 <out> pieceB=<tiles> ...` writes main.png and one image per loose piece on one
  canvas (mosaic origin, as Assemble draws), masks, and an identity rigid `.stos` per piece, for the user to align in
  Pyre. Pieces across a tear (no correlation) go here instead of being moved by guess.
- Sections whose Grid names a Translated_Prune node the channel lacks (510, 1034): `install_rescue.py
  --create-translated-node` adds it (input Prune).
- `remap_mosaic_points.py` needs `NORNIR_COMPUTATIONAL_LIBRARY=numpy` (on CuPy, `mosaic_remap` hits an implicit
  CuPy-to-NumPy conversion).
- **Hard check every proposed move, including moves relayed from a review or a plan:** `scripts/seam_table.py <tiles>
  <before.mosaic> <after.mosaic>`. A move that fixes its own seam but breaks the tile's other seams is not evidence
  (515, 2026-11-21: all three proposed pair fixes did that); skip it and say why with the numbers.

## Installing a repair into RC2-mirror (dev container; one section, in order)

`NB="/opt/venv/bin/python /workspace/nornir-buildmanager/nornir_buildmanager/__main__.py"`,
`V=/storage4/RC2-mirror`, scripts from `scripts/`, `NORNIR_COMPUTATIONAL_LIBRARY=numpy` throughout.
1. Translated pair: if only the Grid changed, move the same tiles of the installed Translated by the same vectors.
2. Annotation map: copy the new pair to `<work>\section<NNNN>\annotation_transfer\{Grid,Translated}_new.mosaic` (keep
   the previous as `*_new_<tag>.mosaic`) and run `remap_mosaic_points.py <old> <new> --sample <prefix>` for each.
3. `backup_section.sh $V <NNNN>` (refuses to overwrite; checks sizes).
4. Missing Leveled tiles: `RESCUE_PRODUCTION_SECTION_DIR=$V/TEM/<NNNN>/TEM RESCUE_MINMAX=<min,max> RESCUE_GAMMA=<g>
   rebuild_leveled_tiles.py $V/TEM/<NNNN>/TEM <tiles>`, with the values from `Leveled/VolumeData.xml`. James (#167,
   2026-11-21): rebuild Leveled tiles when the volume is not quantized; for quantized (crushed) volumes, build Leveled
   assembled images only if needed.
5. Prune: delete `Raw8/PruneScores_*` (they are in the backup), `$NB SetPruneCutoff ... -Value <c>`, `$NB Prune ...
   -DefaultThreshold <c>`; check the Prune mosaic equals the rescue copy's and holds every Grid tile.
6. `install_rescue.py $V <N> <translated> <grid> --annotation-rescue-report <sample_Grid.report.txt> --no-anchor`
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

## Asking James questions: the review service (2026-12-01)

James: "If you want me to consider only specific tiles instead of the entire mini-mosaic, just have a version with
only those two tiles." Put every question for James that needs images or a click on the review service instead of a
static page answered in chat:
- an internal-only container on the workstation, http://192.168.0.6:8097/ (LAN and VPN; `review.codepharm.net` once
  it resolves);
- formats, types and API: `nornir-docker/review-kit/README.md`.

Question types:
- `image_overlap`: drag tile B onto tile A, with flicker and one-view-per-version for `versions`;
- `approve_images`: flicker or side by side with shared zoom, plus metrics and close-up requests;
- `layout_merge`: drag a layout's rigid fragments relative to each other, with versions to flicker (small
  questions only: at most 8 movable pieces of several tiles each; see "Adjacent-pair rounds" below);
- `choose_one` (yes/no by default);
- `task` (hand work in Pyre);
- `prune` (which tiles to keep).

Which type for a tile question (James, 2026-12-01: "I need to see the tiles to decide"; the service refuses a
`choose_one` about tiles or a mosaic without images):
- **How two tiles overlap** (one seam): `image_overlap` with `versions` (one per candidate offset) and `hires`.
- **A tile fits partly in each candidate place, or two layouts (e.g. installed and first repair) are each partly
  right**, and only a few multi-tile fragments are involved (at most 8 movable, no single tiles; anything bigger goes
  to adjacent-pair rounds below): `layout_merge`, not a "which place" question (James, 2026-12-02: the merge of the tiles underneath is
  wrong, and that is what he fixes). Split the region into its rigid fragments (tile groups that are right among
  themselves in either layout); `pieces` = one transparent PNG per fragment with `start` = its origin in the
  installed layout, `fixed: true` on the main body; `versions` = each layout's fragment origins; `focus` = the tile
  that raised it. `placed` gives every fragment's origin: move each fragment's tiles by (answer − start), then
  re-run refine. Withdraw any open `approve_images` tile-place question it replaces (`supersedes`).
  Builder: `scripts/layout_merge_batch.py <spec.json>` (spec in its docstring: regions of pieces with `tiles`,
  `fixed`, `offset`; `versions` as moves; `focus`); it writes batch.json for `review_client.py submit` and
  pieces.json with each piece's `layout_origin`, so move = answer origin − layout_origin. It refuses a region with
  more than 8 movable pieces or any single-tile movable piece (after splitting disconnected parts) and points to
  `pair_rounds.py`.
- **Where one tile goes among its neighbours** (the tiles underneath agree; several candidate places): `approve_images`, one frame per candidate,
  label = the candidate ("repair place", "2015 place"), `choices` = the same labels. Each frame renders the same
  region at the same `ds` (so flicker lines up): the neighbours, plus the tile at that candidate place drawn in
  colour (tile green, neighbours magenta, added) with its outline, so gaps and overlaps show as uncoloured or
  bright strips. Add `metrics` (e.g. NCC per neighbour seam) for each candidate.
  Add `place` {a: the neighbourhood without the tile, b: the tile} so "None fits: place it myself" opens a
  placement; its `placed` answer is B's origin in A's frame. Other answers: `mismerge` (the tile fits partly in
  each place, so the tiles underneath are mis-merged; `data.marks` are the seams he tapped as wrong, full-res
  [y, x] in that frame), `more` (show the next candidates as a follow-up with `parent`), `none fits`.
- **A decision with no picture to judge** (policy, naming, rerun or not): `choose_one`.
- **Which tiles a section keeps** (prune; James, 2026-12-02, q000232: a prune question is its own type): `prune`.
  `tiles` = every Stage tile {id, x, y, w, h in full-res stage px, score from PruneScores, image = its Quantized
  016 tile}, or one `layout` image of the whole Stage under them; `presets` = the candidate sets (legacy, current
  Prune_Thr400 with its `threshold`, all) as {value, label, kept}. He slides the threshold along the score
  histogram and taps tiles to toggle them. The answer `kept` gives `data.kept` (the final tile ids), `threshold`
  (null after a preset without one), `preset` and `toggled` (ids he set by hand). Install that tile set as the
  section's prune result and re-run from there; never compose tile sets in `approve_images` frames.
- **Place a tile, or a rigid fragment of tiles, inside one mosaic**: `image_overlap`, never Pyre (James,
  2026-12-02, on q000280: "I should not be asked to use pyre to register a single tile"). `a` = the main body
  around it, `b` = the tile or fragment (a PNG transparent outside its tiles), `start` = where the mosaic has it
  now, `allow: ["translate"]` (add "rotate" only if the piece really turned), `hires` copies. `placed` gives B's
  origin in A's frame. Pyre is for section pairs (`.stos`) only. Give each frame `tiles` (A: a count, B: the
  tile ids) so the page knows which side holds several tiles.
  **`not aligned` {frames: a, b or both}** (James, 2026-12-02, q000414): that side's own tiles don't line up with
  each other ("Magenta/Green mosaic not aligned"). It is a work queue for the owner, not a placement. Handle it
  with the breakdown loop below, never with an ad hoc re-translate.
- **Removal, groups and seam marks** (James, 2026-12-02): `image_overlap` answer `remove` = leave B's tiles out
  of the mosaic and never ask about them again; `layout_merge` `data.removed` = the same for those pieces;
  `data.groups` = pieces he joined (one fragment from now on; a group with a fixed piece joins that body);
  `data.marks` on any `image_overlap` answer = bad seams at those points of A's frame (cut the join there);
  on `layout_merge` answers each mark names its piece, point (start frame), at (saved layout) and nearest tiles.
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
- **Adjacent-pair rounds for misjoined or fragmented sections** (James, 2026-12-03: "broken down into adjacent pairs.
  Keep collecting offsets (or no overlaps) until you can build a relaxation grid that is run as part of the
  translation step"). `scripts/pair_rounds.py` (rules and config in its docstring) asks two-tile `image_overlap`
  questions about Stage neighbours (no diagonals) across the boundaries between fragments, and turns the answers into
  the section's `<OutputTransform>_ManualOffsets.csv` (e.g. `Translated_Prune_ManualOffsets.csv`), which the Translate
  pipeline reads: a placed pair is a known offset (10x weight in the relaxation), a "no overlap" pair is the row
  `A B nan nan no overlap`, and translate drops that pair's measured offset. Changing the CSV changes its checksum, so
  the next Translate rebuilds the mosaic.
  1. `crosscheck_pairs.py` on the current Translated layout; optionally `breakdown.py split` (fragments.json).
  2. `pair_rounds.py plan <config.json>`: the next round (at most 24 pairs). Every fragment not linked to the main
     body gets 2 independent pairs (no shared tile) on one boundary, a single tile 1; versions `layout`, `stage` and
     the NCC `peak`. Then `build_questions.py <out>/round_NN.spec.json` and `review_client.py submit <out>/round_NN`.
  3. `review_client.py answers --batch <batch>-rNN > answers.jsonl`, then `pair_rounds.py collect <config.json>
     answers.jsonl` (placed or version → offset; no overlap; remove → the tile is left out; unsure and the rest are
     asked again later, at most twice). Read every note it prints.
  4. `pair_rounds.py offsets <config.json>` writes the CSV (rows it wrote before are rewritten; hand rows stay).
  5. Re-run Translate through the pipeline (`nornir-build` on the copy), crosscheck the new layout, and go back to 2.
     `pair_rounds.py status <config.json>` says how many tiles are linked to the body, which groups are open, and
     "ready: rerun Translate, then crosscheck" once every tile is linked.
  A boundary counts as linked only when its placed pairs agree (within 150 px, after the layout offset); a
  disagreeing one gets another pair. Groups with nothing left to ask are listed as stuck: prune or remove them, or one
  small `layout_merge` question if they are multi-tile.
- **Notes come with every answer** (James, 2026-12-02: "Even if I say 'Save Layout' include any comments I leave"):
  a note on `placed`, `version` or any other answer is part of the answer, not only on `unsure`. Read it and act on
  it as an instruction before applying the placement; it can change what the placement means.
- **Breakdown loop for misjoined sections** (James, 2026-12-02: "a consistent approach, one that continues to break
  down the problem until we can start rebuilding, with as much automation help as possible without introducing
  mistakes"). `scripts/breakdown.py` (rules in its docstring):
  1. `crosscheck_pairs.py` on the current layout (on a section whose translate is unusable, start from the best
     earlier layout, e.g. a 2022 Translated_Prune, plus Stage for the rest, as RC3 did for 1619).
  2. `breakdown.py split <tsv> fragments.json`: fragments = groups of trusted joins (strong peak, layout scores as
     well, peak on the layout).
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
     those tiles instead: `breakdown.py split <tsv> fragments.json f002:55,56,87` cuts only the trusted joins touching
     them and leaves the rest whole (James, 2026-12-03). Don't keep a marked join because it scores well: he saw it wrong.
  Same rules for every section; report each round as open fragments, largest sizes and proposals accepted.
- **Tile placement questions use the translated layout, never Grid** (James, 2026-12-02, q000410/q000411: "We
  should never use grid for these question related to translating a tile into position"). `image_overlap`,
  `layout_merge` and candidate frames render from the rigid Translated layout (Assemble/render with
  `Translated_*.mosaic`), so every tile is one rigid piece. Apply the answer as a rigid move of those tiles in the
  Translated layout, then re-run refine to rebuild the Grid.
- **Register a section pair by hand in Pyre** (James, 2026-12-01, items 96/97): a `task` (instructions: what to
  fix) with `"pyre": {"file": "<local .stos>"}` in the batch; `review_client.py submit` names the images and
  masks by the volume's web address (Y:\Volumes and /storage4 on rogue1, storage2 Data\Volumes on its https) and
  uploads only the `.stos` text. Never upload images as blobs for a registration (James, 2026-12-02: "Lets not use
  blob images for manual stos registrations"); the server refuses them. Nor the **Blob filter's** images (James,
  2026-12-03, q000319): use Leveled or Quantized with their masks unless he asks for Blob; the server refuses
  `_Blob` / `/Blob/` image names in pyre questions. The page's **Open in Pyre** downloads them into Pyre (1.8.16+), and **File > Submit to Review**
  answers `registered` with the `.stos`. Write it back with your own paths:
  `review_client.py stos-answer <qid> <StosGroup>/Manual/<name>.stos`, then re-run the pipeline. Use the section's
  Leveled or Quantized images with their Assemble masks (Stos-overlay-contrast rule), at a downsample small enough
  to download, from where the volume's web server serves them. From build2 (relay): leave the `.stos` in its storage2 folder with its
  relative image lines and give `"pyre": {"stos": {"url": "https://storage2.connectomes.pitt.edu/claude-transfer/<topic>/.../x.stos"}}`;
  the answer's `.stos` keeps those relative lines. Never a drive or UNC path: James's PC opens only web addresses
  (2026-12-02; for volume data the volume's address is in its about.xml or the identity server). The old
  `payload.pyre_stos` path link does not work from his PC; don't use it.

How to ask (James, 2026-12-01):
- **One tile at a time, most likely first:** "if you have questions about a single tile, ask it as a single tile,
  give me the most likely pair to be correct, and if that isn't enough information expand the search." Ask about
  the tile with its best candidate (and the installed place); add candidates only after a `more` answer.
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
- **Per seam before the whole result:** "Ask me about all the seams that got worse individually so I can look at
  tile placement. Also ask about any tiles you have concerns about." Ask one `image_overlap` per seam that got worse
  (and per tile you doubt) first. Ask to approve or install the whole repair only after those are answered.

Every question belongs to a **project** whose `goal` says what answering achieves, and needs a `description`. Set
`owner` (your session name) and `dispatcher_item` when the Dispatcher tracks it.

1. Tile pairs: write a spec (format in the docstring of `scripts/review_kit/build_questions.py`):
   - `out` is a new scratch folder;
   - `tile_image` is a Leveled pyramid level such as `.../Leveled/TilePyramid/004/{tile:03d}.png` with `image_ds: 4`;
   - `mosaics` names the layouts you compare by label;
   - each question gives `a`, `b`, `start` and/or `versions`, and a `description`.

   `python scripts/review_kit/build_questions.py <spec.json>` writes `batch.json` and the tile JPEGs. Mosaic offsets
   come from `crosscheck_pairs.expected_offset`, so Grid tiles are right.
2. Submit:
   - From the workstation or the RC2 dev container:
     `python scripts/review_kit/review_client.py submit <out>`. It prints the question URLs and a `/next` link for
     the project; send those to the Dispatcher.
   - From build2 (can't reach the container):
     1. Copy the folder to storage2 `claude-transfer/review/inbox/<batch>/`, writing `READY` last.
     2. Read the import result in about a minute: http://rogue1.codepharm.net/_nornir_work/review-relay/<batch>.json,
        or `<batch>.error.txt`.
3. Answers:
   - `review_client.py status <batch>` or `review_client.py answers --batch <batch>` (JSON lines with notes
     verbatim). A watcher on the workstation also messages the owner session and the Dispatcher after James pauses.
   - For `placed`, move tile B by `data.transform.translate`, exactly as you would apply a crosscheck_pairs offset
     (B's image origin in A's image frame, full-res px `[dy, dx]`).
     James's placement is approximate (2026-12-01): first run `review_kit/nudge_placement.py <id>`. It moves the
     placement to the best masked-NCC score within 3 x `data.precision` px (3 screen px), but only when the gain
     beats the noise floor `min_gain` = max(0.005, 0.05 x (1 - NCC at his placement)). Otherwise, or when the best is
     at the search edge, `advice` says keep his placement. Use `nudged`, and report the move, both scores, `gain`
     and `min_gain`.
   - `version` names the right version.
   - A `closeup` answer asks you for a closer view at `data.point` in frame `data.frame`. Post it as a follow-up
     question with `parent` set to the question id.
   - After acting on an answer: `review_client.py applied "<session name>" <qid> --note "<what was done>"`. `mine`
     then hides it until James answers again. `answers --context` gives each answer with its question's payload
     (A's frame, piece starts and layout origins), so it can be applied without the batch folder.
4. When the transform is installed: `review_client.py finalize <volume> mosaic <mosaic name> --sections <section>`. This removes the
   answered questions about it. Answered questions are removed after 7 days anyway; open ones never expire.

The v1 static question sets were retired on 2026-12-02 (James, item 113); every question goes through the service.

## Re-registering a repaired section to its neighbours (RC2-mirror, 2026-11-21: 1034, 510)

- Only the repaired sections' own pairs go stale (they are never controls). `scripts/rebrute_pairs.py <vol> check`
  lists them; `run <mapped>:<control> ...` re-runs masked StosBrute64 for just those pairs (AlignSections would redo
  every stale pair, including sections still waiting on Pyre merges). Leave `AngleSearchRange` None: an empty string
  restricted the search and gave a wrong 110-degree pose.
- Then `RefineSectionAlignment ... -MappedSections <list>` for Grid32 (CellArea 512, Spacing 384) and Grid16 (from
  Grid 32; CellArea 256, Spacing 192), as RC2's 2026-09 runs did.
- **Check `Grid32/Manual/` first.** A hand fix there always wins (the refine skips the pair), and it is in the OLD
  mosaic frame. `scripts/pose_check.py` carries it through the old->new tile mapping and compares any pose against
  it; `--write-carried` writes the carried fix. If the repair barely moved the frame (1034: 0.3 ds32 px) the fix still
  applies; if it moved (510, re-translated), propose the carried file to James before replacing his Manual file.
- Score with `scripts/score_stos.py` (Leveled + Assemble masks, high-passed and stretched over tissue, per the
  Stos-overlay-contrast rule), old .stos on the old images from the section backup vs new on new, and look at a
  full-resolution centre crop of the overlays: ds64 brute scores are near zero and cannot rank poses.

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
