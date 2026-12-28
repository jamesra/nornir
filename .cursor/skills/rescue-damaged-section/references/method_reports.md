# Method reports from the build sessions

Raw input for the repair playbook (James, 2026-12-03: track the build sessions, judge the most effective and
efficient methods, make repair "fairly algorithmic with a healthy toolset for various edge cases"). One entry per
report, newest last; SKILL.md's decision procedure and toolset are distilled from these.

Per entry: damage type, methods in order, what worked, metrics before/after, James answers and reruns, compute,
scripts, dead ends, "would do differently".

## RC2 (Nornir GPU Build RC2, retired twin, work 2026-11-19 to 11-21; later and final versions: the active RC2 session)

- **Installs into RC2-mirror (11, 22, 75), unanchored.** Back up section metadata, mosaics and assembled images
  (`_nornir_work\backups\RC2-mirror\<date>-section<N>`); move PruneScores aside; SetPruneCutoff 2200 + Prune through
  the pipeline (tile set matched the rescue copy every time); missing Leveled tiles with `rebuild_leveled_tiles.py`
  using the section's own min/max/gamma (within 1-2 grey levels of a neighbour at level 1); `install_rescue.py
  --no-anchor`; Assemble ds8-64; CreateBlobFilter; AssembleTiles. Tileset compute (numpy): 7 min (132 tiles),
  31 min (679), 14 min (655).
  - Would do differently: check each candidate mosaic against its `annotation_transfer/Grid_new.mosaic` SHA before
    calling it the repair (picked v5 instead of v4 for 75, Grid_final instead of v3 for 510).
- **Placement-only diagnosis (11, 515, 1034, 825)** with `place_tiles.py` (masked NCC per neighbour pair, ±600 px at
  ds16, sharpened at ds4; a tile moves only when 2+ neighbours agree), then crosscheck and pieces = components of
  NCC >= 0.6 at the layout. 10 s to 3 min per run.
  - Finding (all four): most "misplaced" pairs (far peak > 640 px) are false peaks on repeating texture or seams
    across tears / capture passes with no consistent offset within 600 px. Real fixes were few (11: one tile + one
    sub-piece; 515: 3 pairs; 825: 1 tile; 1034: 3 small moves).
  - Lesson: classify flagged pairs as aligned / local fix / cross-tear before asking James; cross-tear needs his
    placement, not a solver.
  - Dead ends: global far peaks as corrections (mostly impossible, > tile size); moving one tile of a pair James
    marked bad when it agrees 0.95 with its other neighbours (the whole piece is off); AdjustContrast for only the
    missing Leveled tiles (a new prune invalidates the histogram and a contrast mismatch rebuilds the whole filter).
- **1034 put-back of 7 tiles:** seed at 2015 positions shifted by the median 2015→v7 displacement of the 6 nearest
  tiles, then place_tiles. 6 of 7 were corner slivers on blank tiles (162, 694 unconfirmed). Prune cutoff 1000;
  excluded tiles left out of the Grid.
- **Review aids:** ds16 before/after pages with zoomable regions, per-pair seam crops. Mistake: 147's black blocks
  were captioned (near-black tiles, then crop padding) before measuring; they were uncovered gaps. Measure first.

## RC2-v2 import (Build2: RC RC2, no repairs)

- **Content-based section numbering:** raw folder numbers were wrong for 20 of 1290 folders. Raw tiles averaged to ds8
  vs RC2 Leveled/TilePyramid/008 by NCC: match 0.996-1.0, non-match about 0. Script on build2:
  `/srv/docker/Logs/nornir-build/rc2v2/ncc_identify.py`.
- **Corrupt raw data:** section 3 has 43 zlib-corrupt TIFs, section 19 one of 813 (50736.tif), corrupt on backup1
  too. ImportIDoc fails the whole section on one bad tile.

## RC3-v2 (Build2 RC RC3, 2026-12-03; full table on build2: /srv/docker/Logs/nornir-build/rescue/method_reports_2026-12-03.md, scripts in rescue/ and rescue/RC3v2-<sec>/)

- **874 (fragmented, 111 of 407 tiles tissue):** ds4 QuantMean crosscheck separates (near 0.64-0.78 vs far p95 0.4)
  → solve → piece questions → Grid_Pieces approved (q576). About 9 questions; refine 30 s. Install waits on James
  (anchor shift 67160, 1114). Would now go straight to ds4 QuantMean on crushed sections.
- **516:** no method separated tissue from noise (far p95 0.58; pre-passes, auto-solve, gain and crush checks all
  negative). James: unsalvageable, removed from the metadata. Would now test far-pair separation first and flag early.
- **1506:** pieces, moves, marks, then a 120-piece layout question (withdrawn: too many tiles for James). 12 of 14 kept
  marks sat where pieces were stacked. Would now run a stacking check before any question, and use pair rounds.
- **1619:** translate base unusable; the 2022 layout also piles tiles. Breakdown rounds R1-R4, re-import, then a
  315-piece question (withdrawn). Dead ends: pre-passes, noise-floor tweaks, a pitch taken from a piled layout.
- **Pair rounds vs layout_merge (2026-12-06, image 1.7.31; answers → change in tiles linked to the body):**
  - 1506 (median NCC 0.60): r01 24 → −2 (breakdown planning); r02 37 (3 re-asks) → +62; r03 24 → +23; r04 24 → +13.
    On seed planning 85 answers → +98, 0.87 answers per linked tile. After r05: 557/857 linked, 71 groups open.
  - 1619 (median NCC 0.44): r01 24 → +2, r02 24 → +20, r03 13 → 0, r04 16 → +3; 77 answers → +25, about 3.1 per
    linked tile. After r05: 96/593 linked, 282 groups open. The rounds mostly join small groups to each other.
  - 1619 layout_merge: 2 answers, +0 linked. One "no overlap" (orphan group, 22 tiles; the answer did not exist yet).
    One placement (f028, 3 tiles onto f004, which is not linked to the body). Only James's moved pieces and his own
    `grouped` are joins: f040, only in the derived `groups`, scored NCC −0.03 to 0.10.
  - The calibrated trust rule passed 38/52 of James's placed 1506 joins (fixed 0.5 rule 44/52) and 112/192 on 1619;
    peaks were > 150 px off on 11 of 1506's.
  - A body↔piece boundary where a placed join moved the piece about a tile pitch (1506 p001, 178 tiles, join 621-622):
    17 Stage-neighbour pairs along it were all "no overlap". Ask one layout_merge of the piece against the body
    (versions stage and the join's layout) instead of more pairs.
- **1666:** gain over-correction → TileGains fix (buildmanager 0eecd77) → re-import. Placement still open.
- **258:** not misjoined: the whole section is rotated about 110° (a stos fix, not a mosaic repair).
- Cross-cutting: crushed tiles need ds4 float means (QuantMean) for crosscheck; check Stage-pitch pile-ups and
  stacking before building questions; an old Grid32/Manual blocks a new seed.

## RC2 (Nornir GPU Build RC2, active session 79d0ae, 2026-12-03; per-section logs /storage4/_nornir_work/section<NNNN>/REVIEW.md)

- **Common pipeline that worked everywhere:** isolated copy → placement-only rigid fixes on the Translated layout (no
  grid step) → seam_table / crosscheck metrics → James review → backup_section.sh + install_rescue.py --no-anchor into
  RC2-mirror → Assemble / CreateBlobFilter / AssembleTiles → remap_entry.py → re-register neighbours (rebrute_pairs.py,
  refine) → SliceToVolume. Compute is cheap (crosscheck of ~1800 tiles 2.5 min, layout_merge_batch 1-3 min, mirror
  rebuild minutes); James's attention is the cost, and the real cost was wrong question formats and round trips.
- **11 (crack; strip 29-31/47-49 and pieces B/C displaced; tiles 148, 50, 64):** neighbour-consensus place_tiles OK
  for single tiles; 2015-offset restores per James "before was correct" worked; refine candidate for 51/69 rejected
  (no-grid rule; 51/52 0.93→0.41); two-tile image_overlap placements worked. Installs v6→v7 (origin +348 after tile
  50 went negative)→v8→v9; v10 built (#90: 28/29 0.36→0.95, 130/131 0.20→0.88). 12 site answers + chat rounds, 4
  installs. Dead ends: Grid-rendered crops (James can't judge rigid placement on warped tiles); negative origin
  cropped by Assemble (install_rescue now refuses below -64).
- **147 (torn right edge, 1096-1163):** per-piece image_overlap from Grid → re-asked from Translated → breakdown
  layout_merge (q552) → 8 overlapping fragments applied. 14 non-overlapping fragments unplaced: James wants them placed
  from adjacent sections (no tool yet; also needed for 825). 19 answered, 55 superseded/withdrawn (format churn). Would
  go straight to breakdown from Translated.
- **515 (tear zone rows 1000-1700, torn-off pieceA of 238 tiles, misplaced blocks):** v8 neighbour solve with move
  limits; Pyre merge pack (James rejected Pyre for placement); per-fragment image_overlap (answers came with "bad
  magenta mosaic" and many marks); single-tile conflict fixes (955, 1170) kept breaking other strong seams; breakdown
  loop, 3 layout_merge rounds worked (strip seams median 0.07→0.69; pieceA re-seated; block f010 931/955/975/989 found
  by fragments, +413,-152, 6 external seams 0→0.53-0.94); v19 final. 24 answered, ~110 superseded/withdrawn. James
  q648: accepted, "could be better"; asked for his translations → relaxation → grid as a third option (running:
  retranslate.py seeded from v19, refine_mosaic.py). Interior holes 123k→276k ds16 px (checking whether true gaps).
  Dead ends: single-tile moves on conflicts (always a misplaced block; check fragments first); layout_merge over 40
  pieces; questions showing half a region let him stack pieces. Would do: one region per question with all related
  pieces; relaxation after each manual round; hole-area metric every round.
- **825 (drift band ~800-970):** repair v3 (holes); installed v9; 34 per-seam approve_images (James: "need
  tile-by-tile"); image_overlap per seam; breakdown r1 3 regions, r2 3 regions → v13. Open: loose pieces need
  adjacent-section estimates (823/824 missing; 825 registered only to 822 at ds32; needs 825↔826). 63 answers. Dead
  end: r2 and r3 as separate questions let him place pieces from both onto the same body tiles (11 stacked pairs).
  Would do: one combined question per contiguous band.
- **850 (1219/1291 block mis-merge; ten seams where 2015 beat the repair):** translations identical to 2015 on those
  seams; the difference was the Python grid refine stopping "converged" on mean displacement while max vertex moves
  were 59-85 px. Fix: per-seam 2015/repair choices, mismerge marks, breakdown layout_merge r1 (f002 moved), r2 accepted
  → v6, installed (q649). 34 answers. Builder bug: r2 body list kept 259 movable tiles (fixed).
- **1034 / 510:** 1034 prune cutoff 1000 through the pipeline; Grid_v8 = v7 + 7 tiles (placement only);
  `--create-translated-node`. 510 Translated_v3, hand fix carried with pose_check. Both installed 11-21; neighbours
  re-registered. Dead ends: AngleSearchRange "" restricts the brute search (use None); two pipelines on one CIFS
  volume → BlockingIOError with exit 0 (one pipeline per volume).
- **Scripts:** place_tiles.py, pyre_merge_pack.py, backup_section.sh, seam_table.py, review_page.py, remap_entry.py,
  rebrute_pairs.py, score_stos.py, pose_check.py, render_context.py, tile_place_frames.py, piece_overlap_batch.py,
  install_rescue.py additions. Scratch only: check_parts.py, verdict_frames.py (whole-section installed-vs-candidate
  frames for approve_images), post_89_90.py.
- **Suggestions:** (a) conflict rule: a confirmed placement that breaks a tile's other strong seams → move its
  breakdown fragment as a block; (b) every round ends with crosscheck + hole-area metric; (c) adjacent-section
  placement tool (825, 147); (d) a verdict question type for installs (whole-section frames + hole metric).

## RC1 (Build2 RC RC1, 2026-12-03; full report https://storage2.connectomes.pitt.edu/claude-transfer/rc1-repair-methods/RC1_repair_methods_report_20261203.md)

- **Capture-column join gaps (19 boundaries; s1-3, 7, 9-14).** Signature: a narrow stage step (2626-2695 px vs a
  ~3360 px pitch), every scorer peak at the 5% minimum overlap, Grid packs the join 700-1200 px too tight. About two
  weeks of automated tests found no fix (stage placement, gap/rigid options A/B/D, neighbour-section test, band
  test). James settled it in two review sessions: 12 tile pairs (true overlap 14-67 px or none), then 9 vertical ties
  to the rest of the block, all correct as installed: no rigid move, the joins stay. Would do: ask 2-3 cross-join
  pairs plus 2-3 block ties on the review site first; cut only the gap edges and check connectivity (block_split.py):
  if the block stays connected, a rigid move would tear good joins.
- **Crosscheck layout offsets for Grid tiles from bounding-box minima are wrong by 100-250 px:** use transform-based
  offsets (xc_local.py / crosscheck_pairs.expected_offset).
- **s4 misjoin:** retranslate + grid refine, installed with an annotation remap (1,139 points, median 27.6 px, p95
  91). A residual seam fix (rt2) was never installed (translate hold, then James's "no grid in repair").
- **s11 147-155:** a ~360 px seam whose 4-tile loop doesn't close: not rigidly fixable; left as is.
- **Stos side:** masked redo (no pair worse by > 0.02); single missing pairs → StosBrutePair; folded 226 → James's
  web placement (rotation 45.8°) as the hand fix after Pyre-route problems (UNC links, Blob images); crushed tiles
  must be contrast-stretched before review.

## RC2 (Nornir GPU Build RC2, active session 79d0ae, second report 2026-12-03; installed in RC2-mirror, SliceToVolume pending)

- **11 (crack, misjoined pieces).** v9 placement fixes → v10 two pair placements (James: "better on one edge, worse on
  another") → relax with ManualOffsets seeded from v10 ("none are good") → **cut tool**: one line along the tear (392
  no-overlap rows; v10 broke into 41 fragments) → two pair_rounds rounds (24 + 22 pairs, all placed) → Translate → the
  tear piece (25 tiles, no pair left) as one layout_merge → piece move applied after Translate, isolated tiles 50, 67,
  148 restored (Translate drops tiles with no overlap) → grid → v11, approved. Adjacent NCC median 0.790 → 0.865;
  pairs < 0.3 20 → 8; holes ds8 54.6k → 29.8k. ~55 answers + 4 verdict/cut questions (one ambiguous "approve", fixed
  with payload.answers).
  - Would do: cut tool + pair_rounds from the start; seed pair_rounds' answers with earlier answers and cuts (it does
    not read the CSV); restore isolated tiles after every Translate.
- **515:** James picked "relaxed" (v19-seeded Translate + grid). Translate silently dropped 4 isolated tiles (623, 638,
  723, 1102), restored by neighbour shift before install. Adjacent NCC 0.668 → 0.806.
- **Re-registration (515-516, 11-13):** carry Manual hand fixes after each install (`pose_check.py --write-carried`),
  rebrute before refine (a brute Manual applies only when the brute step runs). Carried Grid16 0.250 vs auto 0.170
  (515-516); 0.307 (11-13). 850-849: 0.319 vs production 0.307.
- **Scoring:** cut tool + pair rounds is the method that converged on 11 after placement fixes and relaxation did not;
  Translate dropping isolated tiles is a recurring loss (11, 515) to fix in code, not by hand.

## Record of the 1240 run (2026-11-04)

Prune cutoff 2200 plus the flat-tile rule; 1,363 tiles of 1,441. Translated: two groups (699 and 664),
0 failed pairs, median NCC 0.914, no overlaps over 15%. Grid: both halves converged. Installed and locked
in `RC2\TEM\1240\TEM\` **at the new coordinates, not anchored** (that run predates the anchor step; a dry run
of the anchor afterwards gave a shift of -75,325 px in Y, so annotations on 1240 would need to be translated
from the old mosaic coordinates); backup in `Y:\_nornir_backups\RC2\2026-11-04-section1240-rescue\`; working files
and images in `Y:\Volumes\_nornir_work\section1240\`. `Blob` regenerated at levels 16/32/64 with the TEMAlign values.
Open: manual merge of the two halves in Pyre, stos to the neighbours (a manual StosBrute, so the Blob images
matter less).
