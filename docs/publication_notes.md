# Publication notes: nornir

Image processing, registration and volume build pipeline for serial-section electron microscopy (the nornir packages),
including the export of training data for the SAM2 segmentation trainer. Material for future papers: citations,
formulas, algorithmic decisions and the reasoning behind them. Index of all projects: `~/.cursor/publication-notes.md`.
Format and rules: the `publication-notes` skill.

## Methods and contributions

- **Section registration and volume assembly** (`nornir-imageregistration`, `nornir-buildmanager`): to fill with the
  registration, stos and mosaicking methods as they are written up.
- **Segmentation training export** (`nornir-buildmanager/nornir_buildmanager/operations/segmentationtraining`): crops,
  masks, `circle_annotations.json` and `shapes.jsonl` per volume for the trainer. Circles are written at their true
  radii, either as annotated or as the polygon's inscribed circle (the largest circle inside the exterior ring, holes
  ignored); scaling a circle into a prompt is the trainer's job, never the exporter's.
- **Carried prompts at export (planned)** (Sam2Trainer `docs/adjacent_circle_seed_plan.md`): circles and polygons linked
  to a target polygon within two sections are carried into the target's section at export (section transform, published
  residual correction, inverse transform) and stored on the target's `shapes.jsonl` line as `linked_circles` and
  `linked_polygons`, with their overlap with the target and a provenance record (source position, size, LastModified,
  and a thumbprint of the section-to-section mapping) so only changed carries are recomputed.

- **Noise-crushed import** (`nornir-imageregistration/nornir_imageregistration/noise_crush.py`, ImportIDoc/ImportMRC):
  raw 16-bit TEM tiles are stored as section-wide noise-step codes, $q = \lfloor (x - o)/\Delta \rfloor$ with
  $\Delta = k\hat\sigma$, instead of contrast-stretched 8-bit. About 86% smaller than raw uint16 at $k = 2.5$; the step
  and estimator are recorded in each PNG and on the filter so counts can be recovered to within $\Delta/2$.

## Formulas

Noise sigma per tile, Donoho-Johnstone MAD of the orthonormal Haar diagonal subband over an even-aligned center crop of
at most 2048²: $h = (a - b - c + d)/2$ for each 2x2 block, $\hat\sigma = \mathrm{median}(|h - \mathrm{median}(h)|)/0.6745$.
Section $\hat\sigma$ is the median over up to 16 evenly sampled tiles. Crush: $\Delta = \max(1, \mathrm{round}(k\hat\sigma))$,
$q = \min(\lfloor \max(x - o, 0)/\Delta \rfloor, 2^b - 1)$, $o = \min(0, \lfloor x_{\min} \rfloor)$ for signed data else 0;
recovery $\hat x = q\Delta + \Delta/2 + o$. Added error: RMS $\Delta/\sqrt{12}$ ($0.72\hat\sigma$ at $k = 2.5$).

Coarser levels of a crushed section (level rule 1, `noise_crush.level_params`): with $\ell, h$ the counts
(bin centres) of the level-1 code histogram's 0.1th and 99.9th percentile codes, bin 0, the top code and the camera's
clip code left out, level $d > 1$ has $\Delta_d = \max(k\hat\sigma/d, (h - \ell)/255)$, $o_d = \ell$, 8 bits:
$q_d = \min(\max(\lfloor (x - o_d)/\Delta_d \rfloor, 0), 255)$, $\hat x = (q_d + 1/2)\Delta_d + o_d$. Each level is the
level above decoded to counts (code 0 at its bin's lower edge $o$), shrunk in float (Lanczos), then quantized once.

Circle carry, five-point mean scale (Sam2Trainer `docs/depth_relative_trust.md`, section 7):
$c' = \Phi(c)$, $R' = R \cdot \frac{1}{4} \sum_{k=1}^{4} \lVert \Phi(c + R e_k) - \Phi(c) \rVert / R$, with
$\Phi = T_t^{-1} \circ C \circ T_s$.

Overlap of a carried shape $X$ with the target $T$: $o = |X \cap T| / |X|$ (whole cell, holes excluded); the trainer
keeps $o \ge 0.60$.

Pyre composite view, display to camera solve (`nornir-pyre/pyre/views/composite_display.py`,
`lookat_from_display_position`): find the source-space camera centre $\ell$ with $T(\ell) = d$ for a display point $d$
by $\ell_0 = T^{-1}(d)$, $\ell_{k+1} = \ell_k + T^{-1}(d) - T^{-1}(T(\ell_k))$, keeping the best $\ell_k$ and stopping
when $\lVert T(\ell_k) - d \rVert_\infty \le 0.01$ px or after 8 steps ($T$ maps source to target).

Masked registration (`nornir_imageregistration/masked_correlation.py`). Band-pass on valid pixels by normalized
convolution: $L_\sigma = G_\sigma * (I M) / G_\sigma * M$, $B = L_{\sigma_{lo}} - L_{\sigma_{hi}}$, valid where $M$ and
$G_{\sigma_{hi}} * M \ge 0.1$; defaults $\sigma_{lo} = 1$, $\sigma_{hi} = \max(4, \text{short side}/16)$ (provisional).
Masked NCC at shift $u$ over the pixels valid in both images, from six FFTs: with $f, g$ zeroed outside masks $m_f, m_g$
and $\star$ the cross-correlation, $n = m_f \star m_g$, $S_f = f \star m_g$, $S_{f^2} = f^2 \star m_g$, $S_g = m_f \star g$,
$S_{g^2} = m_f \star g^2$, $S_{fg} = f \star g$;
$r = (S_{fg} - S_f S_g/n) / \sqrt{(S_{f^2} - S_f^2/n)(S_{g^2} - S_g^2/n)}$, invalid where
$n < 0.25 \min(|m_f|, |m_g|)$ or either variance is flat. The peak is found on $(r + 1)/2$ with the existing
`find_peak`, so `weight` and `peak_ratio` keep their definitions on a new surface.

## Algorithmic decisions

- **2026-12-27 Even brightness at import: shading, then beam, then a touch-up, per tile.** James's requirements
  (2026-12-27): remove the beam's warm-up over hours, then the shading all tiles share, in separate steps; handle
  sections with near-random exposures; scale every tile up to the one with the strongest signal, never down. Method
  (`nornir_imageregistration/section_brightness.py`), each step run once on tiles block-averaged to 128 px:
  1. *Shading*, fitted inside the tiles (degree-2 surface per 100 tiles of a capture pass, tilt interpolated over
     capture time, round part one median for the section).
  2. *Beam*: with $r_{ij}$ the median over the shared pixels of $\log b_j - \log b_i$ after step 1, solve
     $\min_g \sum_{ij} \rho(g_j - g_i - r_{ij}) + 10^{-3} \sum_t (g_{t+1} - g_t)^2$, $\rho$ Huber's at three robust sigmas.
     The slow part of $g$ is replaced by what it and the tiles' own median brightness $m$ both show,
     $\mathrm{sign}(g) \min(|g|, |m|)$ where the signs agree, else 0: first smoothed over capture time within a pass,
     then across the section. Overlaps alone cannot tell a slow drift from accumulated error; the tiles can.
  3. *Touch-up*: the tilt left in the overlaps, a weighted median over capture time (sigma 40 tiles).

  Each tile is divided by its gain and field before it is quantized, so readers need no correction. Order: measured on
  known drift put on real tiles, shading first left 0.3-2.3% error, beam first 5.2-5.4% (uncorrected 8.7%); shading
  measured from the overlaps absorbs the warm-up in either order. Results on 62 RC2-v2 sections, stored before against
  this method: median neighbour mismatch 0.77% to 0.41%, 95th percentile 2.16% to 1.27%, smooth left-right trend 10.0%
  to 1.6%; no section worse in tissue by eye. Areas without tissue: a tear is black in both overlapping tiles and is
  left out; a tile black in one only was exposed too dim and is measured. Overlaps are compared pixel by pixel, because
  the ratio of two strip medians jumps when a tear's edge is displaced between the tiles (RC2-v2 1428, 1399).
  Quantization: the step comes from the strongest tile's noise, $\sigma_t / \sqrt{g_t}$ over the sampled tiles (counting
  noise), so scaling dim tiles up costs the best tiles nothing. Rejected: one shade field per section (RC2-v2 224 drifts
  from +8% to -4%); dropping overlaps that disagree (131 dropped along one line in 224 left a visible step); accepting
  a result on overlap mismatch alone (it accepted a false 15% bowl on RC2-v2 0600). A section imported with the older
  method keeps it until its Quantized filter is removed.

  Film that moves or tears during the capture (added 2026-12-28; RC2-v2 1132, 1428, RC3-v2 0360): the next column of
  tiles can show another place, and the overlap's ratio is then not the beam's. An overlap is *confirmed* when its two
  strips correlate, over shifts of up to 2 reduced pixels, better than 99% of unrelated strips of the section. An
  unconfirmed one whose ratio is unusual (three robust sigmas of the confirmed) gets a tenth of the weight, and any
  overlap still off by more than that range after the solve is dropped as a contradiction and the rest solved again.
  Dropping unconfirmed overlaps outright was rejected: in RC3-v2 0360 the film drifted about 450 px and blurred, the
  tissue is alike and the exposure really changed. The agreement with the tiles' own brightness stays within one piece
  of tissue (neighbours whose own brightness less the solved one differs by no more than three robust sigmas), each
  piece's level by the same agreement; tiles without tissue take the level of the nearest. Known answer: half of
  RC2-v2 1190 replaced by 1227 at 0.25 or 0.6 of its brightness beyond a black gap, or by empty film; the untouched
  tiles were off by at most 18% before and 3.4% (median 0.16%, 95th percentile 1.15%) after.
