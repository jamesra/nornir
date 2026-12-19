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
     - Use the GPU (CuPy) when available; the default uses NumPy.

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

``nornir-scaletransform`` (``scripts/nornir_scaletransform.py``) multiplies a ``.stos``
file by a scale factor and writes the result as a new ``.stos`` file, for example to
reuse a transform made at one downsample level at another. Options
(``nornir-scaletransform -h`` prints the same list):

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Option
     - Default
     - Meaning
   * - ``-input <path>``, ``-i``
     - required
     - Input ``.stos`` file. Must exist.
   * - ``-output <path>``, ``-o``
     - required
     - Output ``.stos`` file. The output folder is created if missing.
   * - ``-scale <value>``, ``-s``
     - required
     - Factor applied to the image dimensions and to the transform's coordinates. A
       value above 1 enlarges the coordinate space (``2`` doubles it).

Example, on the control-to-mapped transform
``690-691_ctrl-TEM_Leveled_map-TEM_Leveled.stos`` from the ``StosBrute16`` folder of
the ``idoc_690_691`` test fixture, copied to ``in.stos``::

    nornir-scaletransform -input in.stos -output out/scaled2.stos -scale 2

It prints ``Wrote: out/scaled2.stos``. Compared with ``in.stos``, the output has:

* both image dimension lines doubled (``1 1 484 482`` becomes ``2 2 967 963``);
* the translation and the rotation centre of the ``Rigid2DTransform`` doubled
  (``vp 3 0.015182234046702388 26.324905395507812 -129.3226318359375 fp 2 241.5 240.5``
  becomes ``vp 3 0.015182234046702388 52.649810791015625 -258.645263671875 fp 2 483.0 481.0``),
  while the rotation angle (the first ``vp`` value) is unchanged;
* the image and mask paths rewritten relative to the output file's folder. They were
  ``../0691/...`` and are ``../../0691/...`` because the output is one folder deeper
  than the input.

Only the ``.stos`` file changes; the images it names are not touched.

``nornir-addtransforms`` (``scripts/nornir_addtransforms.py``) chains two ``.stos`` files:
it maps the control space of the warped transform to the control space of the fixed
transform and writes the result as a new ``.stos`` file, for example to carry a section's
transform to the centre section of a volume through the transform of its neighbour.
Options (``nornir-addtransforms -h`` prints the same list):

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Option
     - Default
     - Meaning
   * - ``-output <path>``, ``-o``
     - required
     - Output ``.stos`` file. The output folder is created if missing.
   * - ``-fixed <path>``, ``-f``
     - required
     - The control-to-volume transform (for example ``3->1``). Must exist.
   * - ``-warped <path>``, ``-w``
     - required
     - The mapped-to-control transform (for example ``4->3``). Must exist.

Example, using ``1076-1177.stos`` from the ``SliceToVolume`` test fixture, copied to
``in.stos``. Only the mechanics are shown: the same file is used for both inputs, so the
result is that transform applied twice and does not describe a real section pair::

    nornir-addtransforms -warped in.stos -fixed in.stos -output out/sum.stos

It prints ``Wrote: out/sum.stos``. The image dimension lines and the image and mask paths
are copied from the warped transform. The control points of the grid change as follows
(first four values of the ``vp`` list)::

    in.stos   vp 8 116.422 -45.076 1352.863 -45.077 ...
    sum.stos  vp 8 243.585 -94.594 1594.103 -94.596 ...

When an image path cannot be written relative to the output folder (here the images are on
a drive the folder is not on), the tool prints a ``STOS path cannot be expressed relative``
message and writes the path as an absolute one. The images themselves are not touched.

``nornir-slice-to-mosaic`` (``scripts/nornir_slicetomosaic.py``) renders the warped
(mapped) image of a ``.stos`` file into the space of the fixed (control) image and writes
it as one image, for example to look at how well two sections line up. Options
(``nornir-slice-to-mosaic -h`` prints the same list):

.. list-table::
   :header-rows: 1
   :widths: 22 12 66

   * - Option
     - Default
     - Meaning
   * - ``-input <path>``, ``-i``
     - required
     - Input ``.stos`` file. Must exist.
   * - ``-output <path>``, ``-o``
     - required
     - Output image. The output folder is created if missing.
   * - ``-fixed <path>``, ``-f``
     - the ``.stos`` entry
     - Fixed image; replaces the control image path stored in the ``.stos`` file.
       Must exist.
   * - ``-warped <path>``, ``-w``
     - the ``.stos`` entry
     - Warped image; replaces the mapped image path stored in the ``.stos`` file.
       Must exist.
   * - ``-scale <float>``, ``-s``
     - 1.0
     - Factor applied to the transform and to the output, for input images that are
       a different size than the transform.
   * - ``-cuda``, ``-c``
     - off
     - Use the GPU (CuPy) when available; the default uses NumPy.

The images named inside the ``.stos`` file must exist; when they do not (a ``.stos``
copied to another machine), pass ``-fixed`` and ``-warped``.

Example, on the control-to-mapped transform
``690-691_ctrl-TEM_Leveled_map-TEM_Leveled.stos`` from the ``Grid32`` folder of the
``PlatformRaw/IDOC/RC2_4Square_Aligned/TEM`` test fixture (copied to ``in.stos``), with
the downsample-32 images ``0691_TEM_Leveled.png`` (the control image, copied to
``fixed.png``) and ``0690_TEM_Leveled.png`` (the mapped image, copied to
``warped.png``) from ``0691/TEM/Leveled/Images/032`` and ``0690/TEM/Leveled/Images/032``::

    nornir-slice-to-mosaic -input in.stos -output out/warped_out.png -fixed fixed.png -warped warped.png

It prints ``Wrote: out/warped_out.png`` (about 2 s on the test workstation) and writes
an 8-bit grayscale image 242 x 242 pixels, the size of the fixed image. With
``-scale 0.5`` the output is 121 x 121 pixels. Without ``-fixed`` and ``-warped`` the
command stops with ``Unable to read size from <path>`` when the paths in the ``.stos``
file do not exist on the machine. Only the output image is created; the ``.stos``
file and the input images are not touched.

**API reference**

* :doc:`../api/nornir_imageregistration`
