from pathlib import Path
import tempfile
import unittest

from bo3_gdt_textures import resolve_colours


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