- **2026-12-27 Tile gains: what they do and do not correct, measured on built volumes.** James's requirement
  (2026-11-01, 2026-11-06): correct brightness that drifts with the filament during capture, at import, from the
  overlaps. As built (21f9eb3, 2026-11-05) the solve gives the gains no degree-2 trend over the section, because a
  shading constant per overlap direction and a ramp across columns give identical overlap ratios, and chaining the
  ratios without that rule bent clean sections by 15-20%. James was told of the limit once, in chat; the pipeline help
  and guides called the step a beam-drift correction, so it was taken as done. Measured on 22 sections (stored
  `import_gain` put back on ds32 tiles): the smooth trend is within 3 points of raw on 18 (RC3-v2 0800 23.8% to 23.9%, 1148 17.7%
  to 17.7%), while the step where the second capture pass starts is removed (0800). The rule also failed to hold on
  RC2-v2 0792 and 1034 (sections in two or more pieces): even raw tiles got gains 0.46-1.68 and 0.49-4.78, a trend of
  111% and 134%. A stored-gain trend above about 2% therefore marks a solve that ran away or a beam that really failed
  (RC3-v2 0360, 56%); `.cursor/issue-handoff/gain_scan.py` measures it from PNG headers. Tried on RC2 0600 and not
  adopted: one shade field per capture pass with the trend rule removed lowers the overlap mismatch on held-out
  overlaps (1.80% to 0.52%) and follows the raw drift along the capture direction, but adds a 15% bowl across it that
  the raw tiles lack. Overlap mismatch alone therefore cannot accept a gain solve; the trend must be compared with the
  raw tiles in both directions. The smooth drift is corrected by the entry above this one, for sections imported since.
- **2026-12-09 Within-tile shading: clipped per-pixel mean, degree-2 surface, flag above about 2 quanta.** A pattern
  repeated inside every tile (beam-centering gradient, vignetting) is not removed by per-tile gains. Per-pixel max and
  min across a section's tiles were set by single tiles' debris, knife lines and holes (RC3-v2 1103's min shard is one
  fragment in one tile), so the estimate is the per-pixel mean over all tiles with the tile's gain divided out, keeping
  a pixel only within mean ± 2.5σ at that position and not at code 0 or the top code. Clipping rejected 0.6-1.1% of
  pixels and changed the fit by under 0.001, kept as insurance against heavy debris. The mean is fitted on a 64×64
  block grid with all terms x^i y^j, i+j ≤ 2 (x, y in [-1, 1]) and normalised to mean 1. Measured on RC3-v2 level 4:
  artifact sections 1102, 1103, 1112 had a top-to-bottom ramp of 3.8-5.6 quanta; clean sections 1148, 1149 0.6-1.0;
  degree 3 lowered the RMS residual by at most 0.01 q; the four CCD quadrants were balanced (offsets ≤ 0.08 q). Rejected:
  per-pixel max/min (debris-dominated), degree 1 (misses the curvature), degree 3 (no gain). Not covered: stripes
  repeated in every tile (RC3 1062), which need a per-pixel field. Stored as six coefficients per filter. Applied
  (flagged filters only) where the per-tile gain is applied: assembly and exported tilesets divide each tile by the
  field after the gain; registration inputs and raw-tile pyramids stay uncorrected, so existing mosaics stay valid and
  the camera artifact stays visible for debugging. On RC2 0943 (2.9 q, a 1.9% ramp) the field re-measured from
  corrected tiles fell to 0.004%. Where:
  `nornir_imageregistration/tile_shading.py`, buildmanager TileGains and `importers/shared.SolveImportTileGains`;
  James, review question q001335.
