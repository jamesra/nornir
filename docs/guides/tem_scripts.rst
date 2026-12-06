TEM build scripts
=================

Inside the build container (:doc:`../deployment/nornir_build_appliance`) the lab sequence is three wrappers. Each one is a single ``nornir-build`` process. Stages run in order, joined by ``--then``, and the process stops on the first failure. The default compute library is CuPy (``NORNIR_COMPUTATIONAL_LIBRARY``). Progress is published to the co-located dashboard.

Run them in this order:

* ``TEMImport`` when the volume has not been imported.
* ``TEMBuild`` to build mosaics of crushed sections (``Quantized``); it runs ``TEMBuildQuantized``. It assumes ``VolumeData.xml`` already exists. ``TEMBuildLegacy`` builds legacy sections (``Raw8``). ``TEMBuild-import`` is ``TEMImport`` followed by ``TEMBuild``.
* ``TEMAlign`` after the mosaics exist. It produces the slice-to-volume transforms Viking reads.

The science for these stages is `Alignment theory <https://connectomes.pitt.edu/explanation/alignment-theory.html>`_. Flags below are the ones in ``nornir-buildmanager/scripts``. ``nornir-build <Pipeline> --help`` lists every flag; the pipeline catalogue (:doc:`../pipelines`) is not this recipe.

Running part of a chain
-----------------------

Arguments after the volume folder (after the import and volume folders for ``TEMImport`` and ``TEMBuild-import``) are passed to ``nornir-build`` as global options. ``-start-at`` and ``-stop-after`` run part of a ``--then`` chain:

::

   TEMAlign /storage2/RC3 -start-at 2 -stop-after 9
   TEMAlign /storage2/RC3 -start-at RefineSectionAlignment#2

A step is one of:

