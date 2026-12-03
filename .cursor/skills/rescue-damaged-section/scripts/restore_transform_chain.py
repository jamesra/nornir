"""Restore a section's Stage -> Prune -> Translated_Prune -> Grid transform chain from pre-import copies, then lock it.

For a re-import that changed tile pixels (a gain fix) but also rewrote or cleaned the transforms (RC3-v2 1506,
2026-12-03: the gain change cleaned the Quantized filter, ImportIDoc rewrote Stage, Prune re-ran, and Assemble's
validation deleted Grid). James: "Replace the sections in-place without destroying the transforms."

Inputs: the channel's VolumeData.xml from before the re-import and a folder holding the four .mosaic files from
before the re-import, named as the old nodes' Path attributes name them.

Checks, before anything is written (a failed check stops with exit 2 and changes nothing):
- each copy's transform checksum (current or pre-2026-08-10 format) equals its old node's Checksum;
- the old chain is linked: each node's InputTransformChecksum equals its input's Checksum;
- every tile the old Translated_Prune or Grid places is a tile of the current Stage mosaic, i.e. the re-import
  wrote it (otherwise the restored Grid would place a tile with no image).

Then, unless --dry-run: copies the four files over the live ones (a plain copy, so their mtime is now and a later
ImportIDoc does not think Stage is older than the idoc), gives the four Transform nodes the old nodes' attributes
(re-adding a deleted node), locks all four, and saves the channel through the volume manager. VolumeData.db is a
shadow of the XML and is updated by that save. Afterwards rerun Assemble and BuildImagePyramids for the section.

usage: restore_transform_chain.py <volume root> <section> <backup dir> [--backup-xml PATH] [--channel TEM] [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import xml.etree.ElementTree as ElementTree

from nornir_imageregistration.files import mosaicfile
from nornir_buildmanager.volumemanager import VolumeManager
from nornir_buildmanager.volumemanager.transformnode import TransformNode

CHAIN = ("Stage", "Prune", "Translated_Prune", "Grid")


def md5(path: str) -> str:
    """MD5 of a file, or '-' when it does not exist."""
    if not os.path.exists(path):
        return "-"
    with open(path, "rb") as handle:
        return hashlib.md5(handle.read()).hexdigest()


def mosaic_checksums(path: str) -> tuple[str, str]:
    """The (current, legacy) transform checksums of a .mosaic file."""
    mosaic = mosaicfile.MosaicFile.Load(path)
    if mosaic is None:
        raise SystemExit(f"Cannot read mosaic {path}")
    return mosaic.Checksum, mosaic.LegacyChecksum


def mosaic_tiles(path: str) -> set[str]:
    """Tile file names placed by a .mosaic file (empty when it does not exist)."""
    if not os.path.exists(path):
        return set()
    mosaic = mosaicfile.MosaicFile.Load(path)
    return set() if mosaic is None else set(mosaic.ImageToTransformString)


def old_transform_attribs(backup_xml: str) -> dict[str, dict[str, str]]:
    """The attributes of the chain's Transform elements in a channel VolumeData.xml, by Name."""
    root = ElementTree.parse(backup_xml).getroot()
    found: dict[str, dict[str, str]] = {}
    for element in root.findall("Transform"):
        name = element.attrib.get("Name")
        if name in CHAIN:
            if name in found:
                raise SystemExit(f"{backup_xml} has more than one Transform named {name}")
            found[name] = dict(element.attrib)
    missing = [name for name in CHAIN if name not in found]
    if missing:
        raise SystemExit(f"{backup_xml} has no Transform named {', '.join(missing)}")
    return found