- **2026-12-08 Tile gains: one overlap alone may not set a large gain step, and a step at one place is not a gain.**
  Why: RC3 1217 (gain-first import, nornir 1.7.45) gave tiles 388-389, 408-409 and 424-426 gains of 0.33 and, through
  the capture-order ties, 410 and 416-423 0.45-0.64; divided by those, their film and tissue clipped to code 255. Film
  around a hole read about 25k counts in those tiles and 47k in the tiles captured next to them at the same place
  (0.52-0.55x on every overlap of the region), while tiles 410 and 424 matched their tissue neighbours to 3-7% on their
  other strips, so the ratio was content that changed between exposures, not a gain. The block hung on one accepted
  overlap (426-427 at 3.3x: a specimen edge against film), which a least-squares solve fits with residual 0 whatever
  its ratio. Chosen: an accepted overlap with a gain step above $\ln 1.65$ that is a bridge of the accepted-overlap
  graph is cut, and what it held is placed like any detached set; a detached set scattered over the capture order
  (here three separate runs of two tiles) takes a large step from its overlaps only when clearly dim (gain < 0.3),
  since a gain belongs to the exposures, which run in capture order, and content to a place. A resumed pass or a dying
  beam (one stretch of the capture) and a tile whose four sides agree keep their steps. Result on 1217: those tiles
  1.03-1.08, every other tile scaled by the same 0.99982 (the median anchor), residual MAD unchanged (0.0012); RC3 516 and RC2 224 unchanged; RC2 850
  tiles 1295/1324 from 1.6 to 1.26 (they had hung on one overlap between near-black strips, 292 vs 177 counts).
  Rejected: (1) calling a strip featureless when its spread is at the noise level: on 1220 edge strips of RPC2 raw
  tiles (decimated by 8, as the import measures), empty resin scored 1.08-1.09 (pixel spread over noise) and 1.50-1.70
  (4x4 block means) while low-contrast tissue (cell bodies) scored from 1.10 and 1.53, so no threshold separates them;
  (2) leaving every large-ratio overlap out of the solve: moderate content-change overlaps (0.25-0.3) then set tiles
  398-430 to 0.71-1.87; (3) holding single tiles that read about 0.53x on all four sides (1217 tile 248, RC3 516 tiles
  151, 219, 255; they stay at 0.52-0.60 and did not clip): from medians alone they are indistinguishable from one dim
  exposure, which must be corrected. Where: `nornir_imageregistration/tile_gains.py` (`_cut_unconfirmed_steps`,
  `_place_detached_blocks`); test fixture `tests/fixtures/rc3_1217_overlaps.npz`.

- **2026-11-21 Mosaic translate keeps a tile pair only if its masked NCC is at least half the section median.**
  Stage 5 of masked registration: translate measures each overlap by band-pass + masked NCC (Padfield 2012) instead
  of noise-filled phase correlation. The phase weight could not separate seam pairs with no match anywhere in their
  overlap (RC1_Crush 4: weight 0.38-0.44, masked NCC 0.12-0.18) from real matches (weight 0.6-2.2), and a whole tile
  column followed the seam pairs 600-750 px out. Gate: NCC $\ge$ `MATCH_NCC_RATIO` (0.5) $\times$ the median NCC of
  every pair measured so far in the translate. True matches measured 0.74-1.10 of the median. A/B against HEAD
  (gross error = more than 250 px from a reference layout): RC1 s3 confident pairs improved (41-49 648 to 37 px,
  48-49 292 to 29 px, median 96 to 66 px); RC1 s4's seam column still moved (step 4052-4135 px against ~3300 in the
  2022 layout, HEAD ~3940), cause not found; RC2 0400's worst pair worsened (66 to 152 px), 0800's improved (226 to
  135 px). James chose to publish with these mixed results (2026-11-21); seams are fixed with pins. Rejected: peak
  uniqueness (peak_ratio) as the gate, which did not separate the labelled pairs; 0.65, which dropped more true
  matches on RC1 s3. The translate report now calls an overlap matched when its NCC is significantly above zero,
  using the effective sample size of Clifford et al. (1989) and a 5% false discovery rate over the section
  (Benjamini & Hochberg 1995), replacing half the median, which left 6-9 false seams in each of RC2 0400 and 0800.
  Where: `nornir_imageregistration/arrange_mosaic.py` (`_FindTileOffsets`), `translate_report.py`.
- **2026-11-19 Registration leaves masked pixels out instead of filling them with noise.** Every path used to replace
  masked pixels, padding and rotation corners with random noise and then run a partly whitened phase correlation
  ($|F|^{0.65}$). Near a tissue edge the window is then part noise: the true peak weakens, edge and noise peaks can
  win, and the result is random (StosBrute angle weights varied 11-17% run to run). Pyre's Spacebar was reported
  "terrible around the edges". Chosen: band-pass by normalized convolution, then masked NCC (Padfield 2012).
  Rejected: masked whitened correlation (dividing by the mask overlap after whitening spreads the mask edge over the
  whole surface, since whitening is a frequency-domain operation and the mask is spatial); plain masked NCC (no
  band-pass, so brightness gradients and large structures dominate the peak). Rolled out per path (Pyre Space,
  StosBrute, refine grid, mosaic translate/refine), recalibrating each path's gates on named pairs. The log-polar
  angle/scale estimate keeps noise fill (a Fourier magnitude has no masked form); its candidates are scored masked.
- **2026-12-03 Each coarser level of a crushed section gets its own 8-bit step.** Why: every level was shrunk from
  the level above and rounded back to the level-1 step $k\hat\sigma$; averaging $d^2$ pixels removes the noise that
  dithered those codes, so tissue kept 5-15 levels at ds16-64 (RC3-v2: median 13 codes at ds64, 1496 of 1592
  sections under 32). Float averages restored masked NCC (RC3 521-522 0.015 to 0.130, 522-524 0.108 to 0.177).
  The step is never finer than the averaged noise $k\hat\sigma/d$ and never needs more than 8 bits. Synthetic test
  (tissue 17$\sigma$ wide): distinct tissue values 9 to 126 at ds16, 7 to 170 at ds64; level 1 byte-identical.
  Levels record `CrushStep`/`CrushOffset`, pyramids and tilesets `CrushLevelRule="1"`; levels without them are
  rebuilt by the pipeline. Prune scores are rescaled to level-1 steps (units `Level1NoiseSteps`) so the threshold
  keeps its meaning. Rejected: bumping `CRUSH_VERSION` (it would re-import level 1). James approved 2026-12-03.
  Where: `nornir_imageregistration/noise_crush.py` (`level_params`), `nornir_buildmanager/operations/crushlevels.py`.
