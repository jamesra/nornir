"""find_missing_tiles: names the tiles a level lacks and finds them in an earlier import, only when the basis matches."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import find_missing_tiles as fmt  # noqa: E402
from nornir_imageregistration import noise_crush  # noqa: E402
from nornir_imageregistration.files import mosaicfile  # noqa: E402

PARAMS = noise_crush.CrushParams(k=2.5, step=7, sigma=2.8, offset=3, bits=6, source_dtype='uint16')


def _channel(root, section, filter_name, tiles, params, gains, mosaic_tiles=None):
    channel = root / 'TEM' / section / 'TEM'
    level = channel / filter_name / 'TilePyramid' / '001'
    level.mkdir(parents=True)
    for name in tiles:
        (level / name).write_bytes(b'png')
    attrs = ''.join(f' {k}="{v}"' for k, v in params.to_attributes().items())
    (channel / 'VolumeData.xml').write_text(
        f'<Channel><Filter Name="{filter_name}"{attrs} GainsChecksum="{gains}"/></Channel>')
    if mosaic_tiles:
        entries = {n: (float(i * 10), 0.0) for i, n in enumerate(mosaic_tiles)}
        mosaicfile.MosaicFile.Write(str(channel / 'Grid.mosaic'), Entries=entries, Flip=False, ImageSize=(10, 10),
                                    Downsample=1)
    return channel


def test_a_missing_tile_is_found_only_in_an_import_with_the_same_quantization_and_gains(tmp_path):
    names = ['001.png', '002.png', '003.png']
    mine = _channel(tmp_path / 'v', '0441', 'Quantized', names[:2], PARAMS, 'g1', names)
    _channel(tmp_path / 'same', '0441', 'Quantized', names, PARAMS, 'g1')
    _channel(tmp_path / 'gains', '0441', 'Quantized', names, PARAMS, 'g2')
    rows = fmt.find(str(mine), 'Quantized', [str(mine / 'Grid.mosaic')], [str(tmp_path / 'same'), str(tmp_path / 'gains')])
    by_root = {('same' if '/same/' in r[1] else 'gains'): r for r in rows}
    assert by_root['same'][0] == '003.png' and by_root['same'][3] is True
    assert by_root['gains'][3] is False and by_root['gains'][4] == 'other tile gains'


def test_nothing_is_wanted_when_the_level_holds_every_mosaic_tile(tmp_path):
    names = ['001.png', '002.png']
    mine = _channel(tmp_path / 'v', '0001', 'Quantized', names, PARAMS, 'g1', names)
    assert fmt.wanted_tiles([str(mine / 'Grid.mosaic')], str(mine / 'Quantized' / 'TilePyramid' / '001')) == []
    assert fmt.main([str(mine), 'Quantized', '--mosaic', str(mine / 'Grid.mosaic'), '--search', str(tmp_path)]) == 0
