---
name: repair-section-registration
description: >-
  Repair a section's slice-to-slice registration (.stos) to its neighbours: re-register only the stale pairs after a
  mosaic repair (rebrute_pairs, StosBrutePair, refine Grid32/Grid16), respect hand fixes in Manual folders, carry an
  old pose through a repaired mosaic (pose_check), score poses with contrasted masked NCC (score_stos), and get
  James's hand registration through the review service (a Pyre task, or a section-pair image_overlap with rotation and
  scale converted by similarity.py). Use when a section pair registers wrongly (wrong pose, whole section rotated,
  folded section, pair scoring near 0), after a mosaic repair made a section's stos stale, or when writing back a
  Pyre or web placement. Mosaic (.mosaic) repair is the rescue-damaged-section skill; asking James is the
  review-service-questions skill.
---

# Repair a section's registration to its neighbours (.stos)

A `.stos` maps one section (mapped) onto its neighbour (control); pair names are `<mapped>-<control>`. This skill
covers fixing those. Fixing the tile layout inside one section (`.mosaic`) is
[rescue-damaged-section](../rescue-damaged-section/SKILL.md); the two share less than one would expect (James,
2026-12-03: "other than using phase correlation the overlap is less than one would expect"). Standing rules:
[Questions-and-proving-fixes](../../rules/Questions-and-proving-fixes.mdc) (evidence before "fixed"),
[Stos-overlay-contrast](../../rules/Stos-overlay-contrast.mdc) (Leveled/Quantized with masks, contrast over masked
tissue, trust James's hand fixes), [Shared-checkout-safety](../../rules/Shared-checkout-safety.mdc). On the srv build
hosts the `nornir-stos-check` skill (`nornir-docker/agent/skills/nornir-stos-check/SKILL.md`) has the Manual-override
paths and which TEMAlign steps to rerun for each kind of fix.

Scripts are in [`scripts/`](scripts/). Run Python as `venv\pyre314\Scripts\python.exe`.

## Shared with mosaic repair

Link, don't duplicate:
- **Phase correlation / masked NCC scoring and the noise-floor idea:** `crosscheck_pairs.py` and the mosaic skill's
  step 4. A stos score is only meaningful against what wrong poses score on the same pair.
- **Masks:** Assemble masks for every image, as in the mosaic skill and the Stos-overlay-contrast rule.
- **Contrast for review:** the Stos-overlay-contrast rule; crushed images are stretched by the section's own
  percentiles (`../rescue-damaged-section/scripts/rescue_images.py`).
- **The review service** (question types, how to ask, submit/answers/nudge/applied/finalize):
  [review-service-questions](../review-service-questions/SKILL.md).

## Decision procedure

1. **Is it a stos problem at all?** A whole section rotated against its neighbours is a stos problem, not a mosaic
   misjoin (RC3 258: the whole section rotated about 110°). A section whose tiles disagree among themselves goes to
   the mosaic skill first; its pairs are re-registered after the mosaic is installed.
2. **Which pairs.** After a mosaic repair, only the repaired sections' own pairs (`rebrute_pairs.py <vol> check`).
   A single missing pair: `nornir-build StosBrutePair <volume> -Control <c> -Mapped <m> -Downsample 64 -Filters Blob`.
3. **Hand fixes first.** Look in `StosBrute64/Manual/` and `Grid32/Manual/` before any rerun: a Manual file wins over
   anything the pipeline computes, and an old one blocks a new seed (below).
4. **Re-register** the chosen pairs (masked StosBrute, then refine Grid32 and Grid16), below.
5. **Score** each new pose against the old one with `score_stos.py` at ds32 or finer, and look at a full-resolution
   centre crop of the contrasted overlay. Accept a masked redo only when no pair gets worse by more than 0.02 (RC1).
6. **Pose still wrong** (scores near 0 at ds32 on Leveled, doubled structures in the overlay, a fold, a rotation the
   brute misses): ask James for a hand registration on the review service (below), write it back as the pair's Manual
   file, and re-run the pipeline from the step that file feeds.
7. **After the pairs are right:** SliceToVolume and the volume steps (image 1.7.22 or later; see Pitfalls).

| Symptom | Method | Tool | Stop check |
|---|---|---|---|
| Repaired section's pairs stale | masked StosBrute for those pairs only | `rebrute_pairs.py run`, or `StosBrutePair` | no pair worse by > 0.02 |
| Repair barely moved the frame, hand fix exists | keep the Manual file | `pose_check.py` (median distance) | carried pose agrees with the new pose |
| Repair moved the frame, hand fix exists | carry the hand fix through the old->new mosaic map | `pose_check.py --write-carried` | James accepts the carried file before it replaces his |
| Pair scores near 0 | suspect the pose, not the contrast | `score_stos.py` at ds32/ds16 on Leveled | the old/2022 pose scores the same on the same images? |
| Whole section rotated, folded section | James's hand placement (web or Pyre) | section-pair `image_overlap` + `similarity.py`, or Pyre `task` | contrasted overlay without doubled structures |

## Re-registering a repaired section to its neighbours (RC2-mirror, 2026-11-21: 1034, 510)

- Only the repaired sections' own pairs go stale (they are never controls). `scripts/rebrute_pairs.py <vol> check`
  lists them; `run <mapped>:<control> ...` re-runs masked StosBrute64 for just those pairs (AlignSections would redo
  every stale pair, including sections still waiting on Pyre merges). Leave `AngleSearchRange` None, never `""`: an
  empty string restricted the search and gave a wrong 110-degree pose.
- A single missing pair: the `StosBrutePair` pipeline (masks on, flip check on; a current `.stos` for the pair is
  kept, so delete it to recompute). RC1 used it for single missing pairs after a masked redo of the rest.
- Then `RefineSectionAlignment ... -MappedSections <list>` for Grid32 (CellArea 512, Spacing 384) and Grid16 (from
  Grid 32; CellArea 256, Spacing 192), as RC2's 2026-09 runs did.
- **Check `Grid32/Manual/` first.** A hand fix there always wins (the refine skips the pair), and it is in the OLD
  mosaic frame. `scripts/pose_check.py` carries it through the old->new tile mapping and compares any pose against
  it; `--write-carried` writes the carried fix. If the repair barely moved the frame (1034: 0.3 ds32 px) the fix still
  applies; if it moved (510, re-translated), propose the carried file to James before replacing his Manual file.
- **After every install, per neighbour pair** (RC2, 2026-12-03: 515-516, 11-13): if `<group>/Manual/` holds a hand
  fix, carry it (`pose_check.py --write-carried`, original backed up) and write it back to Manual, then rebrute and
  refine. A StosBrute64 Manual applies only when the brute step runs: rebrute first, or Grid32 refines from the stale
  old brute (RC2's first 11-13 pass did). Carried fixes beat the auto refine there: Grid16 0.250 vs 0.170 (515-516),
  0.307 (11-13).
- **After a group-wide redo (e.g. masked refine), score every changed section against both neighbours in volume
  space**, damaged and leaf sections included. Use block NCC (about 4.5 µm blocks, old SliceToVolume from the backup
  against the new one), with the untouched neighbour pair as a control. Treat a drop as a regression even when both
  pair scores are low. RC1 222 (damaged leaf, 2026-12-07): the pair NCC moved only 0.075 → 0.056 and was waved
  through as "low in both". In volume space its block median fell 0.37 → 0.15 against 221 and 0.23 → 0.13 against
  223, while the 221-223 control stayed at 0.31. Annotators found it first (links grew to 5-11 µm).
- **An old Grid32/Manual blocks a new seed** (RC3, 2026-12-03): a new brute or hand seed for the pair is ignored while
  the old Manual file is there. Move it aside only after James agrees the new seed replaces it.
- Score with `scripts/score_stos.py` (Leveled + Assemble masks, high-passed and stretched over tissue, per the
  Stos-overlay-contrast rule), old .stos on the old images from the section backup vs new on new, and look at a
  full-resolution centre crop of the overlays: ds64 brute scores are near zero and cannot rank poses. Score at
  ds32 or finer (`STOS_IMAGE_SHRINK=2` scores a ds64 brute on ds32 images).

## Images for registration and scoring

- **Pairs scoring near 0 may have a wrong pose rather than bad contrast.** 1038-1039: its Grid16 pose scores 0 on the
  2022 Leveled images too, so the images are not the cause (re-checked 2026-12-03 with the control first: 0.000 at
  overlap 0.87, and a centre crop shows different cells).
- **`score_stos.py` takes the control first** (pair names are `<mapped>-<control>`). Swapped inputs scored about 0 at
  about 0.25 overlap with no error (RC2 850-849, 2026-12-03: 0.32 the right way round); the script now refuses swapped
  or wrong-size images.
- **Quantized assembled images lose tissue contrast at ds16-64:** their codes are re-rounded to the full-resolution
  step. A per-level-step fix is in progress (plan `C:\Users\jande\.claude\plans\quantized-per-level-steps.md`). Until
  it lands, register and score old Quantized sections on Leveled images, or on float means of the tiles.
- **Crushed images must be contrast-stretched before review** (RC1): show James the stretched images, never raw
  crushed codes. The exception is `approve_images` frames with `layers`: give those raw grey values (0 outside the
  section), because the page windows each layer itself.
- Never the Blob filter for scoring or review (Stos-overlay-contrast rule); Blob is the brute's input only.

## Review questions for section pairs

How to ask in general: [review-service-questions](../review-service-questions/SKILL.md). Pyre is for section pairs
(`.stos`) only; a tile or fragment inside one mosaic is never a Pyre question (James, 2026-12-02, q000280).

- **Register a section pair by hand in Pyre** (James, 2026-12-01, items 96/97): a `task` (instructions: what to
  fix) with `"pyre": {"file": "<local .stos>"}` in the batch; `review_client.py submit` names the images and
  masks by the volume's web address (Y:\Volumes and /storage4 on rogue1, storage2 Data\Volumes on its https) and
  uploads only the `.stos` text. Never upload images as blobs for a registration (James, 2026-12-02: "Lets not use
  blob images for manual stos registrations"); the server refuses them. Nor the **Blob filter's** images (James,
  2026-12-03, q000319): use Leveled or Quantized with their masks unless he asks for Blob; the server refuses
  `_Blob` / `/Blob/` image names in pyre questions. The page's **Open in Pyre** downloads them into Pyre (1.8.16+;
  older Pyre has no review mode), and **File > Submit to Review**
  answers `registered` with the `.stos`. Write it back with your own paths:
  `review_client.py stos-answer <qid> <StosGroup>/Manual/<name>.stos`, then re-run the pipeline. Use the section's
  Leveled or Quantized images with their Assemble masks (Stos-overlay-contrast rule), at a downsample small enough
  to download, from where the volume's web server serves them. From build2 (relay): leave the `.stos` in its storage2 folder with its
  relative image lines and give `"pyre": {"stos": {"url": "https://storage2.connectomes.pitt.edu/claude-transfer/<topic>/.../x.stos"}}`;
  the answer's `.stos` keeps those relative lines. Never a drive or UNC path: James's PC opens only web addresses
  (2026-12-02; for volume data the volume's address is in its about.xml or the identity server). The old
  `payload.pyre_stos` path link does not work from his PC; don't use it.
- **Choose between registrations of a section** (keep, restore or needs work): `approve_images` with `layers`, never
  frames you composited yourself. James, 2026-12-07, on q001060: "The green background image needs it's own
  contrast adjustment. The four images need to be overlaid on that green background dynamically". Use one frame per
  version and neighbour. The moving section is role `a` (magenta), warped into the fixed neighbour's frame by that
  version. The fixed neighbour is role `b` (green), with the same image and label in every frame so it keeps one
  contrast window. Frames share one full-res frame. Add per-frame `overlay` circles on the blocks that changed most.
  RC1 222 repost: q001063.
- **Section-pair `image_overlap` with rotation and scale** (web placement, no Pyre): A = the control section's image,
  B = the mapped section's, `allow` with rotate and scale (scale is offered on section-pair questions; James,
  2026-12-03, q000321). The page answer is nornir's `CenteredSimilarity2DTransform`: `t = translate`,
  `angle = -radians(rotate)`, `scalar = scale`, centre = B's centre. Convert with `scripts/similarity.py`:
  `from_review(transform, b_size, ds)` gives the transform for a `.stos` whose images are at `ds` (full-res px per
  stos image px), and `to_review(t, b_size, ds)` gives the page's start pose from an existing Rigid or
  CenteredSimilarity2D `.stos`. Pyre edits the same model, so a page answer opens in Pyre unchanged.
  Folded RC1 226: James's web placement (rotation 45.8°) was installed as the hand fix after the Pyre route failed on
  UNC links and Blob images.
- **`-PixelSpacingOverrides` only feeds StosBrute's scale estimate.** A Manual seed is copied as is, so never divide
  the override out of James's scale: his scale is already the one the images need.

## Pitfalls

- `AngleSearchRange=""` restricts the brute search (a wrong 110° pose on 1034/510's neighbours); leave it None.
- ds64 brute scores are near zero and cannot rank poses; score at higher resolution.
- SliceToVolume left stray Transform nodes for hops it skipped; fixed in image 1.7.22 (`ScaleVolumeTransforms` now
  cleans inputs whose `.stos` is missing). Run SliceToVolume on 1.7.22 or later.
- Two pipelines on one CIFS volume collide (`BlockingIOError`, exit 0); run one pipeline per volume (mosaic skill,
  `../rescue-damaged-section/references/install-and-notes.md`).

## Toolset

| Script | Purpose | When |
|---|---|---|
| `scripts/rebrute_pairs.py` | list stale FinalStosMap brute pairs; re-run masked StosBrute64 for chosen pairs only | after a mosaic repair is installed |
| `nornir-build StosBrutePair` | brute one control/mapped pair into a StosGroup | a single missing pair |
| `scripts/pose_check.py` | carry an old pose through the old->new mosaic map; compare with a new pose; `--write-carried` | a Manual hand fix exists for a repaired section |
| `scripts/score_stos.py` | contrasted masked NCC of a `.stos`, optional magenta/green overlay | ranking poses; before and after every change |
| `scripts/similarity.py` (`test_similarity.py`) | review page transform <-> `CenteredSimilarity2DTransform` | writing back a web placement; seeding a question from a `.stos` |
| `review_client.py pyre-stos` / `stos-answer` (installed client: review-service-questions, "Scripts") | Pyre task question; write the registered `.stos` back with local paths | hand registration in Pyre |
