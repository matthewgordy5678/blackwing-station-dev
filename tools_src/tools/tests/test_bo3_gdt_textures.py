from pathlib import Path
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # tools\ (like the other tests)
from bo3_gdt_textures import resolve_colours, resolve_slots, slot_status  # noqa: E402


class BO3Textures(unittest.TestCase):
    def test_uses_declared_image_not_material_or_image_asset_name(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'texture_assets').mkdir()
            tif = root / 'texture_assets' / 'rustic_01_c.tif'
            tif.write_bytes(b'fixture image')
            (root / 'texture_assets' / 'wood.gdt').write_text(r'''
{
"rustic" ( "material.gdf" )
{
 "colorMap" "i_rustic_c"
}
"i_rustic_c" ( "image.gdf" )
{
 "baseImage" "texture_assets\\rustic_01_c.tif"
}
}
''', encoding='utf-8')
            self.assertEqual(resolve_colours(root, ['rustic', 'missing']), {'rustic': str(tif.resolve())})

    def test_ambiguous_material_does_not_guess(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'texture_assets').mkdir()
            (root / 'source_data').mkdir()
            (root / 'texture_assets' / 'brick.tif').write_bytes(b'fixture image')
            (root / 'texture_assets' / 'brick.gdt').write_text('''
"brick" ( "material.gdf" )
{
 "colorMap" "brick_c"
}
"brick_c" ( "image.gdf" )
{
 "baseImage" "texture_assets/brick.tif"
}
''', encoding='utf-8')
            (root / 'source_data' / 'override.gdt').write_text('''
"brick" ( "material.gdf" )
{
 "colorMap" "other_c"
}
''', encoding='utf-8')
            self.assertEqual(resolve_colours(root, ['brick']), {})

    def test_verified_normal_specular_gloss_alpha_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'texture_assets').mkdir()
            channels = {'colorMap': 'colour', 'normalMap': 'normal', 'specularMap': 'specular',
                        'glossMap': 'gloss', 'alphaMap': 'alpha'}
            lines = ['{', '"mat" ( "material.gdf" )', '{']
            for field, image in channels.items():
                lines.append(' "%s" "i_mat_%s"' % (field, image))
            lines.append('}')
            for _field, image in channels.items():
                lines.extend(['"i_mat_%s" ( "image.gdf" )' % image, '{',
                              ' "baseImage" "texture_assets/%s.png"' % image, '}'])
                (root / 'texture_assets' / (image + '.png')).write_bytes(b'fixture image')
            (root / 'source_data').mkdir()
            (root / 'source_data' / 'mat.gdt').write_text('\n'.join(lines), encoding='utf-8')
            slots, report = resolve_slots(root, ['mat'])
            self.assertEqual(set(slots['mat']), {'colour', 'normal', 'specular', 'gloss', 'alpha'})
            self.assertEqual(report['slot_status']['normal'], 'confirmed')
            self.assertEqual(report['slot_status']['specular'], 'confirmed')
            self.assertEqual(report['slot_status']['gloss'], 'confirmed')
            self.assertEqual(report['slot_status']['alpha'], 'confirmed')
            self.assertEqual(report['slot_status']['roughness'], 'unverified')

    def test_unverified_roughness_is_not_guessed(self):
        self.assertEqual(slot_status({'roughness': []})['roughness'], 'unverified')
