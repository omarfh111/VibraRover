"""Pure-Python checks for the editable Webots course planner."""
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "simulation/controllers/vibrarover"))

from mapped_navigation import (Hazard, MappedNavigator, NARROW_CLEARANCE,
                               NARROW_GRID, NARROW_TRACK_CLEARANCE, find_path, segment_clear)

BLOCK = Hazard("OBSTACLE", -.76, 0, .10, .36)
UPPER = Hazard("OBSTACLE", -1.22, .55, .10,.36,math.pi/2)
LOWER = Hazard("OBSTACLE", -1.22,-.55, .10,.36,math.pi/2)
PIT = Hazard("TROU", 1.70, 0, .19)


class MappedNavigationTests(unittest.TestCase):
    def test_chooses_other_side_of_a_rotated_box(self):
        start, goal = (-1.2, 0), (-.37, 0)
        for extra, pass_sign in [(UPPER, -1), (LOWER, 1)]:
            hazards = (BLOCK, extra, PIT)
            route = find_path(start,goal,hazards)
            self.assertTrue(route)
            significant = max(route,key=lambda p: abs(p[1]))
            self.assertGreater(pass_sign*significant[1], .48)
            self.assertLess(abs(significant[1]), .66)
            self.assertTrue(all(segment_clear(a,b,hazards) for a,b in zip([start]+route,route)))

    def test_six_block_chicane_keeps_detouring_past_the_first_block(self):
        cluster = (
            Hazard("OBSTACLE",-1.37,0,.10,.36),
            Hazard("OBSTACLE",-1.12,.99,.10,.36),
            Hazard("OBSTACLE",-1.10,-1.04,.10,.36),
            BLOCK,
            Hazard("OBSTACLE",-.25,.64,.10,.36),
            Hazard("OBSTACLE",-.22,-.48,.10,.36),
            PIT,
        )
        start, target = (-1.765,0),(.15,0)
        self.assertIsNone(find_path(start,target,cluster))
        route = find_path(start,target,cluster,NARROW_CLEARANCE,NARROW_GRID,NARROW_TRACK_CLEARANCE)
        self.assertIsNotNone(route)
        self.assertTrue(all(segment_clear(a,b,cluster,NARROW_CLEARANCE)
                            for a,b in zip([start]+route,route)))
        nav = MappedNavigator()
        nav.update_layout(cluster)
        decision = nav.update("lisse",(-1.794,0,0),.22,(.075,.075),.95)
        self.assertEqual(decision.phase,"decale")
        self.assertTrue(nav.narrow)
        self.assertGreater(nav.target[0], 0.1)

    def test_full_width_barrier_generates_no_route(self):
        barrier = Hazard("OBSTACLE", -.76, 0, .12, 1.14)
        self.assertIsNone(find_path((-1.20,0),(-.35,0),(barrier,)))
        nav = MappedNavigator()
        nav.update_layout((barrier,))
        decision = nav.update("lisse", (-1.20,0,0), .21,(.075,.075),0.0)
        self.assertEqual(decision.phase,"bloque")
        self.assertEqual((decision.left,decision.right),(0.0,0.0))

    def test_board_edge_no_echo_is_not_a_new_hole(self):
        nav=MappedNavigator()
        nav.update_layout((BLOCK,PIT))
        decision=nav.update("lisse",(0,-1.04,-math.pi/2),.8,(.350,.35),0.0)
        self.assertEqual(decision.detected,"BORD DE PISTE")
        self.assertEqual(nav.learned,[])
        self.assertEqual((decision.left,decision.right),(0.0,0.0))

    def test_missing_ground_inside_board_is_not_a_confirmed_hole(self):
        nav=MappedNavigator()
        nav.detect_readings(0,0,0,.8,(.350,.35))
        self.assertEqual(nav.detected,"SOL NON MESURE")
        self.assertTrue(nav.learned)
        self.assertTrue(all(h.kind == "SOL NON MESURE" for h in nav.learned))

    def test_layout_edit_discards_stale_waypoints(self):
        nav=MappedNavigator()
        nav.update_layout((BLOCK,PIT))
        nav.update("lisse",(-1.18,0,0),.22,(.075,.075),0.0)
        self.assertTrue(nav.path)
        nav.update_layout((BLOCK,UPPER,PIT))
        self.assertFalse(nav.path)
        self.assertIsNone(nav.target)

    def test_known_pit_reading_does_not_grow_a_fake_obstacle(self):
        nav=MappedNavigator()
        nav.update_layout((BLOCK,PIT))
        nav.detect_readings(1.31,0,0,.8,(.326,.326))
        self.assertEqual(nav.detected,"TROU")
        self.assertEqual(nav.learned,[])


if __name__=="__main__":
    unittest.main()
