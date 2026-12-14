"""Install a hand-rescued Translated and Grid mosaic as a section's locked production transforms.

Run after the Prune pipeline has produced the new Prune transform. Before anything is written, the new mosaics
are shifted rigidly so the section's centre tile (tile 0 when both mosaics have it) sits at the same
coordinates as in the mosaics being replaced. Annotations are stored in mosaic coordinates, so this keeps
them on the right tissue. The mosaic origin may therefore not be (0, 0).

Then it replaces the files behind the Translated_Prune and Grid transform nodes, re-points each node at its
input transform's current checksum, recomputes the node checksums, and locks both, the way TranslateTransform
and GridTransform leave them. A section with no Prune node (adopted from an older build, e.g. RC1_Crush 54) is
installed onto Stage -> Translated_Stage -> Grid instead; the new mosaics must then only use Stage tiles.

usage: install_rescue.py <volume root> <section> <translated.mosaic> <grid.mosaic>
           (--annotation-rescue-report PATH | --no-annotations)
           [--anchor-tile N] [--allow-negative-origin] [--no-anchor] [--dry-run]
           [--old-translated PATH] [--old-grid PATH] [--create-translated-node]

POLICY (set by the user 2026-11-04): a repaired mosaic is not installed until the section's annotations have been
rescued, i.e. mapped from the old mosaic coordinates to the new (scripts/remap_mosaic_points.py), or the user has
confirmed the section has none. A real install therefore needs --annotation-rescue-report or --no-annotations.

--create-translated-node: for a section whose Grid names a Translated_Prune input that the channel does not have
(510 and 1034: the 2015 build translated Stage or kept only the files), add a Translated_Prune node
(Translated_Prune_Max0.5.mosaic, input Prune) before installing, as TranslateTransform would. Without the flag a
missing node is still an error. There is then no old Translated mosaic, so anchoring needs --old-translated.

--old-translated/--old-grid name the mosaics being replaced when they are no longer the files behind the nodes
(for example the backups, to see what the shift would have been). --no-anchor installs at the new coordinates.
Assemble keeps only the part of a mosaic at non-negative coordinates, so if the shift would put tiles below
(-64, -64) the script refuses unless --allow-negative-origin is given: the better fix is then to translate the
annotations from the old mosaic coordinates to the new.
"""
import argparse
import os
import shutil
import sys
import tempfile

import numpy as np

import nornir_imageregistration
import nornir_imageregistration.mosaic_tileset
from nornir_buildmanager.volumemanager import VolumeManager
from nornir_buildmanager.volumemanager.datanode import DataNode
from nornir_buildmanager.volumemanager.mosaicbasenode import MosaicBaseNode
from nornir_buildmanager.volumemanager.transformnode import TransformNode

import rescue_images

NEGATIVE_ORIGIN_LIMIT_PX = 64.0  # the same limit Assemble warns at


def section_manual_offsets(channel_dir: str, translated_name: str) -> list:
    """The section's manual offsets (<translated>_ManualOffsets.csv beside the mosaic); [] when it has none."""
    path = os.path.join(channel_dir, MosaicBaseNode.GetFilename(translated_name, "_ManualOffsets", Ext=".csv"))
    try:
        return list(nornir_imageregistration.settings.LoadMosaicOffsets(path) or [])
    except FileNotFoundError:
        return []


#: Translate's side files (suffix, Data node name) as TranslateTransform names them; copied with the mosaic.
TRANSLATE_SIDE_FILES = (("_Settings", ".json", "Translate Mosaic Settings"),
                        ("_TranslateReport", ".json", "Translate Report"),
                        ("_Graph", ".tsv", "Translate Graph"))


