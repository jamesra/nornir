TEM build scripts
=================

How to run these scripts (arguments, running part of a chain, legacy sections, troubleshooting) moved to `Run the TEM scripts <https://connectomes.pitt.edu/how-to/run-the-tem-scripts.html>`__; the order of the work is `Build a volume <https://connectomes.pitt.edu/how-to/build-a-volume.html>`__. This page is the reference: the stages and flags each script passes and the import's crush format.

Flags below are the ones in ``nornir-buildmanager/scripts/*.sh``. ``nornir-build <Pipeline> --help`` lists every flag of one stage; the pipeline catalogue is :doc:`../pipelines`. Every script also passes the global options ``-debug -computational_library <cupy|numpy>`` (``cupy`` when a GPU is usable, else ``numpy``, unless ``NORNIR_COMPUTATIONAL_LIBRARY`` is set). The scripts accept ``-computational-library`` as the same flag. ``-h`` or ``--help`` anywhere in a script's arguments prints its usage, options and environment variables and exits without running anything.

TEMImport
---------

``ImportIDoc`` copies a SerialEM ``.idoc`` directory into the volume and writes ``VolumeData.xml`` at the volume, block, section, and channel levels.

::

   TEMImport /path/to/volume /path/to/idoc

The volume comes first, as with ``nornir-build <volume> ImportIDoc <capture>``. The old order (capture first) still works: it is recognised from the folders and prints a deprecation note.

Tiles deeper than 8 bits are **noise-crushed** by default (``ImportIDoc`` and ``ImportMRC``): each section's detector noise is estimated from up to 16 tiles (Haar wavelet MAD), and every tile is stored as ``floor(counts / step)`` with ``step = 2.5 x sigma`` counts, in 8-bit PNGs of the ``Quantized`` filter (legacy imports use ``Raw8``/``Raw16``, so one volume can hold both kinds). That keeps about 35-40 intensity levels and is about 86% smaller than raw 16-bit. The tiles are not contrast-stretched; the import records a display range in codes (``CrushDisplayMin``/``CrushDisplayMax``, at the ``-Min``/``-Max`` cutoffs) that ``AdjustAssembledContrast`` maps to 8 bits after assembly. The step and estimate are stored on the filter (``Crush*`` attributes) and in each PNG (``nornir_crush`` text chunk), so ``counts ~= code x step + step / 2``.

* ``-NoCrush`` stores contrast-stretched 8-bit tiles in ``Raw8`` (``ImportIDoc`` and ``ImportMRC`` stretch the same way), which ``TEMBuildLegacy`` builds. Volumes imported with ``ImportMRC -NoCrush`` before 1.7.40 hold 16-bit ``Raw16`` tiles that no build script reads; re-importing adds ``Raw8`` beside them, after which the ``Raw16`` filter can be removed. ``-CameraBpp`` is allowed only with ``-NoCrush``.
* ``ImportMRC`` copies the next two MRCs to local disk while the current section exports, and exports from the copy, deleting each when its section is done. Over a network share this keeps more reads in flight than the export's memmap does (RC1 from storage3: 89-100 MB/s in place). It needs local space for three MRCs (~100 GB for RC1); ``NORNIR_IMPORT_STAGE_DIR`` sets the folder (default ``<tmp>/nornir_import_stage``) and ``NORNIR_IMPORT_STAGE=0`` turns it off. Sources already on the staging disk are read in place.
* A read-only source works: set ``NORNIR_IMPORT_CACHE_PATH`` to a writable folder for the histogram and noise caches. An existing ``Histogram-N.xml`` beside an MRC that is newer than the MRC is reused.
* ``-CrushK`` sets the step in noise sigmas (default 2.5); larger values give smaller files and coarser steps.
* Crushed tiles are gain-corrected before they are quantized. The importer solves a brightness gain per tile from the overlaps of the Stage placements (one pass over the section, the statistics measured on tiles reduced by 8), divides each tile by its gain, then quantizes. A tile dimmed by the beam keeps its texture instead of collapsing into a few codes, because its noise falls only as the square root of its gain while its texture falls with the gain. Each tile records its gain in its ``nornir_crush`` chunk as ``import_gain`` for diagnosis; nothing downstream applies it, and ``TileGains`` leaves the filter alone (``CrushGainFirst="1"`` on the filter). A tile whose gain is below 0.05 has essentially no beam: it is flagged (``import_gain_corrected`` false) and quantized as captured, not amplified. There is no option to quantize tiles as captured. The gains even out steps between tiles (a resumed capture pass, a flickering filament) but leave a smooth brightness trend across the section as captured, so a slow beam drift stays visible as a broad ramp. A section whose crushed filter was imported without gain correction keeps its kind, so re-importing does not change finished sections.
* An existing uncrushed ``Raw8`` (or older MRC ``Raw16``) filter is never replaced, so re-importing to add sections leaves imported sections alone. Remove a section's filter to crush it.
* Crushed and legacy tiles never share a filter name, so a volume can hold sections of both kinds. Volumes crushed before this change keep their codes in ``Raw8``/``Raw16``: rename that filter to ``Quantized`` (``RenameFilter``) before importing more sections, or reimport.
* Changing ``-CrushK`` or turning crushing off rebuilds the affected filter and everything built from it.
* Prune scores of crushed tiles are in noise steps (the stored codes, unscaled), so a featureless tile scores about the same in every section and volume. They are not on the 8-bit scale of legacy tiles: crushed sections use their own ``-DefaultThreshold`` (400).
* Train and run segmentation models on the same representation: a model trained on crushed tiles should see crushed tiles at inference.
* Every importer (``ImportIDoc``, ``ImportMRC``, DM4, PMG and single-image imports) records on the filter it writes which nornir release wrote its tiles: ``ImportVersion`` (the release, e.g. ``1.7.47``) and ``ImportRevision`` (the full git revision of the umbrella repository, ending in ``-dirty`` when run from a checkout with uncommitted changes in the build packages; ``unknown`` when it cannot be read). Published images read them from ``/etc/nornir-image-info``. A re-import that writes no tiles leaves them as they are, so sections imported before this was added (after 1.7.47) have neither until their tiles are written again. ``AdoptVikingVolume`` writes no tiles and records neither.

TEMBuild
--------

``TEMBuild`` runs ``TEMBuildQuantized``. Both build scripts skip the sections they do not apply to and end with a ``Leveled`` filter that TEMAlign reads.

``-Sections <list>`` after the volume (``TEMBuild /path/to/volume -Sections 696``, or ``1,3,5-7``) builds only those sections: the scripts pass it to every step below. ``CreateVikingXML`` and ``MosaicReport`` accept it and still cover the whole volume. The ``.cmd`` scripts take it as their second and third arguments; quote a list with commas there (``-Sections "1,3,5-7"``). ``TEMAlign`` has no ``-Sections``: its pair and volume steps always cover the whole volume.

``TEMBuildQuantized`` builds sections whose tiles are in ``Quantized``. The mosaic is built and assembled on the codes, and the contrast is applied to the assembled images only, so ``Leveled`` holds images and no tiles in these sections:

* ``Prune -InputFilter Quantized -Downsample 4 -Channels TEM -DefaultThreshold 400``. Crushed prune scores are in noise steps. On seven RC3 sections, blank, resin and fold tiles scored 130-510 and full tissue at least 686; 400 keeps the low-contrast tissue of RC3 1005 (median 579). Sections whose tissue is low-contrast throughout (RC3 516) have no gap between blank and tissue tiles, so no threshold separates them.
* ``Mosaic -InputFilter Quantized -Downsample 4 -InputTransform Prune -OutputTransform Grid -Channels TEM``
* ``Assemble -Channels TEM -Filters Quantized -Downsample 16,32 -NoInterlace -Transform Grid``
* ``AdjustAssembledContrast -InputFilter Quantized -OutputFilter Leveled -Downsample 16,32 -Channels TEM`` — each assembled level passed to Assemble becomes an 8-bit ``Leveled`` image, mapped linearly over the import's display range. Edit ``CrushDisplayMin``/``CrushDisplayMax`` on the ``Quantized`` filter to change it (a reimport of the section recomputes them); the next run rebuilds the images.
* ``AssembleTiles -Filters Quantized -Transform Grid -Channels TEM -Shape 512,512`` — full-resolution 512 x 512 tiles of the ``Grid`` mosaic, on the codes, so Viking can load any region quickly.
* ``MosaicReport -PruneFilter Quantized -ContrastFilter Quantized -AssembleFilter Leveled -AssembleDownsample 16 -Output MosaicReport`` — QA report for the mosaic; it runs after AssembleTiles so it shows the tiles as built.
* ``BuildTilePyramids -Channels TEM -Filters Quantized -Downsample 32`` — the ``Quantized`` tile level 32 that TEMAlign's registered Assemble reads. Assemble builds only the tile level of its finest ``-Downsample`` (16) and shrinks the assembled image for 32, so without this step TEMAlign added the level and the next ``Mosaic.VikingXML`` listed it. Legacy ``Leveled`` pyramids already have every level (AdjustContrast builds them).
* ``CreateVikingXML -Output Mosaic``

There is no Histogram or AdjustContrast stage: the import stores the code histogram and display range.

On a crushed filter, ``AssembleTiles`` and ``BuildTilePyramids`` end each section with a tile check of the levels they wrote in that run. Per level they read the four corner tiles, the four edge-midpoint tiles, the centre tile and 10 random tiles (a tile pyramid has no grid: 9 tiles evenly spaced by name, then 10 random). Each must exist under the metadata's names, be written by this run, decode at the tileset's tile size and carry a ``nornir_crush`` chunk whose step and offset equal the level's ``CrushStep``/``CrushOffset``; above level 1 its mean must agree with the finer tiles it was built from within one step, and it must not be constant where they hold tissue. ``BuildTilePyramids`` also confirms that level 1 holds ``NumberOfTiles`` tiles. The first failing tile fails the section's stage with the file and the metadata values it was compared with. Uncrushed filters are not checked.

``TEMBuildLegacy`` builds sections whose tiles are in ``Raw8`` (``-NoCrush`` imports and volumes imported before crushing). It is the chain of the VS Code launch configuration "TEM Build: full sequence (sequential)":

* ``Prune -InputFilter Raw8 -Downsample 4 -Channels TEM -DefaultThreshold 10.0`` — drop tiles that do not have enough texture to align.
* ``Histogram -Filters Raw8 -InputTransform Prune -Downsample 4 -Channels TEM`` — contrast statistics for the tiles that remain.
* ``AdjustContrast -InputFilter Raw8 -OutputFilter Leveled -InputTransform Prune -Channels TEM`` — write the ``Leveled`` filter that mosaic registration uses.
* ``Mosaic -InputFilter Leveled -Downsample 4 -InputTransform Prune -OutputTransform Grid -Channels TEM`` — lay the tiles out. The output transform is ``Grid``.
* ``Assemble -Channels TEM -Filters Leveled -Downsample 8,16,32 -NoInterlace -Transform Grid`` — build pyramid images from that layout.
* ``MosaicReport -PruneFilter Raw8 -ContrastFilter Raw8 -AssembleFilter Leveled -AssembleDownsample 16 -Output MosaicReport`` — QA report for the mosaic.
* ``CreateVikingXML -Output Mosaic`` — a mosaic manifest. This is not a slice-to-volume group yet.

``TEMBuild-import`` runs ``TEMImport`` and then ``TEMBuild``; options after its two folders go to ``TEMBuild``, and ``-Sections`` goes to the import as well.

.. _translate-report-and-manual-offsets:

Translate report and manual offsets
-----------------------------------

What the Translate report and the manual offsets file hold, and how to fix a section's tile placement with a manual offset, moved to `Fix a section's tile placement with manual offsets <https://connectomes.pitt.edu/how-to/fix-tile-placement-with-manual-offsets.html>`__.

TEMAlign
--------

A bad pair is fixed by hand before the later stages are treated as final: `Correct a registration in Pyre <https://connectomes.pitt.edu/how-to/correct-a-registration-in-pyre.html>`__.

* ``CreateBlobFilter -Channels TEM -InputFilter Leveled -Downsample 16,32,64 -OutputFilter Blob -Radius 9 -Median 7 -Max 3`` — a texture image so downsampled brute force still sees features.
* ``AlignSections -NumAdjacentSections 1 -Filters Blob -Downsample 64 -Channels TEM`` — first slice-to-slice placement, one neighbor each way, and a potential registration chain. Every registration uses the Assemble masks; ``NORNIR_PIXEL_SPACING_OVERRIDES`` adds ``-PixelSpacingOverrides <file>``.
  With ``-computational_library cupy``, section pairs register in worker processes that share the GPU; about three quarters of a CuPy pair is CPU work, so each worker needs a free core. ``-GpuWorkers 0`` (default) picks one worker per core, capped by how many fit in the GPU's free memory (about 4.5 GB each for masked scoring). ``-GpuWorkers N`` sets the count; ``1`` registers one pair at a time in the build process. Results do not depend on the worker count. On srv, 8 workers ran about 6x and 16 about 7.8x faster than one.
* ``AssembleStosOverlays -StosGroup StosBrute -Downsample 64 -StosMap PotentialRegistrationChain`` — overlay pictures of those pairs.
* ``SelectBestRegistrationChain -StosGroup StosBrute -Downsample 64 -InputStosMap PotentialRegistrationChain -OutputStosMap FinalStosMap`` — choose the chain and write ``FinalStosMap``.
* ``RefineSectionAlignment -InputGroup StosBrute -InputDownsample 64 -OutputGroup Grid -OutputDownsample 32 -Filter Leveled`` — first grid refine, from the brute result at 64 to a grid at 32.
* ``AssembleStosOverlays -StosGroup Grid -Downsample 32 -StosMap FinalStosMap`` — overlays of that grid.
* ``CreateVikingXML -StosGroup Grid32 -StosMap FinalStosMap -Output Grid32`` — the manifest of the first grid pass, written right after it, so ``-stop-after RefineSectionAlignment#2`` leaves it for reviewing the pairs in Viking before the volume is built. ``Grid32`` is a StosGroup name Viking can show.
* ``RefineSectionAlignment -InputGroup Grid -InputDownsample 32 -OutputGroup Grid -OutputDownsample 16 -Filter Leveled`` — second grid refine, 32 to 16.
* ``SliceToVolume -Downsample 16 -InputGroup Grid -OutputGroup SliceToVolume -NoLinearBlend`` — one mapping per section onto the center section.
* ``ScaleVolumeTransforms -InputGroup SliceToVolume -InputDownsample 16 -OutputDownsample 1`` — scale that mapping to full resolution.
* ``LinearizeVolume -InputGroup SliceToVolume -InputDownsample 1 -OutputGroup SliceToVolumeLinear -min_blend 0.005 -max_blend 0.05 -travel_limit 512 -reblend_iterations 8 -reblend_tolerance 0.5`` — a blended variant of the same mapping.
* ``MosaicToVolume -InputTransform Grid -OutputTransform ChannelToVolume -Channels '(?!Registered)'`` — map each mosaic channel into volume space.
* ``Assemble -Channels '(?!Registered)' -Filters '^(Leveled|Quantized)$' -Downsample 32 -NoInterlace -Transform ChannelToVolume -ChannelPrefix Registered_`` — write ``Registered_*`` channels at downsample 32: legacy sections from their Leveled tiles, crushed sections from their Quantized tiles (their Leveled filter has no tiles).
* ``AdjustAssembledContrast -Channels Registered -InputFilter Quantized -OutputFilter Leveled -Downsample 32`` — Leveled images of the crushed sections' registered Quantized images, so every section exports Leveled.
* ``CreateVikingXML -Output SliceToVolume -StosGroup SliceToVolume1 -StosGroup SliceToVolumeLinear1 -StosMap SliceToVolume`` — the Viking manifest, written at the end of the chain. Those StosGroup names are the labels in Viking's Volume → Transform → SliceToVolume menu.

  Each manifest lists every section's mosaic transforms and tile pyramid levels. The SliceToVolume manifest runs after MosaicToVolume, so it lists the ``ChannelToVolume`` transforms. ``Mosaic.VikingXML`` (TEMBuild) and ``Grid32.VikingXML`` are written before MosaicToVolume, so they list those transforms only after the next TEMBuild or TEMAlign; that is by design. Nothing else in the three manifests changes on a second run of an unchanged volume: TEMBuild already built the ``Quantized`` tile level 32 that the registered Assemble reads.
* ``MosaicReport -PruneFilter Raw8 -ContrastFilter Raw8 -AssembleFilter Leveled -AssembleDownsample 32 -Output VolumeReport`` — QA report for the volume.
* ``ExportImages -Channels Registered -Filters Leveled -Downsample 32 -Output <volume>/Registered`` — export the registered leveled images next to the volume.
