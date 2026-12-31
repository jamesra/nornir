"""Find tiles a section's level 001 lacks in earlier imports of the same section (read-only).

usage: find_missing_tiles.py <CHANNEL_DIR> <FILTER> --mosaic MOSAIC [MOSAIC ...] --search VOLUME_ROOT [VOLUME_ROOT ...]

CHANNEL_DIR is the section's channel folder (<volume>/TEM/<0000>/TEM). The tiles wanted are the ones MOSAIC files name
that FILTER's TilePyramid/001 folder does not hold (a short import leaves them out, and the transforms built before it
still name them). Each VOLUME_ROOT is searched at <root>/TEM/<same section>/TEM/*/TilePyramid/001 for a file of that
name. A hit prints its path, size, time, and whether its filter's quantization (version, step, offset, bits) and gains
checksum equal FILTER's: only a hit that matches both can stand in for the missing tile; a tile with other gains or
steps would make the section mixed. Nothing is copied, installed or changed (James, 2026-12-31: warn, and attempt to
locate the tiles in earlier imports). Needs the nornir venv (noise_crush)."""
import argparse
import glob
import os
import sys
import xml.etree.ElementTree as ET

from nornir_imageregistration import noise_crush
from nornir_imageregistration.files import mosaicfile

GAINS_CHECKSUM_ATTRIB = 'GainsChecksum'  # nornir_buildmanager.importers.shared.LEGACY_GAINS_CHECKSUM_ATTRIB


def filter_attribs(channel_dir: str, filter_name: str) -> dict[str, str] | None:
    """Attributes of the Filter element named *filter_name* in the channel's VolumeData.xml, or None."""
    xml_path = os.path.join(channel_dir, 'VolumeData.xml')
    if not os.path.isfile(xml_path):
        return None
    for element in ET.parse(xml_path).getroot().iter('Filter'):
        if element.get('Name') == filter_name:
            return dict(element.attrib)
    return None


def same_tile_basis(wanted: dict[str, str] | None, found: dict[str, str] | None) -> tuple[bool, str]:
    """(True, '') when *found*'s tiles were quantized and gain-corrected as *wanted*'s are, else (False, why)."""
    if wanted is None or found is None:
        return False, 'filter record not found'
    wanted_crush = noise_crush.CrushParams.from_attributes(wanted)
    found_crush = noise_crush.CrushParams.from_attributes(found)
    if wanted_crush is None or not wanted_crush.same_quantization(found_crush):
        return False, 'other quantization'
    if wanted.get(GAINS_CHECKSUM_ATTRIB) != found.get(GAINS_CHECKSUM_ATTRIB):
        return False, 'other tile gains'
    return True, ''


def wanted_tiles(mosaics: list[str], level_dir: str) -> list[str]:
    """Tile names the mosaics name that *level_dir* does not hold, sorted."""
    named: set[str] = set()
    for path in mosaics:
        named.update(mosaicfile.MosaicFile.Load(path).ImageToTransformString.keys())
    present = frozenset(os.listdir(level_dir)) if os.path.isdir(level_dir) else frozenset()
    return sorted(named - present)


def find(channel_dir: str, filter_name: str, mosaics: list[str], roots: list[str]) -> list[tuple[str, str, str, bool, str]]:
    """One (tile, path, size and time, usable, why not) row per hit; tiles with no hit are not listed."""
    section = os.path.basename(os.path.dirname(os.path.abspath(channel_dir)))  # <volume>/TEM/<section>/TEM
    own_level = os.path.join(channel_dir, filter_name, 'TilePyramid', '001')
    wanted = filter_attribs(channel_dir, filter_name)
    rows = []
    for name in wanted_tiles(mosaics, own_level):
        for root in roots:
            for hit in sorted(glob.glob(os.path.join(root, 'TEM', section, 'TEM', '*', 'TilePyramid', '001', name))):
                other_channel = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(hit))))
                if os.path.abspath(other_channel) == os.path.abspath(channel_dir):
                    continue
                stat = os.stat(hit)
                filter_dir = os.path.dirname(os.path.dirname(os.path.dirname(hit)))
                ok, why = same_tile_basis(wanted, filter_attribs(other_channel, os.path.basename(filter_dir)))
                rows.append((name, hit, f"{stat.st_size} bytes, mtime {int(stat.st_mtime)}", ok, why))
    return rows


def main(argv: list[str]) -> int:
    """Print the hits; exit 0 when every wanted tile has a usable hit or none is wanted, else 1."""
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('channel_dir')
    parser.add_argument('filter')
    parser.add_argument('--mosaic', nargs='+', required=True)
    parser.add_argument('--search', nargs='+', required=True)
    args = parser.parse_args(argv)
    own_level = os.path.join(args.channel_dir, args.filter, 'TilePyramid', '001')
    wanted = wanted_tiles(args.mosaic, own_level)
    print(f"{len(wanted)} tile(s) named by the mosaics are not in {own_level}")
    rows = find(args.channel_dir, args.filter, args.mosaic, args.search)
    usable = {row[0] for row in rows if row[3]}
    for name, path, info, ok, why in rows:
        print(f"{name}\t{'USABLE' if ok else 'NOT usable (' + why + ')'}\t{path}\t{info}")
    for name in wanted:
        if name not in {row[0] for row in rows}:
            print(f"{name}\tnot found in any searched volume")
    return 0 if all(name in usable for name in wanted) else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