def copy_translate_side_files(source_dir: str, channel, translated_name: str) -> None:
    """Copy the settings, report and graph that sit beside the new Translated mosaic into the channel, with nodes.

    A pipeline run in a scratch volume writes them there; a hand rescue usually has none, and then the channel's
    own files stay (printed, so the install log says which).
    """
    for suffix, ext, node_name in TRANSLATE_SIDE_FILES:
        name = MosaicBaseNode.GetFilename(translated_name, suffix, Ext=ext)
        src = os.path.join(source_dir, name)
        if not os.path.exists(src):
            print(f"{name}: none beside the new mosaic; the section's own copy is kept")
            continue
        shutil.copy2(src, os.path.join(channel.FullPath, name))
        channel.UpdateOrAddChildByAttrib(DataNode.Create(Name=node_name, Path=name), "Name")
        print(f"{name}: copied from {src}")


def tile_centres(mosaic_path: str, image_dir: str) -> tuple[dict[int, np.ndarray], tuple[float, float]]:
    """Full-resolution (Y, X) centre of every tile's target-space bounding box, and the mosaic's (MinY, MinX)."""
    tileset = nornir_imageregistration.mosaic_tileset.CreateFromMosaic(
        nornir_imageregistration.Mosaic.LoadFromMosaicFile(mosaic_path), image_folder=image_dir,
        image_to_source_space_scale=4)
    centres = {}
    for tile_id, tile in tileset.items():
        box = tile.TargetSpaceBoundingBox
        centres[int(tile_id)] = np.array([(box.MinY + box.MaxY) / 2.0, (box.MinX + box.MaxX) / 2.0])
    bbox = tileset.TargetBoundingBox
    return centres, (float(bbox.MinY), float(bbox.MinX))


def shifted_copy(src: str, delta: np.ndarray, dst: str) -> None:
    """Write src with every tile's target space moved by delta (Y, X)."""
    mosaic = nornir_imageregistration.Mosaic.LoadFromMosaicFile(src)
    for transform in mosaic.ImageToTransform.values():
        transform.TranslateFixed(delta)
    mosaic.SaveToMosaicFile(dst)


