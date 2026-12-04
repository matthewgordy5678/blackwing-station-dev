import unittest
from tools.world_selector import project,catalog,DEFAULT
class WorldTests(unittest.TestCase):
    def test_center(self):self.assertEqual(project(0,0,0),(0,0,1))
    def test_back(self):self.assertLess(project(0,180,0)[2],0)
    def test_rotation(self):self.assertAlmostEqual(project(0,90,90)[0],0)
    def test_catalog(self):self.assertFalse(catalog(DEFAULT)['runtime_launch_supported'])
    def test_duplicate(self):
        with self.assertRaises(ValueError):catalog([DEFAULT[0],DEFAULT[0]])
    def test_latitude(self):
        with self.assertRaises(ValueError):catalog([dict(DEFAULT[0],lat=100)])
    def test_search(self):
        from tools.world_selector import filter_maps
        self.assertEqual([r['id'] for r in filter_maps(DEFAULT,'BO2 World','KINO')],['kino'])
    def test_classic_all(self):
        from tools.world_selector import filter_maps
        self.assertTrue(all(r['world']=='Earth' for r in filter_maps(DEFAULT,'BO1 Classic')))
    def test_galaxy(self):
        from tools.world_selector import filter_maps
        self.assertTrue(all(r['world']=='Galaxy' for r in filter_maps(DEFAULT,'Blackwing Galaxy')))
    def test_stars(self):
        from tools.world_selector import stars
        self.assertEqual(stars(),stars())
    def test_installed_catalog_merge(self):
        from tools.world_selector import merge_installed
        rows=merge_installed(DEFAULT,[{'key':'imp_mustafar_m_lf_v2','title':'Mustafar','bo7map':'sat_mantis'}])
        self.assertEqual(len(rows),1)
        self.assertTrue(rows[0]['installed'])
        self.assertEqual(rows[0]['world'],'Galaxy')
        self.assertEqual(rows[0]['lat'],15)
    def test_installed_maps_never_stack(self):
        from tools.world_selector import merge_installed
        keys=['imp_blackwing_ashes_v2','imp_mustafar_m_lf_v2','imp_harvest_lf_v2','imp_naboo_temple_v2','imp_tantive_lf_v2',
              'imp_giant_fb_lf','imp_giant_kowa_v2','imp_giant_farm','imp_harvest_castle','imp_kino_lf_v2','imp_unknown_a','imp_unknown_b']
        rows=merge_installed(DEFAULT,[{'key':k} for k in keys])
        spots=[(r['lat'],r['lon']) for r in rows]
        self.assertEqual(len(set(spots)),len(keys))
        self.assertEqual(spots[0],(-25,-40))
        self.assertEqual(spots[9],(52.5,13.4))
        catalog(rows)   # every row stays inside the valid latitude / longitude range
    def test_shortest_rotation(self):
        from tools.world_selector import angle_delta
        self.assertEqual(angle_delta(350,10),20)
        self.assertEqual(angle_delta(10,350),-20)
    def test_land(self):
        from tools.world_selector import land_at
        self.assertTrue(land_at(45,10))
        self.assertFalse(land_at(0,-140))
    def test_surface(self):
        from tools.world_selector import surface_color
        self.assertRegex(surface_color(0,0,0),r'^#[0-9a-f]{6}$')
        self.assertNotEqual(surface_color(0,0,0),surface_color(0,0,-140))
    def test_custom_merge_preserves_catalog_and_avoids_stock_id_collision(self):
        from tools.world_selector import merge_custom_maps
        custom=[dict(id='kino',name='Imported Kino',lat=0,lon=0,world='Earth',imported=True)]
        rows=merge_custom_maps(DEFAULT,custom)
        self.assertEqual(len(rows),len(DEFAULT)+1)
        self.assertEqual(rows[1]['name'],'Kino der Toten')
        self.assertEqual(rows[-1]['id'],'custom_kino')
    def test_imported_entries_are_not_playable_by_default(self):
        from tools.world_selector import merge_custom_maps
        rows=merge_custom_maps(DEFAULT,[dict(id='custom_station',name='Blackwing Station',world='Galaxy')])
        station=next(r for r in rows if r['id']=='custom_station')
        self.assertTrue(station['selectable'])
        self.assertFalse(station['playable'])
        self.assertFalse(station['native_loading_verified'])
