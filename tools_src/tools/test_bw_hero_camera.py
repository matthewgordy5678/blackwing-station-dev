"""the camera step of bw_operator_scripts.heroes(): only a change of the switch bw_hero_cam moves the camera; the player's own view stays. Text and a small model of it: no compiler, no game."""
import os, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bw_operator_scripts as S
LIVE = 'C:/BO7 Kronos/cod25/kronos/mods/blackwing_menu/scripts/zm_bwb_core.gsc'


class Player:
    """runs the lines of bwh_cam() as they stand in CAM_NEW, and the two blocks after them"""
    def __init__(self):
        self.view, self.act, self.calls = 0, None, 0

    def hero_on(self, mode):                       # every round, respawn and new body comes through here
        want = 1 if mode == 1 else 0
        if self.act is None:
            self.act = 0
        if self.act == want:
            return
        self.act = want; self.view = want; self.calls += 1


class Camera(unittest.TestCase):
    def test_the_view_of_the_player_stays(self):
        for mode in (0, 1, 2):
            p = Player(); p.hero_on(mode); self.assertEqual(p.view, int(mode == 1))
            for own in (1, 0, 1):                  # the pause menu
                p.view = own; n = p.calls
                for _ in range(5):
                    p.hero_on(mode)
                self.assertEqual((p.view, p.calls), (own, n))

    def test_the_switch_still_works(self):
        p = Player(); seen = []
        for mode in (2, 1, 1, 0, 1, 2):
            p.hero_on(mode); seen.append(p.view)
        self.assertEqual(seen, [0, 1, 1, 0, 1, 0])

    def test_the_text(self):
        for t in (S.CAM_NEW, S.WATCH_NEW, S.BACK_NEW):
            self.assertNotIn('bw_rg_off', t); self.assertEqual(t.count('{'), t.count('}') + (t == S.WATCH_NEW))
        self.assertLess(S.CAM_NEW.index('bwh_cam_act == self.bwh_cam_want'), S.CAM_NEW.index('bwh_cam_act = self.bwh_cam_want'))

    @unittest.skipUnless(os.path.isfile(LIVE), 'no game here')
    def test_the_script_in_the_game(self):
        with open(LIVE, encoding='utf-8') as f:
            old = f.read()
        new = S.heroes(old); self.assertEqual(S.heroes(new), new)
        for t in (S.CAM_NEW, S.BACK_NEW):
            self.assertEqual(new.count(t), 1)
        self.assertNotIn(S.WATCH_MID, new); self.assertEqual(new.count('{') - old.count('{'), new.count('}') - old.count('}'))


if __name__ == '__main__':
    unittest.main()
