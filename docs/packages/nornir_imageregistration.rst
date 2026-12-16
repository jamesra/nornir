nornir-imageregistration
========================

Core **image registration** algorithms for aligning 2D images into larger mosaics and 3D volumes.

The alignment walkthrough is `Alignment theory <https://connectomes.pitt.edu/explanation/alignment-theory.html>`__. CPU versus GPU, and where phase correlation, grid refine, and the blob filter live, is :doc:`../performance/gpu`.

* **Python import:** ``nornir_imageregistration``

Optional GPU extras (see package ``README.md``) are not required for the CPU code paths.

**STOS image paths**

``StosFile.Save`` stores control/mapped image and mask paths **relative to the
``.stos`` directory** when a relative form is expressible. ``StosFile.Load``
resolves those lines back to absolute paths in memory. When the image and
``.stos`` locations do not share a common root (cross-drive on Windows, or
incompatible UNC shares), Save falls back to an absolute path and logs a
warning — there is no portable relative encoding across those boundaries.
Use Pyre path replacement / volume reroot when moving trees between machines.

**CPU / GPU dual-class transforms**

Host and device control-point classes must keep mutate / dedupe / Flip /
FlipWarped semantics aligned. See package design note
``nornir-imageregistration/docs/cpu_gpu_dual_class_parity.md`` and tests in
``tests/transforms/test_cpu_gpu_controlpoint_parity.py``.

**Flip / Flop / mosaic coordinates**

``MosaicFile.Write``: ``Flip`` negates **Y**, ``Flop`` negates **X**. Utah
idoc import writes with ``Flip=not Flip`` relative to ``FlipList.txt``.
Full contract: ``nornir-imageregistration/docs/flip_flop_mosaic_coordinates.md``.

**Command-line tools**

``nornir-blob-filter`` (``scripts/nornir_blob_filter.py``) writes a blob-filtered
copy of one image; it is the command-line form of ``blob_filter.BlobFilterImageFile``.
Options (``nornir-blob-filter -h`` prints the same list):

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Option
     - Default
     - Meaning
   * - ``-load <path>``
     - required
     - Input image.
   * - ``-save <path>``
     - required
     - Output image, written as 8 bits per pixel.
   * - ``-mask <path>``
     - none
     - Optional mask image. Ignored when the file does not exist.
   * - ``-r <int>``
     - 9
     - Radius of the local variance window, in pixels.
   * - ``-median <int>``
     - 7
     - Radius of the median pre-filter, in pixels.
   * - ``-max <float>``
     - 3.0
     - Maximum blob response before normalization.
   * - ``-gpu_min_pixels <int>``
     - 1048576
     - Minimum image area for auto-enabling CuPy.
   * - ``-sh``, ``-threads``
     - 1, 0
     - Legacy arguments, accepted and ignored.

Example, on the 579 x 580 pixel 8-bit TEM image and mask
``0017_TEM_Leveled_image__feabinary_Cel64_Mes8_sp4_Mes8.png`` and
``0017_TEM_Leveled_mask__feabinary_Cel64_Mes8_sp4_Mes8.png`` from the Nornir
test images (copied to ``tile.png`` and ``tile_mask.png``)::

    nornir-blob-filter -load tile.png -save tile_blob.png -mask tile_mask.png

It prints one line and writes ``tile_blob.png``, an 8-bit image of the same size::

    Wrote: tile_blob.png (backend=numpy, median_variance=77.2687, fallback=False)

``median_variance`` is the median of the local variance of the (masked) input, so
it changes with the mask and ``-r``. ``backend=numpy`` is expected: the file
entry point always uses the NumPy reference path, except for the median
pre-filter (see the ``BlobFilterImageFile`` docstring).