def fail(problems: list[str]) -> None:
    """Print the problems and exit 2 if there are any."""
    if problems:
        for problem in problems:
            print("REFUSED: " + problem)
        raise SystemExit(2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("root", help="volume root (the folder holding the volume's VolumeData.xml)")
    parser.add_argument("section", type=int)
    parser.add_argument("backup_dir", help="folder holding the pre-import .mosaic copies")
    parser.add_argument("--backup-xml", help="pre-import channel VolumeData.xml (default: <backup dir>/VolumeData.xml)")
    parser.add_argument("--channel", default="TEM")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    backup_xml = args.backup_xml or os.path.join(args.backup_dir, "VolumeData.xml")

    old = old_transform_attribs(backup_xml)
    copies = {name: os.path.join(args.backup_dir, old[name]["Path"]) for name in CHAIN}

    # 1. The copies are the files the old nodes describe, and the old chain is linked.
    problems = []
    for name in CHAIN:
        if not os.path.exists(copies[name]):
            problems.append(f"no copy of {name}: {copies[name]}")
            continue
        current, legacy = mosaic_checksums(copies[name])
        recorded = old[name].get("Checksum")
        if recorded is not None and recorded not in (current, legacy):
            problems.append(f"{name} copy checksum {current} does not match the old node's {recorded}")
    for name, input_name in zip(CHAIN[1:], CHAIN[:-1]):
        link = old[name].get("InputTransformChecksum")
        if link != old[input_name].get("Checksum"):
            problems.append(f"old {name} InputTransformChecksum {link} != old {input_name} Checksum "
                            f"{old[input_name].get('Checksum')}")
    fail(problems)

    vol = VolumeManager.Load(args.root)
    section = vol.find(f"Block/Section[@Number='{args.section}']")
    if section is None:
        raise SystemExit(f"Section {args.section} not found under {args.root}")
    channel = section.find(f"Channel[@Name='{args.channel}']")
    if channel is None:
        raise SystemExit(f"Section {args.section} has no channel {args.channel}")

    # 2. Every tile the old Translated_Prune and Grid place was written by the re-import (is in the live Stage).
    live = {name: os.path.join(channel.FullPath, old[name]["Path"]) for name in CHAIN}
    live_stage_tiles = mosaic_tiles(live["Stage"])
    old_stage_tiles = mosaic_tiles(copies["Stage"])
    print(f"Stage tiles: old {len(old_stage_tiles)}, live {len(live_stage_tiles)}; "
          f"only old {sorted(old_stage_tiles - live_stage_tiles)[:10]}, only live {sorted(live_stage_tiles - old_stage_tiles)[:10]}")
    problems = []
    for name in ("Translated_Prune", "Grid"):
        lost = mosaic_tiles(copies[name]) - live_stage_tiles
        if lost:
            problems.append(f"old {name} places {len(lost)} tiles the re-import did not write: {sorted(lost)[:10]}")
    fail(problems)

    # 3. Report, then restore.
    nodes = {}
    for name in CHAIN:
        nodes[name] = channel.GetChildByAttrib("Transform", "Name", name)
        node = nodes[name]
        state = "missing" if node is None else (
            f"Path={node.attrib.get('Path')} Checksum={node.attrib.get('Checksum')} "
            f"Input={node.attrib.get('InputTransformChecksum')} Locked={node.attrib.get('Locked', '0')}")
        same = "same" if md5(live[name]) == md5(copies[name]) else "differs"
        print(f"{name:17s} node: {state}")
        print(f"{'':17s} file {old[name]['Path']}: live md5 {md5(live[name])}, copy {md5(copies[name])} ({same})")
        print(f"{'':17s} restore to Checksum={old[name].get('Checksum')} Input={old[name].get('InputTransformChecksum')}, Locked=1")
        if node is not None and node.attrib.get("Path") != old[name]["Path"]:
            fail([f"live {name} node names {node.attrib.get('Path')}, the old one {old[name]['Path']}: resolve by hand"])

    if args.dry_run:
        print("dry run: nothing written")
        return

    for name in CHAIN:
        if md5(live[name]) != md5(copies[name]):
            shutil.copyfile(copies[name], live[name])  # not copy2: the restored file must be newer than the idoc
        attribs = dict(old[name])
        attribs.pop("Locked", None)
        node = nodes[name]
        if node is None:
            fields = {k: attribs.pop(k) for k in ("Name", "Type", "Path")}
            _, node = channel.UpdateOrAddChildByAttrib(
                TransformNode.Create(Name=fields["Name"], Type=fields["Type"], Path=fields["Path"], attrib=attribs),
                "Path")
        else:
            node.attrib.clear()
            node.attrib.update(attribs)
            node._AttributesChanged = True
        node.Locked = True
        nodes[name] = node
    channel.ChildrenChanged = True
    channel.Save()

    # 4. Verify from a fresh load.
    vol = VolumeManager.Load(args.root)
    channel = vol.find(f"Block/Section[@Number='{args.section}']/Channel[@Name='{args.channel}']")
    problems = []
    for name in CHAIN:
        node = channel.GetChildByAttrib("Transform", "Name", name)
        if node is None:
            problems.append(f"{name} node missing after save")
            continue
        if md5(node.FullPath) != md5(copies[name]):
            problems.append(f"{name} file differs from its copy after restore")
        if not node.Locked:
            problems.append(f"{name} not locked after save")
        if node.attrib.get("Checksum") != old[name].get("Checksum"):
            problems.append(f"{name} Checksum {node.attrib.get('Checksum')} != old {old[name].get('Checksum')}")
    fail(problems)
    print("restored and locked: " + ", ".join(CHAIN) + ". Next: Assemble, then BuildImagePyramids, for this section.")


if __name__ == "__main__":
    sys.exit(main())
