# Compute code histograms for older quantized volumes

Add the code histogram and display range to the sections of a quantized volume that was imported before Nornir
recorded them, so the sections build, register and show in Viking with the right contrast.

A quantized section stores each tile as 8-bit codes in steps of the detector's noise (the `Quantized` filter;
see [What the Nornir TEM pipeline does to the images](https://connectomes.pitt.edu/explanation/nornir-tem-pipeline.html), Contrast). Since
5 November 2026 the import also records, on that filter, how many pixels have each code (`<CodeHistogram>`) and the
codes that cut off the darkest and brightest 0.01% of pixels (`CrushDisplayMin`, `CrushDisplayMax`). Volumes imported
earlier (RC1's quantized copy, for one) lack both, and three things go wrong without them:

- `AdjustAssembledContrast` cannot make the `Leveled` images that registration reads.
- Viking has no display range or histogram: its contrast window opens on the full code range, where a section that
  uses codes 12 to 33 of 255 shows as nearly flat dark grey, and **Auto** cannot place the gamma.
- The coarser levels of the tile pyramid and the Viking tiles keep the full-resolution step, so a zoomed-out view
  shows a few grey levels instead of a smooth image.

`ComputeCodeHistograms` reads the section's full-resolution tiles and records the same values the import would
have. It changes no mosaic and no tile placement, so annotations do not move.

## Before you start

- A shell in the build appliance with the volume folder in `VOL`, as in [Build a volume](https://connectomes.pitt.edu/how-to/build-a-volume.html):

  ```bash
  VOL=/storage4/Volumes/MyVolume
  ```

- No other pipeline running on the volume.
- Time: the command decodes every full-resolution tile of each section once, and the next `TEMBuild` rebuilds the
  coarse levels of each section's tile pyramid and Viking tiles. Plan it like a build of those sections
  ([Disk space and run time for a volume](https://connectomes.pitt.edu/reference/volume-disk-space-and-run-time.html)).

## 1. Find the sections without a histogram

```bash
grep -L '<CodeHistogram' "$VOL"/*/[0-9]*/*/Quantized/VolumeData.xml
```

Each line is a quantized section's `Quantized` filter with no histogram. No output: every quantized section has one, and
you are done. Sections built with `TEMBuildLegacy` have no `Quantized` filter and need none.
`nornir-build PrintContrast "$VOL" -Sections <n> -Filters Quantized` also says
`no display range (run ComputeCodeHistograms)` for such a section.

Collect the section numbers for the next step:

```bash
S=$(grep -L '<CodeHistogram' "$VOL"/*/[0-9]*/*/Quantized/VolumeData.xml | sed -E 's#.*/0*([0-9]+)/[^/]+/Quantized/VolumeData.xml#\1#' | sort -n | paste -sd, -)
echo "$S"
```

## 2. Compute the histograms

```bash
nornir-build ComputeCodeHistograms "$VOL" -Sections "$S"
```

The defaults are the import's: `-Filters Quantized`, `-Min 0.0001` and `-Max 0.9999` (the display range cuts 0.01%
of the pixels at each end), and `-SampleEvery 1` (every tile is read). A filter that already has a histogram is left
alone, so running it again is safe. To use another display range for a few sections, use the `-Min`, `-Max` and
`-Force` of [Change the contrast or prune cutoff](https://connectomes.pitt.edu/how-to/change-contrast-or-prune-cutoff.html) instead.

`-SampleEvery N` reads every Nth tile, for 1/N of the reading; the cutoffs then move by a code or two. Keep the
default for a volume people will trace on.

Check the result:

```bash
grep -L '<CodeHistogram' "$VOL"/*/[0-9]*/*/Quantized/VolumeData.xml
grep -ho 'CrushDisplayM[a-z]*="[^"]*"' "$VOL"/*/[0-9]*/*/Quantized/VolumeData.xml | sort | uniq -c
```

The first prints nothing; the second lists each display range in use. On the tutorial volume, with the histograms
removed and computed again, both sections got back exactly the range their import recorded (12-33 and 15-35).

## 3. Rebuild

```bash
TEMBuild "$VOL"
```

The log shows the work the histograms unlock, once per section:

```text
Tile pyramid level 4 of .../TEM/0695/TEM/Quantized/TilePyramid was quantized before the level rule; rebuilding its coarse levels
Tileset level 2.0 was quantized before the level rule; rebuilding it: .../TEM/0695/TEM/Quantized/Tileset/002
```

Each coarse level gets its own 8-bit step from the histogram (sections imported between 5 November and
3 December 2026 have a histogram but get this rebuild too). `AdjustAssembledContrast` writes the `Leveled` images
that are missing or whose range changed, and `CreateVikingXML` writes the range and histogram into
`Mosaic.VikingXML`. Full-resolution tiles and mosaics are not changed.

## 4. Update the volume's VikingXML

`TEMBuild` refreshes only `Mosaic.VikingXML`. Write `SliceToVolume.VikingXML`, the file annotators open, with the
same command `TEMAlign` runs, without registering anything again:

```bash
nornir-build CreateVikingXML "$VOL" -OutputFile SliceToVolume -StosGroup SliceToVolume1 -StosGroup SliceToVolumeLinear1 -StosMap SliceToVolume
```

If the volume was published with `-Host`, add the same `-Host` value. Then reopen the volume in Viking: the contrast
window shows each section's histogram, and **Auto** sets the gamma from it.

If the `Leveled` images were missing before step 3 and `TEMAlign` never ran on these sections, register them now
([Build a volume](https://connectomes.pitt.edu/how-to/build-a-volume.html), step 4).

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `AdjustAssembledContrast: skipping <path>; it needs a crushed filter with a display range (CrushDisplayMin/Max)` | The section has no display range. | Steps 2 and 3. |
| `ComputeCodeHistograms: <path> has no tile pyramid` | The filter has no tiles in the volume. | Import the section's tiles again (`TEMImport`). |
| `ComputeCodeHistograms: <path> has no level 1` | The full-resolution level is missing. | As above. |
| `ComputeCodeHistograms: no tiles in <path>` | The level-1 folder is empty. | As above. |
| `Code histogram: could not read <path>` | A damaged tile; it is left out of the histogram. | Check the tile; re-import the section if many fail. |
| The command finishes in a second and changes nothing | Every filter already had a histogram. | Expected. Use `-Force` only to recompute on purpose. |
| `Replacing <path>: assembled from tiles of another quantization` | An assembled image was made from tiles built before the level rule. | Expected once per section during step 3. |
| Viking still shows a section flat and dark | `SliceToVolume.VikingXML` was not written again, or Viking has the old file. | Step 4, then reopen the volume. |
