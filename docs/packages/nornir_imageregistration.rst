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

**API reference**

* :doc:`../api/nornir_imageregistration`