- **2026-11-16 Crushed prune scores are in noise steps, threshold 400.** Why: scores (sums of block standard
  deviations in the tile overlaps, Lev4, overlap 0.1) used to be rescaled by 255 / CrushCodeSpan to imitate
  the legacy 8-bit scale. On RC3 the code span (0.01-99.99% of the section's codes) was 3-5x wider than the 2022
  contrast cutoffs, some of which were hand-set, so scores came out 3-5x lower than in 2022 by a different factor
  in each section (5 sections, score ratio matching span ratio within 1-5%) and no threshold meant the same thing
  twice. Scored in the stored codes, one unit is one noise step ($k\sigma$ counts), independent of brightness and
  span. On 7 RC3 sections blank, resin and fold tiles scored 130-510 and full tissue at least 686, apart from
  low-contrast sections (1005 median 579; 516 has no gap at all). James chose 400 (drops 1409's blank tiles but 12,
  25's fold tiles, 1005's 8 worst fold tiles; nothing in 300, 1380, 1382). Rejected: tighter percentiles for the span
  (still per-section), the 2022 cutoffs per section (only where a legacy build exists), 450 and 500 (closer to
  1005's tissue). Where: `nornir-buildmanager/nornir_buildmanager/operations/pruneobj.py` (`CrushedScoreUnits`),
  `scripts/TEMBuildQuantized.sh`.

- **2026-11-01 Translate does not move misplaced blocks automatically; it flags them.** Tried: for each block of
  $\ge 10$ tiles that no matching overlap connects to the main block, assemble both near the seam at ~32 px/pixel,
  score every shift within 3 tile widths by masked NCC (Padfield 2012), rank by Fisher z among shifts with NCC above
  a bar, refine, move, translate again, accept only if the blocks then hold together. On RC3 0800 with a displaced
  block it recovered the shift whenever the block kept a clean seam (86-427 tiles, 3,000-6,000 px, back within
  16 px; full pipeline accepted twice, moved tiles 21-44 px from reference against 7 px run-to-run noise), but missed
  when translate had bent the block (true shift NCC 0.25, 142 px internal spread), and on RC3 0633 accepted a move
  around a blank resin hole that looks wrong (smooth gradients give high NCC without alignment). Rejected as unsafe to
  run unattended; the report now flags such blocks even when no overlap joins them directly, and the fix is a manual
  offset. Details and code: `.cursor/issue-handoff/translate-block-recovery.md`.
- **2026-11-01 StosBrute reseeds the noise generator before each section pair.** Why: the masked-area / padding
  noise came from one process-wide generator, so a pair's result depended on the pairs before it. On a 7-section IDOC
  test volume (6 pairs, Blob at downsample 16, NumPy) two runs of the unchanged code gave different transforms for 5 of
  6 pairs, by up to 56 degrees on a weak pair (the threaded angle sweep draws noise in thread order). With a reseed per
  pair, single-threaded scoring gave byte-identical .stos files whatever ran before; the threaded NumPy sweep still
  varied on 1 of 6 pairs (0.6 degrees). `AlignSections` calls `StosBruteAll` once per block, which registers pairs one
  at a time on the active backend and saves the StosGroup at most every 15 s. A NumPy worker-process pool (2-4
  workers, same outputs) was tried and dropped, because `nornir_imageregistration` keeps pool children off the GPU
  and one CuPy pair (~19-25 s) beats one NumPy core (~73-104 s). Where:
  `nornir-buildmanager/nornir_buildmanager/operations/stos_brute_pairs.py`, `block.py` (`StosBruteAll`).
- **2026-11-01 StosBrute pairs can run in several CuPy worker processes sharing one GPU (`-GpuWorkers N`).** Why: about
  18 of CuPy's ~25 s per pair is host NumPy (log-polar scale search) and the GPU was ~6-12% busy, so N CuPy processes
  interleave their GPU work while each does its host work on its own core. Workers are spawned, never forked (a
  forked child may inherit CUDA state), and opt in with `SetActiveComputationLib(cupy, allow_in_child=True)`; other
  pool children still run NumPy. Measured on the 6 IDOC test pairs (Blob at 16) repeated, Ryzen 9950X + RTX 4500 Ada,
  machine shared with other jobs using 10-19 cores: in process 6.4 pairs/min (GPU 12%), 2 workers 9.9, 4 workers 12.7
  (12 pairs, last round half empty), 8 workers 26.4 (24 pairs, GPU 52% mean, 91% peak); with 28 other cores busy:
  in process 1.7, 2 workers 9.0, 4 workers 12.7, 8 workers 15.8. Outputs were byte-identical for every N (per-pair
  reseed). About 500 MB GPU memory per worker (CuPy pool ~320 MB plus the CUDA context). Main-process prepare and
  publish took 2-9 ms per pair, so it is not the bottleneck. Where: `nornir_imageregistration/computational_lib.py`,
  `nornir-buildmanager/nornir_buildmanager/operations/stos_brute_pairs.py` (`GpuWorkerPairExecutor`).
- **2026-11-01 Translate checks that the mosaic holds together, by image, and applies manual offsets.** Why: on RC3
  1637 a ~300-tile block sits ~5,500 px from its stage positions in the 2022 layout, and the current code leaves it
  at the stage positions, with no warning. Scoring overlaps across that block's boundary (NCC at downsample 32): 2022
  layout median 0.34 (53% of 70 pairs above 0.3), current code 0.03 (none of 32), against ~0.5 inside the blocks. The
  pairs across the join were not reported as failed: translate measured them at a false peak near the stage offset
  and kept them, so a check on translate's own grouping missed it. The check therefore works from the images: score
  every overlap on the final layout, link tiles through overlaps with NCC $\ge 0.5\,\tilde\rho$ ($\tilde\rho$ the
  section median), and flag two components of $\ge 3$ tiles that touch only through non-matching overlaps ($\ge 2$
  scored). RC3 0800 holds as one component of 849 tiles plus 2 singles (median 0.75). Every 1637 layout, 2022
  included, splits into a left block of ~420 tiles and a right block of ~230-280 along a strip of poorly matched
  tiles near $x \approx 57{,}000$-$60{,}000$ px, so neither join is confirmed by the images (the 2022 mosaic is
  known to be misregistered).
  Manual offsets (`*_ManualOffsets.csv`) had been read into `TranslateSettings.known_offsets` and never used; they now
  enter the spring model with 10x the weight of any measured offset (measured weights are scaled down, since
  relaxation asserts weights $\le 1$ and normalizes them per node). Rejected: only widening the pair search; padding
  2 instead of 1 (the 2022 effective value, see f16c0f6 / #195) moved 1637's block 1,800 px of the needed 1,800 in X
  but 1,100 of 5,200 in Y. Where: `nornir-imageregistration/nornir_imageregistration/translate_report.py`,
  `arrange_mosaic.py` (`_apply_known_offsets`), `nornir-buildmanager/nornir_buildmanager/operations/registration.py`.
- **2026-10-31 Mosaic grid refine measures each vertex with the ir-refine-grid estimator.** Why: with the stop rule
  matched, Python still trailed the 2022 C++ grids by 4-33% seam MAE on RC3 (0800, 1061, 1300, 1637). The port had
  replaced the legacy `match_one_pair` with a single-peak phase correlation. The faithful port
  (`refine_shared/legacy_cell_match.py`): low-pass both spectra and the Girod-Kuo cross-power spectrum (reproducing
  the legacy `apply_lp_filter` bug that adds $s_y$ for $s_y^2$), threshold the PDF to its top
  $\min(64/A, \max(5/A, 0.01))$ fraction, cluster 8-connected periodic blobs, keep peaks within 2x of the best,
  reject the vertex when more than 10 remain, then pick among the zero shift and the four wrap permutations of each
  peak by $-\mathrm{NCC}$ of the moving cell against the whole fixed tile, a pixel counting as valid when inside the
  tile buffer. RC3 0800 seam MAE 0.0859 / p90 0.1449 vs C++ 0.0857 / 0.1432 (0.1007 / 0.1509 before); Grid690 0.0824
  vs golden 0.0901. Rejected: further tuning of the single-peak path. Where:
  `nornir-imageregistration/docs/refine_grid_step_inventory.md` rows 15-17.
- **2026-10-30 Mosaic grid refine stops on the legacy mean shift, in full-resolution pixels.** Why: the Python port of
  ir-refine-grid stopped on the max $|s|$ component (non-monotonic, follows the noisiest vertex) and compared
  working-resolution shifts with a threshold the C++ tool applies in full-resolution pixels (`-sp` sets the ITK tile
  spacing), a 4x looser stop at `-sp 4`. The stop metric is now
  $\bar{s} = \frac{d}{2V}\sum_{v}(|s_{v,x}| + |s_{v,y}|)$ over all $V$ vertices of all tiles, $d$ the downsample;
  refinement stops when $\bar{s} \le \tau$ or $\bar{s}$ fails to fall. RC3 0800: 5 passes, seam MAE 0.1007 (max rule
  0.1000 after 4; working-res mean 0.1061 after 2; C++ 0.0857). RC3 1061: 0.0933 against 0.1011 (C++ 0.0831). The
  stop explains under half the gap to C++; the rest was the per-vertex estimator (2026-10-31 entry above). Rejected:
  working-res mean (stops after 2 passes). Where: `nornir-imageregistration/nornir_imageregistration/local_distortion_correction.py`
  (`_refine_tileset`), `nornir-imageregistration/docs/grid_refine_stos_vs_mosaic.md`.
- **2026-10-30 Grid-refine and translate throughput: process-pool prewarp and pass-wide FFT batches on both
  backends.** Why: on 850-tile RC3 sections the GPU ran at a median 10% SM and the host at 1-2% CPU; CuPy prewarp
  from threads took 188 s against 17 s for the NumPy process pool (RC3 1061, 2 passes, 128 cores), and per-pair FFT
  batches held ~121 cells. Output-neutral (bit-identical on Grid690; CuPy vs NumPy 2e-7 px mean on RC3 0800). Rejected:
  thread-parallel tiles (measured regression, GIL and single CUDA stream). Where:
  `nornir-imageregistration/docs/mosaic_refine_grid_gpu_assessment.md` (Full-section throughput).
- **2026-10-30 Import crushes raw TEM tiles by default (`-NoCrush` opts out), at $k = 2.5$ true sigma.** Why: on three
  4080² uint16 tiles (`C:\Temp\000-002.png`, 2026-09-26 prototype) $k = 2.5$ keeps 34-39 levels (tissue p0.5-p99.5
  spans 10-17) at 4.65-4.79 MB, 86% below raw (33.3 MB) and about 56% below today's stretched 8-bit PNG (~10.5 MB);
  10.2 TB of raw tiles would be about 1.45 TB. The September prototype's "90% at 3 sigma" summed the Haar HH without
  the 1/2 factor (2 sigma on synthetic $\sigma = 10$) and averaged in a structure-inflated patch estimate, so its step
  was about 6 true sigma: 15-21 levels and RMS error 1.73 sigma, larger than the noise removed. Rejected: $k = 3$ (86%,
  29-34 levels, user preferred the level count of 2.5), $k \approx 6$ (above), per-tile steps (tiles in a section would
  have different units, breaking the section histogram, contrast and assembly), TIFF+DEFLATE (4.6-5.1 MB vs PNG level 6
  4.3-4.4 MB, and a changed tile extension would rewrite every `.mosaic` and checksum), PNG level 9 (5-6 s/tile).
  An existing uncrushed `Raw8` is never replaced, so re-importing to add sections does not rebuild old ones. Prune
  scores of crushed tiles are scaled by $255/(q_{\max} - q_{\min})$ of the section cutoffs so existing thresholds keep
  their meaning. Where: `nornir_imageregistration/noise_crush.py`,
  `nornir-buildmanager/nornir_buildmanager/importers/{shared,idoc,mrc}.py`, `operations/pruneobj.py`
  (`CrushedScoreScale`).

- **2026-10-26 Pyre holds images deeper than 8 bits as float32; 8-bit images stay float16.** Why: float16 keeps 11
  significant bits, so a 16-bit image loses about 5 bits in Pyre. Save Warped Image of a real 16-bit TEM tile
  (`nornir-testdata/Images/16-bit/10000.tif`, identity transform) matched the source at 34.3% of pixels with errors up
  to 16 levels when held as float16, and at 100% as float32. float16 represents every 8-bit level exactly, so 8-bit
  images keep it. Cost: 16-bit images use twice the memory (4080 x 4080: 32 to 64 MiB). Rejected: changing the library
  default `default_image_dtype()` (doubles memory in the build pipeline too); re-reading the source file at export
  time (registration would still see the reduced precision). Where: `nornir-pyre/pyre/viewmodels/imageviewmodel.py`
  (`working_float_dtype`), `nornir-pyre/pyre/state/imageloader.py`.
- **2026-10-26 Integer images to float16 are scaled in float32.** Why: `ImageParamToImageArray` cast to float16 and
  then divided by the integer maximum, but that maximum (65535 for uint16) is above float16's largest value, 65504.
  Every 16- or 32-bit image raised an overflow (the package sets `np.seterr(over='raise')`) or, without that setting,
  would load as all zeros, so Pyre could not open 16-bit images (the 1.8.1 installer included). Only that case now
  divides in float32, one row slab at a time; 8-bit images and float32/float64 conversions keep the original expression
  and are pixel-identical to before on real 8-bit mosaic and Blob images and on 16-bit TEM/SEM tiles; 16-bit to float16
  is within 2.4e-4 of a float64 reference. Where: `nornir-imageregistration/nornir_imageregistration/core/_core.py`
  (`_int_image_to_unit_float`, `4358e8d`).
- **2026-10-26 Save Warped Image warps the source image into target space, at the source file's bit depth.** Why: it
  warped the target image onto a source-sized canvas. On a real StosBrute64 pair
  (`100-101_ctrl-TEM_Blob_map-TEM_Blob.stos`) the export now matches `TransformStos` (correlation 0.998, target shape
  683 x 682). The default "PNG 16-bit" choice also wrote 8-bit sources as 16-bit PNGs; the export depth is now capped
  at the source file's depth. Where: `nornir-pyre/pyre/common.py` (`warped_image_export`),
  `nornir-pyre/pyre/ui/windows/stoswindow.py` (`onSaveWarpedImage`), `4eb7418`.
- **2026-10-26 Save STOS: `ControlImageDim` from the target image, `MappedImageDim` from the source.** Why: Pyre wrote
  them swapped (in `StosState` the deprecated "Fixed" names hold Source), and `StosFile.Save` keeps preset sizes, so
  every `.stos` Pyre saved with differently sized images carried swapped sizes. They feed the grid transform's bounds
  and the refine plausibility check. Files saved before nornir-pyre `6cb309f` with unequal image sizes keep the swap
  until saved again. Where: `nornir-pyre/pyre/common.py` (`stos_image_dims_from_stos_config`).
- **2026-10-22 Pyre composite view: solve $T(\ell) = d$ instead of applying $T^{-1}$ once (formula above).** Why: mesh
  forward and inverse triangulate different point sets and RBF fits two separate functions, so $T(T^{-1}(p))$ missed
  $p$ by up to 15 px (mesh) and 5 px (RBF) on a jittered 8x8 grid; each registration re-centred through it, and the
  view crept about 45 px over 40 results. With the solve the worst miss is 0.026 px (mesh, 300 points, mean about 6
  single-point transforms) and 0.01 px (RBF); the re-centred framing is also pinned so it cannot move. Rejected: 4
  steps (worst 0.88 px on mesh). Where: `nornir-pyre/pyre/views/composite_display.py`.
- **2026-10-22 Pyre: a held Space registers each point once per hold.** Why: key auto-repeat (about 30 presses/s)
  re-registered the hovered point every 100-200 ms, and point alignment is not idempotent at subpixel level: the point
  moved 0.3-1 px on every repeat indefinitely (process pool, synthetic image). The user chose once per point per hold
  over once per key press and over continuous re-registration. Where:
  `nornir-pyre/pyre/controllers/control_point_registration_queue.py` (`SpaceHoldRegistrations`).

- **2026-11-21 Masked StosBrute: exhaustive angle x scale grid evaluated at 512 px, plateau rescored at full resolution.** Why: masked NCC (stage 3) costs 80-140 ms per pose, and the full grid (about 360 angles with flip x 28 scales, ~8000 scores) took ~640 s per RC1 ds64 pair on srv, about 2 weeks for 2049 pairs. The grid stays exhaustive; only its resolution changes. Every coarse entry within 90% of the best significance is rescored at full resolution (3-12 entries, each at its angle and sweep neighbours on the circle), because at 512 px the significance is flat over neighbouring scales (RC1_Crush 3-2: 0.958-0.988 within 5%) and a fixed top 3 missed the full grid's seed. Validated on 14 RC1_Crush full-grid pairs (ds64 Blob, masks, flip): poses match within the final refine's run-to-run spread (worst 6-1: -0.25% significance, 10.5 px at ds64) or score higher (5-2: +31%); on 3-2 both pick the identical seed. About 3-5x faster. A winner under 2x the best peak at another angle is logged as weak (clean pairs: 6-25x). Rejected: searching scale only near 1.0 (misses real scope differences; needs an option); the phase-correlation coarse grid (noise-filled, fell back to the full grid on masked pairs). Where: `nornir-imageregistration/nornir_imageregistration/stos_brute.py` (`_find_best_angle_with_coarse_grid`, `_masked_coarse_plateau`).
- **2026-10-26 Exporter window placement: quarter-step lattice rejected; free placement under consideration, not implemented.** Why: on RPC2 (set v3, `shapes.jsonl`, outlines simplified so approximate) 2,388 of about 5,500 masks that fit one 1024 crop sit between half-step (512 px) lattice positions and are split by the tile-aligned phase search (location 29308: 641 x 419 px, split 6% / 94%). A quarter-step lattice would fix only 1,234 of them; centring a window on the mask (clamped to contain the padded bbox) fixes all. The trainer sees one image per example with no tile-grid awareness, and the client/server fuse aligned 1024 cells at inference, so whole-object crops match inference better than clipped fragments. Image sharing (`group_windows`, identical windows only) is 1.8% of RPC2 v3 images (953 of 52,332), so a mask-specific window costs little. Rejected: quarter-step lattice (user, 2026-10-26; half the cases remain). Open: effect on training is unmeasured; needs a v4 export and a fixed whole-mask validation set. Any change is a new set number (`Training-set-naming.mdc`). Where: `nornir-buildmanager/nornir_buildmanager/operations/segmentationtraining/geometry.py` (`place_mask_windows`).
- **2026-10-26 Pyre point registration: send CPU transforms to pool workers; one hovered point per press.** Why: on a real STOS pair (3248 points, CuPy) a point took 3.4-10.1 s because the GPU grid/mesh transform was pickled to each cold worker, which started CUDA and compiled kernels (2.6-2.9 s per worker); a CPU rebuild of the transform brings it to about 0.12 s warm and 0.5-0.6 s on a worker's first task. Hover-and-Space also added the hovered point to the shared selection, so press N aligned N points; each press now aligns one. The CPU and GPU snapshots differ by a median of 0.7 px (max about 3 px on 30 points), within the run-to-run variation of about 0.9 px, and both are equally accurate against a synthetic ground truth. Rejected: killing in-flight pool workers on cancel (the pool is shared; results are discarded instead). Where: `nornir-pyre/pyre/controllers/transformcontroller.py`.
- **2026-10-25 Carry at export, not in the trainer.** One implementation of the carry for circles and polygons, matched
  to Viking's production carry, with per-circle provenance so a new correction set or an edited annotation re-carries
  only what changed. All linked circles are exported with their overlap; the trainer filters (threshold changes need no
  re-export). Links alone decide what is carried: a link between a circle and a polygon means the process continues, so
  no terminal flag is needed.
- **2026-10-25 Links must include circles.** `shapes.py` links only polygon locations, so circle-polygon links were
  dropped. In the v5 data only 619 of 40,998 RPC1 locations and 581 of 13,024 RPC2 locations had a linked outline 1-2
  sections away, and the trainer's adjacent-polygon prompt realised 0.7% of its 15% share.
- **Exporter writes true circle radii** (nornir `3b6fe2f` removed `-CircleDiameterScale`): the scale is a training
  choice and can change without a re-export.
- **2026-12-08 Imported filters record the release that wrote their tiles (`ImportVersion`, `ImportRevision`).** James
  asked for it so a volume says which import code produced each section's tiles. Stamped only when the import writes
  tiles into the filter: a re-run that writes nothing leaves the metadata untouched, and old sections are not stamped
  with a release that did not make their pixels (for the same reason `AdoptVikingVolume`, which only moves Viking-era
  tiles, records nothing). The release comes first from a source checkout the code runs from (`VERSION` plus the
  full git SHA, `-dirty` with uncommitted changes in the build packages), then from the image's
  `/etc/nornir-image-info`: the dev container carries an image info file but runs editable installs of the mounted
  checkout. Neither attribute feeds a checksum, so nothing downstream rebuilds. Where:
  `nornir-shared/nornir_shared/release.py`, `nornir-buildmanager/nornir_buildmanager/importers/shared.py`
  (`StampImportVersion`).
- **2026-12-10 A seam of poorly matching overlaps is flagged only on evidence of misplacement.** The translate
  report's seam check (a line of unmatched overlaps inside one matched group) flagged every line of low-NCC overlaps.
  In a 4-connected grid, adjacent tiles never share a direct neighbour, so on low-texture tissue the join between the
  two halves of SerialEM's centre-outward capture (about 82 min apart, Dominic organoid capture) flagged in every
  section. James: the standard capture pattern "should not be setting off alarms at all". Now each seam overlap's best
  masked-NCC match is measured. A pair counts as misplaced when that match is clean (peak ratio ≥ 1.3; RC1 0004 pairs
  near their match had 1.45-6.4, pairs matching nowhere 1.01-1.11) and lies more than 128 full-res px from the
  placement (a relaxed layout sits a median 9-14 px from its peaks). The seam flags only with two or more misplaced
  pairs. The case the check was built for (RC1_Crush 4 column misjoin, RC1 0004 2022 layout) still flags: two clean
  matches 199 and 183 px off, pointing in opposite directions, so the rule asks for two independent far pairs rather
  than one shared direction. Where: `nornir-imageregistration/nornir_imageregistration/translate_report.py`
  (`_find_seams`, 8987964).
- **2026-12-10 Each quantized tile carries its section's shade field (`nornir_shade` PNG chunk).** The field stays out
  of the pixels: rewriting level 1 corrected would round every code a second time. Corrections are applied on read
  (Assemble, AssembleTiles). James (q001406, q001411): a client must otherwise do more than divide, so "put the
  polynomial in the quantized image meta-data of each tile image. At least that way it travels with the image. Old
  viewers ignore it, and sophisticated viewers can do the extra math." The chunk holds the six mean-1 coefficients in
  image-normalized coordinates (one set serves every pyramid level), the flag and a checksum. A reader evaluates
  1/f once per section and tile size, then one multiply-add per pixel (James's cost concern). Existing tiles get it by
  a header splice that copies IDAT byte for byte and restores the file time: 7.5 ms per 4096² tile against 326 ms to
  re-encode. Where: `nornir-imageregistration/nornir_imageregistration/tile_shading.py` (`SHADE_PNG_TEXT_KEY` spec,
  6b5f8fa), `nornir-buildmanager/nornir_buildmanager/operations/tilegains.py` (`StampShadeChunks`, cd13fce).
- **2026-12-14 Tiles across a tissue/resin edge are left out of the shade field; every section's field is applied.**
  On RC2-v2 0011 the correction made tile overlaps worse (median mismatch 1.12% raw, 8.11% corrected). James asked
  for proof. Refitting without the 18 tiles that straddle the diagonal tissue/resin boundary gave 0.86 q and 1.29%:
  their shared orientation had printed a 6.06 q ramp into the clipped mean, which per-pixel sigma clipping cannot
  reject because a third of the tiles agree. Rule: a tile whose own degree-2 surface (divided by its mean) spans more
  than 3 times the median tile's, and at least 5% of its mean, is left out. Real shading is in every tile, so it raises
  the median and leaves a shaded section's tiles in. RC2's sweep over 0011, 0033, 0377, 0224 and 1379: a ratio of 4
  missed 3 of the 18; 3 took all 18 (plus 7) and left 0033 and 0377 corrected as before (0.354%, 1.07%); 2 began to take
  real tiles (197 of 883 on 1379). 0011 stays flagged at 0.90 q with mismatch at no-field level (1.20%). A residual
  per-tile alternative (each tile's departure from the median surface) chose identical sets on 0011 and more tiles
  elsewhere, so it was dropped. James then chose to correct every section (RC2-v2 "Yes", RC3-v2 "Every section"): the
  flag is kept as a recorded judgement only. TileGains refits fields from the old method once (`FIELD_VERSION` 2 in
  the checksum). RC2-v2 0224's worst overlaps (p95 16.5%) are tissue-on-tissue in one band of stage positions with or
  without the field, so they are a registration problem, not shading. Where:
  `nornir-imageregistration/nornir_imageregistration/tile_shading.py` (`mixed_tiles`, `MIXED_TILE_RANGE_RATIO`,
  f10ffce), `nornir-buildmanager/nornir_buildmanager/operations/tilegains.py` (`_has_mean_code`, f6d9520).
- **2026-12-10 Translate keeps a pair below the NCC cut when its peak is clean (peak ratio ≥ 1.5).** The cut
  (0.5 × the section's median masked NCC) measures how much texture two tiles share, not whether their best shift is
  unique. On the Dominic organoid capture (noisy, low texture) true row-to-row matches scored 0.09-0.19 against a cut
  of about 0.11, were dropped, and SerialEM's 150-300 px stage backlash stayed in the layout (verified by eye on
  2616562 136-159). Calibration of translate's own peak ratio: pairs that fail the cut and match nowhere 1.01-1.37
  (RC1 0004, 14 pairs) and 1.22-1.31 (RPC3 0400); kept pairs that agree with the layout, 5th percentile 1.91 (RC1 0004)
  and 1.64 (RPC3 0400); unrelated synthetic tiles 1.00-1.12. RC1 0004 and RPC3 0400 translate byte-identically before
  and after. Open: at very low texture (median NCC about 0.1) the existing cut already admits flat-peak false matches
  (ratio about 1.05); rejecting those would change the long-stable path and is left separate. Where:
  `nornir-imageregistration/nornir_imageregistration/arrange_mosaic.py` (`_FindTileOffsets`,
  `MATCH_CLEAN_PEAK_RATIO`, 38f411f; held, then re-applied as 4e87df2 after James confirmed the clean peaks are real
  row slips, q001414 and q001415).
- **2026-12-11 Translate places a warped pair by the centre third of its overlap and reports the warping.** On the
  Dominic organoid capture (2616562) the two halves of SerialEM's centre-outward capture, about 82 min apart, meet
  along a join where the tissue has warped between captures: the overlap's centre aligns while its ends are offset in
  opposite directions (James: the tissue may be undercooked). The whole overlap's best match then follows whichever
  end matches best; on 13-258 it lay 77 px from the centre third, and James placed the pair at (-85, 3490) where the
  centre third measured (-81, 3491). Each pair is now also measured in thirds along the overlap's long axis (at ds8,
  for cost). A pair counts as warped when all three thirds pass the NCC cut (a clean peak alone is not enough: RC1
  0004 thirds with NCC 0.15-0.25 had clean false peaks 1,800-2,700 px away); when its end thirds, after removing the
  section's median end-minus-centre shift per axis, differ by more than 40 full-res px and point in opposite
  directions; and when the whole overlap's match lies more than 32 px from the centre third. The median removal is
  needed because lens distortion alone gives every side-by-side Dominic pair ends about 50 px apart. Calibration after
  removal: within one capture half p99 42, max 51 (430 pairs); across the join p50 71, p90 90 (27 pairs); RC1 0004
  pairs with three matching thirds max 52, but their whole match sat within 26 px of the centre, so the second test
  keeps them out. Result: RC1 0004 and RPC3 0400 translate byte-identically with 0 warped pairs; Dominic has 22
  warped pairs, all on the join, and 13-258 lands 39 px from James's placement (124 px before). Warping is reported
  (TranslateReport v4 `warped_pairs`, a `capture_warnings` line, and a magenta/green `<OutputTransform>_Warp.png` of
  the worst pair for Slack) but does not by itself ask for review. Cost: Dominic 214 to 229 s; RC1 0004 224 to 257 s.
  Where: `nornir-imageregistration/nornir_imageregistration/arrange_mosaic.py` (`overlap_is_warped`,
  `WARP_MIN_END_SHIFT_PX`, `WARP_MIN_CENTRE_SHIFT_PX`, `THIRDS_DOWNSAMPLE`, 6a2e8a6),
  `nornir-buildmanager/nornir_buildmanager/operations/registration.py` (a1978ad).
- **2026-12-12 Translate also tries a 256 px window at the centre of every overlap; the warp test is a separate
  spot check.** James: "use the center 1/3, if it is at least 256px in one dimension, and see if a higher score can be
  obtained. If it can, use that offset", then "Just take a 256px window from the center if it will fit." Each pair's
  centre window (256 px of the correlated images along the overlap's long axis, the overlap's full width across it)
  is measured with the same band-pass and masked NCC. Its offset is used when its NCC r is higher than the whole
  overlap's. The score is r, not the weight atanh(r)·√n, which grows with area. The section median that sets the
  match cut still uses the whole overlaps' r. On the Dominic organoid capture (2616562, ds4, 482 tiles) the window
  won on every pair (915 of 915). The layout's seams went from 70 (7 flagged, 28 misplaced peaks) with whole overlaps
  only to 18 (1 flagged, 2 misplaced), and pair 13-258 moved from 120 px to 46 px from James's placement. On RC1 0004
  (Raw8 ds4) the window never won and the layout was identical. The smaller window's maximum r is biased upward
  (fewer samples), which may explain part of the clean sweep on Dominic. The 2026-12-11 warp test (thirds) left
  translate. It now runs as its own pipeline (`WarpCheck`) on a translate mosaic, which the capture watcher queues as a
  job after each import. It measures every overlap on the return seam, where SerialEM's centre-outward capture
  returns to tiles the beam already exposed (tile numbers at least 25% of the tile count apart), plus 5% of the other
  overlaps (at least 32, fixed seed). Those supply the section's lens-distortion pattern. Where:
  `nornir-imageregistration/nornir_imageregistration/arrange_mosaic.py` (`CENTRE_WINDOW_PX`, `find_warped_pairs`),
  `nornir-imageregistration/nornir_imageregistration/warp_check.py`,
  `nornir-buildmanager/nornir_buildmanager/operations/registration.py` (`CheckTranslateWarping`).
  On the RC2 IDoc test sections (690-697, 4 tiles each) the window also won every pair, moving tiles up to 30 px.
  Grid seam MAE was unchanged except on 693 (0.105 with the window vs 0.085 without); James judged 693's Grid with
  the window the better one (q001931). StosBrute16 poses scored the same contrasted masked NCC both ways (±0.01) and
  James judged five of six usable and better with the window (q001973-q001978); their brute weights (2.4-2.9) fall
  under the 3.0 ambiguity cutoff while the weight does not separate the one wrong pose (696-695, 2.40) from the
  usable ones (2.45-2.91), and NCC does (0.01 vs 0.11 and up).
- **A finished log-polar pose is checked by masked NCC; a low score triggers a full brute-force sweep (2026-12-14,
  James q001990).** Log polar can lock onto a wrong angle with a confident angle peak, so its ambiguity fallback never
  runs: RC2 IDoc 696-695 returned 174 deg flipped (angle peak ratio 2.23) against a true rotation of about -97 deg.
  After the flip decision, the pose's masked NCC r (band-passed images, masks applied) is compared with
  `LOGPOLAR_POSE_MIN_NCC = 0.15`; below it, an upright and flipped brute-force sweep runs and the pose with the
  highest masked significance (atanh(r)·√n) wins, log-polar pose included. On the six IDoc pairs the right
  log-polar poses scored r 0.25-0.32 and were kept; the wrong ones scored 0.08-0.09 (696-695; 691-693 in one run)
  and were replaced (score_stos 0.185 and 0.142), at 56-66 s per checked pair. The 690-691 test fixture's bundled
  StosBrute16 reference (0.87 deg) turned out not to be the true pose (masked NCC -0.006, misaligned overlay; the
  81 deg pipeline pose scores 0.133), so the angle test now expects the verified pose.
  Code: `nornir-imageregistration/nornir_imageregistration/stos_brute.py` (`_brute_force_rescue`); tests
  `tests/test_logpolar_pose_check.py`.

## Discussion points

- Measured pixel noise is shot-noise-shaped but far below what the camera's counts-per-electron predicts. Binned
  variance against mean is linear (r 0.95-0.998). RC2 Gatan tiles (2012, `nornir-testdata` RC2_Micro/17): effective
  gain 1.2-2.1 counts/e⁻, read noise near 0, $\sigma^2/S$ 1.3-1.45. OneView tiles (`Y:\AshCameraTest`, Aug 2026; RPC3's
  2023 idoc records `CountsPerElectron = 115.93` for that camera): effective gain 0.44-1.22, so pixel sigma is 130-155
  counts where Poisson at 116 counts/e⁻ predicts ~1,600. Likely cause: the scintillator spreads each electron over many
  pixels (neighbour correlation 0.87-0.99, partly structure). So the step must come from measured pixel noise, not
  from `CountsPerElectron`; the latter is useful for expressing codes in electrons (one $k = 2.5$ OneView step is about
  3 e⁻). (2026-10-30, `photon_transfer.py` in the session scratchpad.)
- One section-wide step is coarse in dark regions and fine in bright ones because shot noise grows as $\sqrt{S}$; a
  variance-stabilising transform before quantizing would equalise it (open question below).

- Registered (warped) images exported from Pyre's Save Warped Image before nornir-pyre `4eb7418` (2026-10-26) are
  the target image warped by the source-to-target transform, not the source image in target space; they should be
  re-exported. When the swap was introduced is not established (verify).
- Linked annotations across sections are sparse in the exports so far; link coverage, not model capacity, limits how much
  adjacent-section prompting can be trained.

## References

- Anderson, J. R., et al. (2009). A computational framework for ultrastructural mapping of neural circuitry. *PLoS
  Biology* 7(3), e1000074. (verify) Used for: the serial-section registration workflow nornir continues.
- Anscombe, F. J. (1948). The transformation of Poisson, binomial and negative-binomial data. *Biometrika* 35(3/4),
  246-254. doi:10.2307/2332343 (verify). Used for: the planned variance-stabilised crush ($2\sqrt{N + 3/8}$).
- Benjamini, Y., & Hochberg, Y. (1995). Controlling the false discovery rate: a practical and powerful approach to
  multiple testing. *J. R. Stat. Soc. B* 57(1), 289-300. doi:10.1111/j.2517-6161.1995.tb02031.x (verify). Used for:
  calling a section's overlaps matched at a 5% false discovery rate in the translate report.
- Clifford, P., Richardson, S., & Hemon, D. (1989). Assessing the significance of the correlation between two
  spatial processes. *Biometrics* 45(1), 123-134. doi:10.2307/2531734 (verify). Used for: the effective sample size
  of an overlap NCC, since neighbouring pixels are correlated.
- Donoho, D. L., & Johnstone, I. M. (1994). Ideal spatial adaptation by wavelet shrinkage. *Biometrika* 81(3),
  425-455. doi:10.1093/biomet/81.3.425 (verify). Used for: the MAD/0.6745 noise estimate on the finest wavelet subband.
- Padfield, D. (2012). Masked object registration in the Fourier domain. *IEEE Transactions on Image Processing*
  21(5), 2706-2718. doi:10.1109/TIP.2011.2181402 (verify). Used for: masked NCC over every shift in the set-aside
  translate block recovery (`.cursor/issue-handoff/translate-block-recovery.md`), and the masked registration surface
  (`nornir_imageregistration/masked_correlation.py`).
- Knutsson, H., & Westin, C.-F. (1993). Normalized and differential convolution: methods for interpolation and
  filtering of incomplete and uncertain data. *Proc. IEEE CVPR*, 515-523. doi:10.1109/CVPR.1993.341081 (verify).
  Used for: band-passing only the valid pixels before masked NCC.

## Open questions for a paper

- Carry accuracy: carried-centre error against Viking's production carry and against the linked polygon, per volume.
- ~~Mosaic grid refine vs ir-refine-grid: which per-pass step differs~~ answered 2026-10-31: the per-vertex
  estimator. Still to measure: whether the legacy estimator closes the gap on RC3 1061, 1300 and 1637 as on 0800.
- Crushed tiles: effect on mosaic registration (seam MAE and offsets vs `-NoCrush` on the same sections), on SAM2
  training and inference when both use crushed tiles, and visible banding in Leveled/Viking views (only 10-17 codes
  span the tissue). Whether an Anscombe-stabilised crush in electron units (gain from `CountsPerElectron` or a
  per-section photon-transfer fit) keeps fewer levels for the same fidelity.