* its 1-based number, the ``k`` in ``Name (k/N)`` on the dashboard and in the run header;
* ``Name#k``, the k-th time pipeline ``Name`` appears in the chain;
* a bare ``Name``, only when it appears once. Names ignore case (``createvikingxml#2`` works). In TEMAlign, ``AssembleStosOverlays``, ``RefineSectionAlignment`` and ``CreateVikingXML`` appear twice, so they need ``#1`` or ``#2``; the error lists the choices and their step numbers.

Every step is still parsed and checked before anything runs, so a typo in a skipped step still fails at once. Skipped steps are logged (``Skipping 1/16 CreateBlobFilter (start-at 2)``) and shown on the dashboard as ``CreateBlobFilter (1/16) skipped``. An unknown name, an out-of-range number, or ``-stop-after`` before ``-start-at`` is an error. Without ``--then`` the run is step 1 of 1: ``-start-at 1`` and ``-stop-after 1`` do nothing, anything else is an error.

TEMImport
---------

``ImportIDoc`` copies a SerialEM ``.idoc`` directory into the volume and writes ``VolumeData.xml`` at the volume, block, section, and channel levels.

::

   TEMImport /path/to/idoc /path/to/volume

Tiles deeper than 8 bits are **noise-crushed** by default (``ImportIDoc`` and ``ImportMRC``): each section's detector noise is estimated from up to 16 tiles (Haar wavelet MAD), and every tile is stored as ``floor(counts / step)`` with ``step = 2.5 x sigma`` counts, in 8-bit PNGs of the ``Quantized`` filter (legacy imports use ``Raw8``/``Raw16``, so one volume can hold both kinds). That keeps about 35-40 intensity levels and is about 86% smaller than raw 16-bit. The tiles are not contrast-stretched; the import records a display range in codes (``CrushDisplayMin``/``CrushDisplayMax``, at the ``-Min``/``-Max`` cutoffs) that ``AdjustAssembledContrast`` maps to 8 bits after assembly. The step and estimate are stored on the filter (``Crush*`` attributes) and in each PNG (``nornir_crush`` text chunk), so ``counts ~= code x step + step / 2``.

* ``-NoCrush`` keeps the previous contrast-stretched 8-bit tiles (MRC: the stretched ``Raw16`` filter).
* ``ImportMRC`` copies the next two MRCs to local disk while the current section exports, and exports from the copy, deleting each when its section is done. Over a network share this keeps more reads in flight than the export's memmap does (RC1 from storage3: 89-100 MB/s in place). It needs local space for three MRCs (~100 GB for RC1); ``NORNIR_IMPORT_STAGE_DIR`` sets the folder (default ``<tmp>/nornir_import_stage``) and ``NORNIR_IMPORT_STAGE=0`` turns it off. Sources already on the staging disk are read in place.
* A read-only source works: set ``NORNIR_IMPORT_CACHE_PATH`` to a writable folder for the histogram and noise caches. An existing ``Histogram-N.xml`` beside an MRC that is newer than the MRC is reused.
* ``-CrushK`` sets the step in noise sigmas (default 2.5); larger values give smaller files and coarser steps.
* Crushed tiles are gain-corrected before they are quantized. The importer solves a brightness gain per tile from the overlaps of the Stage placements (one pass over the section, the statistics measured on tiles reduced by 8), divides each tile by its gain, then quantizes. A tile dimmed by the beam keeps its texture instead of collapsing into a few codes, because its noise falls only as the square root of its gain while its texture falls with the gain. Each tile records its gain in its ``nornir_crush`` chunk as ``import_gain`` for diagnosis; nothing downstream applies it, and ``TileGains`` leaves the filter alone (``CrushGainFirst="1"`` on the filter). A tile whose gain is below 0.05 has essentially no beam: it is flagged (``import_gain_corrected`` false) and quantized as captured, not amplified. There is no option to quantize tiles as captured. A section whose crushed filter was imported without gain correction keeps its kind, so re-importing does not change finished sections.
* An existing uncrushed ``Raw8`` (or MRC ``Raw16``) filter is never replaced, so re-importing to add sections leaves imported sections alone. Remove a section's filter to crush it.
* Crushed and legacy tiles never share a filter name, so a volume can hold sections of both kinds. Volumes crushed before this change keep their codes in ``Raw8``/``Raw16``: rename that filter to ``Quantized`` (``RenameFilter``) before importing more sections, or reimport.
* Changing ``-CrushK`` or turning crushing off rebuilds the affected filter and everything built from it.
* Prune scores of crushed tiles are in noise steps (the stored codes, unscaled), so a featureless tile scores about the same in every section and volume. They are not on the 8-bit scale of legacy tiles: crushed sections use their own ``-DefaultThreshold`` (400).
* Train and run segmentation models on the same representation: a model trained on crushed tiles should see crushed tiles at inference.

TEMBuild
--------

Pass the volume directory, or let the script prompt. There are two build scripts, and each skips the sections it does not apply to: ``TEMBuild`` builds crushed sections (``Quantized``) by running ``TEMBuildQuantized``, and ``TEMBuildLegacy`` builds legacy sections (``Raw8``). Both end with a ``Leveled`` filter that TEMAlign reads. A volume holding both kinds needs both scripts. Do not run both on a section that has both filters (imported twice): each writes ``Leveled``, so the section ends up with images from both imports. Remove one import first.

``TEMBuildLegacy`` builds sections whose tiles are in ``Raw8`` (``-NoCrush`` imports and volumes imported before crushing). It is the chain of the VS Code launch configuration "TEM Build: full sequence (sequential)":

* ``Prune -InputFilter Raw8 -Downsample 4 -Channels TEM -DefaultThreshold 10.0`` — drop tiles that do not have enough texture to align.
* ``Histogram -Filters Raw8 -InputTransform Prune -Downsample 4 -Channels TEM`` — contrast statistics for the tiles that remain.
* ``AdjustContrast -InputFilter Raw8 -OutputFilter Leveled -InputTransform Prune -Channels TEM`` — write the ``Leveled`` filter that mosaic registration uses.
* ``Mosaic -InputFilter Leveled -RegistrationDownsample 4 -InputTransform Prune -OutputTransform Grid -Channels TEM`` — lay the tiles out. The output transform is ``Grid``.
* ``Assemble -Channels TEM -Filters Leveled -Downsample 8,16,32 -NoInterlace -Transform Grid`` — build pyramid images from that layout.
* ``MosaicReport -PruneFilter Raw8 -ContrastFilter Raw8 -AssembleFilter Leveled -AssembleDownsample 16 -Output MosaicReport`` — QA report for the mosaic.
* ``CreateVikingXML -OutputFile Mosaic`` — a mosaic manifest. This is not a slice-to-volume group yet.

``TEMBuildQuantized`` (what ``TEMBuild`` runs) builds sections whose tiles are in ``Quantized``. The mosaic is built and assembled on the codes, and the contrast is applied to the assembled images only, so ``Leveled`` holds images and no tiles in these sections:

* ``Prune -InputFilter Quantized -Downsample 4 -Channels TEM -DefaultThreshold 400``. Crushed prune scores are in noise steps. On seven RC3 sections, blank, resin and fold tiles scored 130-510 and full tissue at least 686; 400 keeps the low-contrast tissue of RC3 1005 (median 579). Sections whose tissue is low-contrast throughout (RC3 516) have no gap between blank and tissue tiles, so no threshold separates them.
* ``Mosaic -InputFilter Quantized -RegistrationDownsample 4 -InputTransform Prune -OutputTransform Grid -Channels TEM``
* ``Assemble -Channels TEM -Filters Quantized -Downsample 8,16,32 -NoInterlace -Transform Grid``
* ``AdjustAssembledContrast -InputFilter Quantized -OutputFilter Leveled -Downsample 8,16,32 -Channels TEM`` — each assembled level passed to Assemble becomes an 8-bit ``Leveled`` image, mapped linearly over the import's display range. Edit ``CrushDisplayMin``/``CrushDisplayMax`` on the ``Quantized`` filter to change it (a reimport of the section recomputes them); the next run rebuilds the images.
* ``MosaicReport -PruneFilter Quantized -ContrastFilter Quantized -AssembleFilter Leveled -AssembleDownsample 16 -Output MosaicReport``
* ``CreateVikingXML -OutputFile Mosaic``

There is no Histogram or AdjustContrast stage: the import stores the code histogram and display range.

.. _translate-report-and-manual-offsets:

Translate report and manual offsets
-----------------------------------

When the stage positions of a block of tiles are wrong by more than the pair search covers, ``Mosaic``'s translate step can attach the block in the wrong place: the pairs across the join either fail, leaving the block placed by its stage offset, or are measured at a false peak. Two files guard against that.

* **Translate report.** Beside each translated mosaic, buildmanager writes ``<transform>_TranslateReport.json``. It lists translate's tile groups, the pairs that could not be measured, the manual offsets it applied, and a join check on the final layout. The check scores every overlap by NCC, links tiles through overlaps whose texture continues, and flags any two blocks of three or more tiles that overlap only where it does not. A flagged section is logged and its transform element gets ``NeedsReview="1"``.
  It also flags a block of ten or more tiles that no matching overlap connects to the main block, even when no overlap joins the two directly (on RC3 1637 the halves meet only through a strip of poorly matched tiles). Translate does not move such a block itself: an automatic repair was tried and set aside (``.cursor/issue-handoff/translate-block-recovery.md``); fix it with a manual offset.
* **Manual offsets.** ``<transform>_ManualOffsets.csv`` (for example ``Translated_Prune_ManualOffsets.csv``) holds known tile offsets, one per row: ``A B Y X [comment]``, where ``Y X`` is tile B's position minus tile A's in full-resolution pixels. Translate holds each one with ten times the weight of any measured offset, so a single offset across a misjoin reattaches the block. The transform records a checksum of the offsets it was built with: a change rebuilds the mosaic, and a missing file is restored from the report. If the file is gone and the report cannot restore it, the existing mosaic is left in place rather than rebuilt without the offsets.

TEMAlign
--------

Run this after TEMBuild. A bad brute-force pair is fixed in Pyre (:doc:`pyre_use`) before you treat the later grid passes as final.

* ``CreateBlobFilter -Channels TEM -InputFilter Leveled -Levels 16,32,64 -OutputFilter Blob -Radius 9 -Median 7 -Max 3`` — a texture image so downsampled brute force still sees features.
* ``AlignSections -NumAdjacentSections 1 -Filters Blob -UseMasks -Downsample 64 -Channels TEM`` — first slice-to-slice placement, one neighbor each way, and a potential registration chain.
  With ``-computational_library cupy``, section pairs register in worker processes that share the GPU; about three quarters of a CuPy pair is CPU work, so each worker needs a free core. ``-GpuWorkers 0`` (default) picks one worker per core, capped by how many fit in the GPU's free memory (about 1.5 GB each; ~14 on a 24 GB card). ``-GpuWorkers N`` sets the count; ``1`` registers one pair at a time in the build process. Results do not depend on the worker count. On srv, 8 workers ran about 6x and 16 about 7.8x faster than one.
* ``AssembleStosOverlays -StosGroup StosBrute -Downsample 64 -StosMap PotentialRegistrationChain`` — overlay pictures of those pairs.
* ``SelectBestRegistrationChain -StosGroup StosBrute -Downsample 64 -InputStosMap PotentialRegistrationChain -OutputStosMap FinalStosMap`` — choose the chain and write ``FinalStosMap``.
* ``RefineSectionAlignment -InputGroup StosBrute -InputDownsample 64 -OutputGroup Grid -OutputDownsample 32 -Filter Leveled`` — first grid refine, from the brute result at 64 to a grid at 32.
* ``AssembleStosOverlays -StosGroup Grid -Downsample 32 -StosMap FinalStosMap`` — overlays of that grid.
* ``CreateVikingXML -StosGroup Grid32 -StosMap FinalStosMap -OutputFile Grid32`` — publish that pass. ``Grid32`` is a StosGroup name Viking can show.
* ``RefineSectionAlignment -InputGroup Grid -InputDownsample 32 -OutputGroup Grid -OutputDownsample 16 -Filter Leveled`` — second grid refine, 32 to 16.
* ``SliceToVolume -Downsample 16 -InputGroup Grid -OutputGroup SliceToVolume -NoLinearBlend`` — one mapping per section onto the center section.
* ``ScaleVolumeTransforms -InputGroup SliceToVolume -InputDownsample 16 -OutputDownsample 1`` — scale that mapping to full resolution.
* ``LinearizeVolume -InputGroup SliceToVolume -InputDownsample 1 -OutputGroup SliceToVolumeLinear -min_blend 0.005 -max_blend 0.05 -travel_limit 512 -reblend_iterations 8 -reblend_tolerance 0.5`` — a blended variant of the same mapping.
* ``CreateVikingXML -OutputFile SliceToVolume -StosGroup SliceToVolume1 -StosGroup SliceToVolumeLinear1 -StosMap SliceToVolume`` — the Viking manifest. Those StosGroup names are the labels in Viking's File → Transform → SliceToVolume menu.
* ``MosaicToVolume -InputTransform Grid -OutputTransform ChannelToVolume -Channels '(?!Registered)'`` — map each mosaic channel into volume space.
* ``Assemble -Channels '(?!Registered)' -Filters Leveled -Downsample 32 -NoInterlace -Transform ChannelToVolume -ChannelPrefix Registered_`` — write ``Registered_*`` channels at downsample 32.
* ``MosaicReport -PruneFilter Raw8 -ContrastFilter Raw8 -AssembleFilter Leveled -AssembleDownsample 32 -Output VolumeReport`` — QA report for the volume.
* ``ExportImages -Channels Registered -Filters Leveled -Downsample 32`` — export the registered leveled images next to the volume.

View and annotate the result in `Viking <https://github.com/connectomes/Viking>`_. Analyze those annotations in `SBFSEM-tools <https://github.com/neitzlab/SBFSEM-tools>`_.