``nornir-translatemosaic`` (``scripts/nornir_translatemosaic.py``) re-arranges the
tiles of a ``.mosaic`` file with the translate-only tile alignment and writes a new
``.mosaic``. Options (``nornir-translatemosaic -h`` prints the same list):

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Option
     - Default
     - Meaning
   * - ``-input <path>``, ``-i``
     - required
     - Input ``.mosaic`` file. Must exist.
   * - ``-output <path>``, ``-o``
     - required
     - Output ``.mosaic`` file. ``.mosaic`` is appended when the name has no ``.``;
       the output folder is created if missing.
   * - ``-tilepath <dir>``, ``-s``
     - folder of the input mosaic
     - Folder holding the tile images the mosaic lists. Must exist.

Example, on the two-tile Redmond TEM mosaic ``Stage_two_tiles.mosaic`` (about 11.5%
overlap) and its tiles ``127.png`` and ``148.png`` from the Nornir test images
(``Images/Alignment/Redmond``; the tiles are in its ``001`` folder, copied here to
``tiles``)::

    nornir-translatemosaic -input Stage_two_tiles.mosaic -output translated.mosaic -tilepath tiles

It prints the alignment progress, ending with ``Wrote: translated.mosaic``, and
writes ``translated.mosaic`` (about 8 s on the test workstation). The input stored a
mesh transform per tile; the output stores a translate-only ``Rigid2DTransform`` per
tile::

    format_version_number: 1
    number_of_images: 2
    pixel_spacing: 1
    use_std_mask: 0
    image:
    127.png
    Rigid2DTransform_double_2_2 vp 3 0.0 0.0 8.5146484375 fp 2 0.0 0.0
    image:
    148.png
    Rigid2DTransform_double_2_2 vp 3 0.0 3633.916259765625 0.0 fp 2 0.0 0.0

With the tiles next to the mosaic, ``-tilepath`` can be left out; the output of
``nornir-translatemosaic -i Stage_two_tiles.mosaic -o out`` is byte-identical to the
file above and is named ``out.mosaic``. Tile paths are resolved relative to the tile
folder, so mosaics listing tiles in subfolders need that folder as ``-tilepath``.

``nornir-assemble`` (``scripts/nornir_assemble.py``) renders the tiles of a
``.mosaic`` file into one image and writes it with a mask image. Options
(``nornir-assemble -h`` prints the same list):

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Option
     - Default
     - Meaning
   * - ``-input <path>``, ``-i``
     - required
     - Input ``.mosaic`` file. Must exist.
   * - ``-output <path>``, ``-o``
     - required
     - Output image, written as 8 bits per pixel. ``.png`` is appended when the
       name has no extension; an existing folder gets ``<mosaic name>.png``.
   * - ``-scale <float>``, ``-s``
     - 1.0
     - Scale factor applied to the transforms and to the output; ``0.25`` writes
       an image a quarter of the size on each side.
   * - ``-tilepath <dir>``, ``-p``
     - folder of the input mosaic
     - Folder holding the tile images the mosaic lists. Must exist.
   * - ``-cuda``, ``-c``
     - off
     - Use the GPU (CuPy) when available. Not checked by the loop (no GPU in the
       documentation checks); the default uses NumPy.

Besides the image, the command writes a mask image next to it, named
``<output name>_mask<extension>``, that is white where a tile covers the image.

Example, on the two-tile Redmond TEM mosaic ``Stage_two_tiles.mosaic`` and its tiles
``127.png`` and ``148.png`` from the Nornir test images (``Images/Alignment/Redmond``;
the tiles are in its ``001`` folder, copied here to ``tiles``)::

    nornir-assemble -input Stage_two_tiles.mosaic -output assembled.png -tilepath tiles

It prints the progress, ending with the two files it wrote (about 17 s on the test
workstation)::

    Wrote: assembled.png
    Wrote: assembled_mask.png

``assembled.png`` is an 8-bit grayscale image 7700 pixels wide and 4096 high, and
``assembled_mask.png`` is a 1-bit image of the same size. With ``-scale 0.25`` the
two images are 1925 x 1024 pixels. With the tiles next to the mosaic, ``-tilepath``
can be left out, and ``-output out`` writes ``out.png`` and ``out_mask.png``.
Assembly is the "closest tile centre wins" compositing, so overlapping tiles are not
averaged.

**API reference**

* :doc:`../api/nornir_imageregistration`
