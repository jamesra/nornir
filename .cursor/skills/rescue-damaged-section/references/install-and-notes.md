# Installing a repair, and RepairNotes.md

Part of the [rescue-damaged-section](../SKILL.md) skill; `scripts/...` paths are relative to that skill's folder.

## Installing a repair into RC2-mirror (dev container; one section, in order)

**Why we install into the mirror (James, 2026-11-19).** RC2-mirror accumulates repairs until James is ready and makes
it live; nothing is written to live RC2. Annotations are moved at go-live, not at install: the Viking session exports
each section's annotations through the OLD mosaic and writes them through the new one then. So an install does not
wait for the export, but the OLD Grid and Translated files and the backup must be kept until the remap is confirmed.
**Anchor.** The default for a mirror that accumulates repairs is to install unanchored (`install_rescue.py --no-anchor`).
Shifting the new mosaic so its centre tile keeps its old coordinates only mattered while annotations were going to
stay where they were; the remap handles any shift. On a live, annotated volume (RC1) the anchor is James's call:
read the `--dry-run` and show it to him (on a torn section one anchor fixes only one half, and a shift below zero
makes Assemble crop the image). The body's tiles keep their original coordinates
(SKILL.md, "The body of an annotated section").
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
    [repair-section-registration](../../repair-section-registration/SKILL.md).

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