def choose_anchor(requested: int | None, tables: list[dict[int, np.ndarray]]) -> int:
    """Tile 0 (or the requested tile) when every mosaic has it, else the common tile nearest the old centre."""
    common = set.intersection(*(set(t) for t in tables))
    if not common:
        raise SystemExit("The old and new mosaics share no tile to anchor on")
    wanted = 0 if requested is None else requested
    if wanted in common:
        return wanted
    if requested is not None:
        raise SystemExit(f"Tile {requested} is not in every mosaic being compared")
    old_centre = np.mean([c for c in tables[0].values()], axis=0)
    nearest = min(common, key=lambda t: float(np.linalg.norm(tables[0][t] - old_centre)))
    print(f"tile 0 is missing from a mosaic (pruned, or not placed); anchoring on tile {nearest}, nearest the old centre")
    return nearest


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("section")
    parser.add_argument("translated")
    parser.add_argument("grid")
    parser.add_argument("--anchor-tile", type=int, default=None)
    parser.add_argument("--allow-negative-origin", action="store_true")
    parser.add_argument("--no-anchor", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--old-translated")
    parser.add_argument("--old-grid")
    parser.add_argument("--annotation-rescue-report",
                        help="the VikingAU remap-from-tiles --dry-run report (tiles.json.report.txt) for this section")
    parser.add_argument("--no-annotations", action="store_true", help="the user confirmed this section has no annotations to rescue")
    parser.add_argument("--create-translated-node", action="store_true",
                        help="add a Translated_Prune node (input Prune) when the channel has none")
    args = parser.parse_args()
    rescue_images.filter_name()  # before the volume loads: without RESCUE_FILTER the install stops here, loudly
    if not args.dry_run and not args.annotation_rescue_report and not args.no_annotations:
        raise SystemExit("Policy: annotations must be rescued before a repaired mosaic is installed. Pass "
                         "--annotation-rescue-report <tiles.json.report.txt> from VikingAU remap-from-tiles --dry-run, "
                         "or --no-annotations if the user has confirmed there are none.")
    if args.annotation_rescue_report and not os.path.exists(args.annotation_rescue_report):
        raise SystemExit(f"Annotation rescue report not found: {args.annotation_rescue_report}")

    vol = VolumeManager.Load(args.root)
    channel = vol.find(f"Block/Section[@Number='{args.section}']").find("Channel[@Name='TEM']")
    # Sections adopted from an older build (RC1_Crush 54 from RABBIT) have no Prune step: Stage -> Translated_Stage
    # -> Grid, with the tile drops in Translated_Stage. Install onto that chain when the section has no Prune node.
    has_prune = channel.GetChildByAttrib("Transform", "Name", "Prune") is not None
    unpruned = not has_prune and channel.GetChildByAttrib("Transform", "Name", "Translated_Stage") is not None
    input_name, translated_name = ("Stage", "Translated_Stage") if unpruned else ("Prune", "Translated_Prune")
    chain = ("Stage", translated_name, "Grid") if unpruned else ("Stage", "Prune", "Translated_Prune", "Grid")
    nodes = {name: channel.GetChildByAttrib("Transform", "Name", name) for name in chain}
    missing = [name for name, node in nodes.items() if node is None]
    if missing == ["Translated_Prune"] and args.create_translated_node:
        nodes["Translated_Prune"] = TransformNode.Create(
            Name="Translated_Prune", Type="_Max0.5", Path="Translated_Prune_Max0.5.mosaic",
            attrib={"InputImageDir": rescue_images.level_dir(channel.FullPath, 4)})
        nodes["Translated_Prune"].SetTransform(nodes["Prune"])
        if not args.dry_run:
            channel.UpdateOrAddChildByAttrib(nodes["Translated_Prune"], "Path")
        print("Translated_Prune node missing: " + ("would add" if args.dry_run else "added") + " Translated_Prune_Max0.5.mosaic (input Prune)")
        missing = []
    if missing:
        present = sorted(t.attrib.get("Name") for t in channel.findall("Transform"))
        raise SystemExit(f"Section {args.section} has no {', '.join(missing)} transform (it has {', '.join(present)}). "
                         "This script installs onto Stage -> Prune -> Translated_Prune -> Grid, or onto "
                         "Stage -> Translated_Stage -> Grid when the section has no Prune node.")
    for name, node in nodes.items():
        print(f"{name:18s} {node.Path:55s} locked={node.Locked} checksum={node.attrib.get('Checksum')}")
    prune, translated, grid = nodes[input_name], nodes[translated_name], nodes["Grid"]
    old_translated = args.old_translated or translated.FullPath
    if not args.no_anchor and not os.path.exists(old_translated):
        raise SystemExit(f"No old Translated mosaic at {old_translated} to anchor on: pass --old-translated or --no-anchor")
    old_grid = args.old_grid or grid.FullPath
    image_dir = rescue_images.level_dir(channel.FullPath, 4)

    # The new mosaics may only use tiles the Prune mosaic kept (a manual rule may have removed a few more).
    prune_tiles = set(nornir_imageregistration.MosaicFile.Load(prune.FullPath).ImageToTransformString)
    for label, src in (("translated", args.translated), ("grid", args.grid)):
        tiles = set(nornir_imageregistration.MosaicFile.Load(src).ImageToTransformString)
        extra = tiles - prune_tiles
        print(f"{label}: {len(tiles)} tiles, {len(extra)} not in the {input_name} mosaic, "
              f"{len(prune_tiles - tiles)} {input_name} tiles left out")
        if extra:
            raise SystemExit(f"{label} uses tiles missing from the {input_name} mosaic: {sorted(extra)[:10]}")

    install_translated, install_grid = args.translated, args.grid
    temp_dir = tempfile.mkdtemp(prefix="rescue_anchor_")
    try:
        if not args.no_anchor:
            old_t, _ = tile_centres(old_translated, image_dir)
            old_g, _ = tile_centres(old_grid, image_dir)
            new_t, _ = tile_centres(args.translated, image_dir)
            new_g, _ = tile_centres(args.grid, image_dir)
            anchor = choose_anchor(args.anchor_tile, [old_t, old_g, new_t, new_g])
            delta_t = old_t[anchor] - new_t[anchor]
            delta_g = old_g[anchor] - new_g[anchor]
            print(f"anchor tile {anchor}: old Translated centre (Y, X) {old_t[anchor].round(1)}, new {new_t[anchor].round(1)} -> shift {delta_t.round(1)}")
            print(f"                 old Grid centre {old_g[anchor].round(1)}, new {new_g[anchor].round(1)} -> shift {delta_g.round(1)}")
            install_translated = os.path.join(temp_dir, os.path.basename(args.translated))
            install_grid = os.path.join(temp_dir, os.path.basename(args.grid))
            shifted_copy(args.translated, delta_t, install_translated)
            shifted_copy(args.grid, delta_g, install_grid)
            lowest = []
            for label, path in (("translated", install_translated), ("grid", install_grid)):
                centres, (min_y, min_x) = tile_centres(path, image_dir)
                print(f"{label} after the shift: origin (MinY, MinX) = ({min_y:.0f}, {min_x:.0f}); anchor centre {centres[anchor].round(1)}")
                lowest.append(min(min_y, min_x))
            if min(lowest) < -NEGATIVE_ORIGIN_LIMIT_PX and not args.allow_negative_origin:
                raise SystemExit(
                    "Refusing to install: the anchored mosaic extends below zero, and Assemble would keep only the part at "
                    "non-negative coordinates. Either pass --allow-negative-origin (accepting cropped assembled images), "
                    "install with --no-anchor, or translate the annotations from the old mosaic coordinates to the new.")
        if args.no_anchor:
            # Unanchored installs keep the new coordinates; a tile moved above or left of the old origin still gets
            # cropped by Assemble (section 11 v7, 2026-12-01: tile 50 at y -348).
            lowest = []
            for label, path in (("translated", install_translated), ("grid", install_grid)):
                _, (min_y, min_x) = tile_centres(path, image_dir)
                print(f"{label}: origin (MinY, MinX) = ({min_y:.0f}, {min_x:.0f})")
                lowest.append(min(min_y, min_x))
            if min(lowest) < -NEGATIVE_ORIGIN_LIMIT_PX and not args.allow_negative_origin:
                raise SystemExit("Refusing to install: the mosaic extends below zero and Assemble would crop it. Shift "
                                 "the new Translated and Grid rigidly by the same vector so they start at (0, 0).")
        if args.dry_run:
            return

        translated.Locked = False
        grid.Locked = False
        shutil.copy2(install_translated, translated.FullPath)
        shutil.copy2(install_grid, grid.FullPath)

        translated.SetTransform(prune)
        translated.ResetChecksum()
        # Record the section's own manual offsets, as TranslateTransform does: writing an empty list made the
        # recorded checksum disagree with a section that has ManualOffsets rows (RC3-v2, 2026-12-14).
        offsets = section_manual_offsets(channel.FullPath, translated_name)
        # Attribute assignment on the node (not .attrib[...]) lets the volume manager mark it changed.
        translated.ManualOffsetsChecksum = nornir_imageregistration.settings.MosaicOffsetsChecksum(offsets)
        translated.ManualOffsetsCount = str(len(offsets))
        copy_translate_side_files(os.path.dirname(os.path.abspath(args.translated)), channel, translated_name)
        grid.SetTransform(translated)
        grid.ResetChecksum()
        # Where the mosaic came from, not a refine command: it may be a hand rescue or a pipeline run elsewhere.
        grid.cmd = (f"installed by install_rescue.py from {os.path.abspath(args.grid)} "
                    "(built outside this volume; see .cursor/skills/rescue-damaged-section)")
        translated.Locked = True
        grid.Locked = True
        channel.Save()
        print(f"installed; {translated_name} checksum", translated.attrib["Checksum"], "Grid checksum", grid.attrib["Checksum"])
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
