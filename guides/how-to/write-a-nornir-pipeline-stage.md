# Write a Nornir pipeline stage

Add a `nornir-build` pipeline, or a step in one, so that the XML picks the nodes to work on and a short Python
function does the work for one node.

A pipeline is a `<Pipeline>` element in `nornir-buildmanager/nornir_buildmanager/config/Pipelines.xml`. Its name is
the `nornir-build` command (`nornir-build <Pipeline> <volume> <options>`), its `<Arguments>` are that command's
options, and its body walks the volume tree in `VolumeData.xml`
([how a volume folder is organised](https://connectomes.pitt.edu/explanation/nornir-volume-structure.html)). Each `<PythonCall>` in it calls one
function in `nornir_buildmanager.operations`. That function is the stage.

The engine already selects nodes, skips missing ones, deletes invalid ones and saves what changed. Leave all of
that to the XML. The Python handles one node it is given.

Set up the checkout first: [Build and test the tools from source](https://github.com/jamesra/Viking/blob/dev/guides/how-to/build-and-test-from-source.md), section Nornir,
or the [Nornir programmer shell](nornir-programmer-shell.md), which step 5 uses.

## 1. Find a pipeline that does something similar

1. Open `Pipelines.xml` and find two or three pipelines that visit the same kind of node (sections, channels,
   filters, pyramid levels, `.stos` transforms). Read them in full.
2. Search `nornir_buildmanager/operations/*.py` for a function that already does the per-node work, for example
   `tile.BuildImagePyramid` (coarser levels from a finer one), `tile.AssembleTransform`, `general.MovePath`,
   `block.FixStosFilePaths` or `setters.*`. If one exists, call it from the XML and write no Python.
3. A new pipeline argument is a new option every user sees. Agree it with the maintainer before you add it.

## 2. Write the XML

`AdjustAssembledContrast` is a short, current example. It walks sections, then channels, picks one filter, sets up
the output filter once, then handles each assembled level:

```xml
<Pipeline Name="AdjustAssembledContrast" Help="..." Epilog="...">
    <Arguments>
        <Argument flag="-Sections" dest="Sections" type="IntegerList" required="False" help="..."/>
        <Argument flag="-Channels" default="*" dest="ChannelsRegEx" type="str" required="False" help="..."/>
        <Argument flag="-InputFilter" dest="InputFilter" default="Quantized" required="False" help="..."/>
        <Argument flag="-OutputFilter" dest="OutputFilter" default="Leveled" required="False" help="..."/>
        <Argument flag="-Downsample" dest="Levels" type="IntegerList" required="False" help="..."/>
    </Arguments>

    <Iterate VariableName="section_node" XPath="Block/Section">
        <RequireSetMembership Attribute="Number" List="#Sections"/>
        <Iterate VariableName="ChannelNode" XPath="Channel">
            <RequireMatch Attribute="Name" RegEx="#ChannelsRegEx"/>
            <Select VariableName="FilterNode" XPath="Filter[@Name='#InputFilter']" Required="Any"/>
            <PythonCall Function="tile.PrepareAssembledContrastFilter" InputFilter="#FilterNode"
                        OutputFilterName="#OutputFilter"/>
            <Iterate VariableName="LevelNode" Root="FilterNode" XPath="ImageSet/Level">
                <RequireSetMembership Attribute="Downsample" List="#Levels"/>
                <PythonCall Function="tile.AutolevelAssembledImage" level_node="#LevelNode"
                            OutputFilterName="#OutputFilter"/>
            </Iterate>
        </Iterate>
    </Iterate>
</Pipeline>
```

`#Name` in any attribute is replaced by the argument or variable `Name`, so XPaths can use arguments
(`Filter[@Name='#InputFilter']`). The engine accepts these elements:

| Element | Does | When nothing matches |
|---|---|---|
| `<Argument flag dest default type help>` | An `argparse` option. `dest` becomes a keyword argument of every `PythonCall` and a `#dest` variable. `type="IntegerList"` parses `1,3,5-7`. | Omitted with no default: `None`. |
| `<Iterate VariableName XPath [Root] [Validate] [SortAttribute]>` | Runs its children once per matching node, bound to `VariableName`. | Each node is validated first; an invalid node is **deleted** and skipped. `Validate="False"` keeps invalid nodes (needed when you repair what they point to). |
| `<Select VariableName XPath [Root] [Required]>` | Binds the first match. | Inside an `Iterate`: skips that iteration. At the top level: skips the rest of the pipeline and exits 0. `Required="True"` makes no match an error instead; use it on the node the pipeline exists to process, never on per-section selects. `Required="Any"` skips sections that lack the node, but stops the run with an error if it matched in no section at all. |
| `<RequireMatch Attribute RegEx [Root]>` | The attribute must match the regular expression. | Skips the iteration. |
| `<RequireSetMembership Attribute List [Root]>` | The attribute must be in a list argument (`#Sections`, `#Levels`). | Skips the iteration. If the list argument was not given, everything passes. |
| `<PythonCall Function="module.func" [Module] name="#var">` | Calls `nornir_buildmanager.operations.<module>.<func>` (or `Module`). | An exception stops the pipeline. |

Put `Required="Any"` on the per-section `Select` of the input the user names (`Filter[@Name='#InputFilter']`).
Without it, a misspelt `-InputFilter` skips every section and the run exits 0 with only a warning; with it, the run
exits 1 and lists the filters that do exist.

Give the pipeline `Help`, `Description` and an `Epilog` example in the command-first order
`nornir-build <Pipeline> <volume> ...`; `nornir-build help <Pipeline>` prints them.

## 3. Write the Python stage

1. Put the function in the `operations` module that matches the node type. A new module must also be imported in
   `nornir_buildmanager/operations/__init__.py`, or the engine cannot find it.
2. Name the parameters after the `PythonCall` attributes and end with `**kwargs`: the engine passes every argument,
   every bound variable, the element's own attributes, `Parameters` (only `<Parameters><Entry>` items), `Logger`,
   `VolumeElement` and `VolumeNode`.

   % check: skip excerpt of nornir-buildmanager operations/tile.py

   ```python
   def AutolevelAssembledImage(level_node: LevelNode, OutputFilterName: str,
                               Logger: logging.Logger | None = None, **kwargs):
       InputFilter = level_node.FindParent('Filter')
       ...
   ```

3. Reach parents with `node.FindParent('Filter')` or `FindParent('Channel')` rather than passing them in.
4. Return or `yield` every node you changed; the engine saves the file that holds it. Yield a newly created parent
   (the channel after `GetOrCreateFilter`) before its child. Return `None` when nothing changed.
5. Make it cheap to re-run. Store what the output was built from (a checksum of the input file, the parameters) on
   the output node, and return `None` when they still match. This is how volumes rebuild themselves: when an input
   changes, the next run of the same pipeline rebuilds only what depended on it. Users never delete derived
   filters by hand, so a stage that misses an input change leaves stale images in the volume.

   Use `nornir_shared.checksum.FileChecksum` (the md5 of the file's bytes) for an input image.
   `FilesizeChecksum` is only the file size: two different images of the same size match, and the stale output
   stays.

### Inputs and outputs in the volume tree

A stage reads nodes the XML handed it and writes a new node next to them, never into the input. For an image stage
the input is a level of a filter's assembled images and the output is a new filter in the same channel, in its own
folder ([how a volume folder is organised](https://connectomes.pitt.edu/explanation/nornir-volume-structure.html)):

```text
TEM/0695/TEM/Leveled/Images/016/0695_TEM_Leveled.png      input: section 695, channel TEM, filter Leveled, level 16
TEM/0695/TEM/Inverted/Images/016/0695_TEM_Inverted.png    output: a new filter Inverted, same level
```

Get or create the output with `channel_node.GetOrCreateFilter(name)`, then
`output_filter.Imageset.GetOrCreateImage(downsample, output_filter.DefaultImageName('.png'), GenerateData=False)`.
The image set's own `VolumeData.xml` (`Inverted/Images/VolumeData.xml`; the filter's file only links to it) then
records what the image was built from:

% check: skip VolumeData.xml written by an example stage on a test volume

```xml
<ImageSet Path="Images" InputTransform="Grid" InputTransformChecksum="6130cd96..." InputTransformType="...">
  <Level Path="016" Downsample="16">
    <Image Path="0695_TEM_Inverted.png" SourceImageChecksum="8a5753a1..." Checksum="165792" />
  </Level>
</ImageSet>
```

`InputTransform*` are copied from the input's `ImageSet`, so later stages know which mosaic placed the image;
`SourceImageChecksum` is the md5 of the input image that step 3.5 compares.

A stage that changes images changes what annotators trace. Say in the pipeline's `Help` what it does to the tissue
image (contrast, geometry, resolution), and keep the transform and mask attributes of the input on the output, as
`PrepareAssembledContrastFilter` does, so later stages place it in the same space.

## 4. Test the pipeline, not only the function

A test that calls the Python directly misses the XML's selection and skipping. Build a small volume in a temporary
folder, run the pipeline through `build.Execute`, reload and check:

% check: skip excerpt of a pytest fixture; needs a Nornir checkout

```python
from nornir_buildmanager import build
from nornir_buildmanager.volumemanager import BlockNode, ChannelNode, FilterNode, SectionNode, VolumeManager

volume = VolumeManager.Load(path, Create=True)
_, block = volume.UpdateOrAddChildByAttrib(BlockNode.Create('TEM'), 'Name')
_, section = block.UpdateOrAddChildByAttrib(SectionNode.Create(1), 'Number')
...
VolumeManager.Save(volume)

build.Execute([path, '-debug', 'AdjustAssembledContrast', '-InputFilter', 'Quantized', '-OutputFilter', 'Leveled'])
leveled = VolumeManager.Load(path).find('Block/Section/Channel').GetFilter('Leveled')
```

`-debug` lets the stage's exception reach the test unwrapped. The full example is
`nornir-buildmanager/tests/operations/test_autolevel_assembled.py`. Test at least: the output is right, a second run
rewrites nothing, a changed input rebuilds, and a node that should be skipped is skipped. After deleting attributes
in a fixture, set `node.AttributesChanged = True`, or the save does not write the change.

Run your test and the check that every `PythonCall` in `Pipelines.xml` names a function that exists, from the
umbrella root:

```bash
NORNIR_HEADLESS=1 python -m pytest nornir-buildmanager/tests/operations/test_autolevel_assembled.py nornir-buildmanager/tests/pipeline/test_pipelines_xml_importable_stages.py -q
```

Then check the command line the user will see:

```bash
nornir-build help AdjustAssembledContrast
```

## 5. Run it on test data

A real section catches what a fixture misses: the node names TEMBuild writes, image sizes, and whether a later
build keeps your output. Work in the [Nornir programmer shell](nornir-programmer-shell.md), where your checkout is
installed and the test data is mounted read-only. Copy one section each time; never reuse a copy a failed run
touched.

1. Copy section 695 of the `RC2_4Square` capture (four tiles) and build it. On a CPU this takes a few minutes:

   ```bash
   W=/tmp/nornir-test-output/my-stage
   mkdir -p $W/capture
   cp -r /nornir-testdata/PlatformRaw/IDOC/RC2_4Square/695 $W/capture/
   TEMImport $W/volume $W/capture
   TEMBuild $W/volume
   ```

   The section now has `Quantized`, `Leveled` (assembled levels 16 and 32) and `Mask` filters.

2. Run your pipeline, then check its output in the section's folder (`$W/volume/TEM/0695/TEM/`) and in its
   `VolumeData.xml`:

   ```bash
   nornir-build <YourPipeline> $W/volume -Downsample 16
   ```

3. Run it again: nothing may be rewritten. Record the output's md5 first and compare after:

   ```bash
   md5sum $(find $W/volume/TEM -path '*<OutputFilter>*' -name '*.png') > $W/out.md5
   nornir-build <YourPipeline> $W/volume -Downsample 16
   md5sum -c --quiet $W/out.md5
   ```

   `md5sum -c --quiet` prints nothing when every file is unchanged; check the file times too.

4. Change the input (rebuild it with other settings, or overwrite the input image), run again and check the output
   was rebuilt.
5. Run `TEMBuild $W/volume` again and check your filter is still there. A node that fails validation is deleted
   by the next pipeline that iterates over it.
6. Pass a misspelt input name (`-InputFilter Levelled`): the run should exit 1 (`Required="Any"`, step 2).
7. Delete `$W` when done.

## 6. Commit

1. Commit inside `nornir-buildmanager`, then the new submodule pointer in the umbrella
   ([Ship a Nornir change across submodules](ship-a-nornir-change-across-submodules.md)).
2. If the pipeline belongs on the usual path for building a volume, add it to Nornir's
   [pipeline catalogue](https://github.com/jamesra/nornir/blob/dev/docs/pipelines.rst) and to
   [Build a volume](https://connectomes.pitt.edu/how-to/build-a-volume.html).
3. Record the reason for an image-processing choice (a parameter, a rejected alternative, a measurement) in
   `docs/publication_notes.md`.

## Troubleshooting

| Message or symptom | Cause | Fix |
|---|---|---|
| `Stage implementation not found: nornir_buildmanager.operations.<module>.<func>` (a `PipelineError`) | The function name in `Function` is wrong, or a new module is not imported in `operations/__init__.py`. | Fix the name or add the import; `test_pipelines_xml_importable_stages.py` finds these before a long run. |
| `Unexpected element name in Pipeline.XML: <tag>` | An element the engine does not know (a typo, or `<Parameter>` for `<Parameters>`). | Use only the elements in the table above. |
| `List attribute missing on <RequireSetMembership> node` | `RequireSetMembership` without `List`. | Add `List="#<dest>"`. |
| `Required Select matched nothing: XPath ... under ...` | A `Select Required="True"` found no node, for example a misspelt `StosMap` name. | Check the name the user passed; the pipeline stopped on purpose. |
| The pipeline exits 0 and did nothing | A top-level `Select` without `Required="True"` matched nothing, or a per-section one without `Required="Any"` matched in no section (`Select matched nothing; skipping the rest of this step` warnings). | Add `Required="True"` to the node the pipeline exists to process, `Required="Any"` to the per-section input. |
| `Select <Variable> matched nothing in any section: XPath ... Existing Filter: ...` | A `Required="Any"` select found nothing in any section, for example a misspelt `-InputFilter`. | Use one of the names listed. |
| A changed input image does not rebuild the output | The stored checksum is the file size (`FilesizeChecksum`), and the new image has the same size. | Store `FileChecksum` (md5) instead (step 3.5). |
| Nodes vanish from `VolumeData.xml` during a run | `Iterate` deleted nodes that failed validation. | Use `Validate="False"` on an `Iterate` that must see invalid nodes; `nornir-build -no-delete ...` logs what would be deleted without deleting it. |
| `<module>.<func> Exception` followed by a traceback | The stage raised; without `-debug` the engine wraps the exception and stops the pipeline. | Read the traceback; run with `-debug` to stop in a debugger at the original exception. |
| An attribute on `PythonCall` always has its default value | The stage reads it from `Parameters`, which holds only `<Entry>` items. | Take it as a keyword argument of the function. |
| A rerun rebuilds everything | The stage has no stored checksum to compare. | Store the input's checksum on the output and return `None` when it matches (step 3.5). |
