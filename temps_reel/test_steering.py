import unittest
from types import SimpleNamespace
import numpy as np
from decision import Decision, Supervisor
from modeles_uno import UnoModels
from steering import (Planner, LEFT, RIGHT, FORWARD, STOP, UNKNOWN, CLEAR,
                      clearance, lane_intervals, turn_fraction, visibility)


def item(x, w=100, bottom=270, kind="hole", height=80):
    return SimpleNamespace(bbox=(x, bottom-height, w, height), kind=kind)


class SteeringTests(unittest.TestCase):
    def setUp(self):
        self.p = Planner()
        self.t = 0.
        self.go = Decision(155, "AVANCE", "test")

    def drive(self, *items, count=1, base=None, visible=(True, True, True), emergency=False):
        for _ in range(count):
            self.t += .1
            m = self.p.decide(base or self.go, self.t, self.t, items, (360, 640), visible, emergency)
        if m.action == STOP:
            self.assertEqual((m.left, m.right), (0, 0))
        return m

    def test_reversal_requires_new_evidence(self):
        self.assertEqual(self.drive(item(50), count=3).action, RIGHT)
        self.assertEqual(self.drive(item(460)).action, STOP)
        for _ in range(5):
            self.assertEqual(self.drive(item(60)).action, STOP)
            self.assertEqual(self.drive(item(510)).action, STOP)
        self.assertEqual(self.drive(item(500), count=3).action, LEFT)
        self.assertEqual(self.drive(count=4).action, STOP)
        self.assertEqual(self.drive().action, STOP)
        self.assertEqual(self.drive(count=7).action, FORWARD)

    def test_central_hazard_dropout_requires_operator_after_fresh_clear_frames(self):
        for kind in ("hole", "obstacle", "unknown"):
            self.p = Planner()
            self.assertEqual(self.drive(count=5).action, FORWARD)
            self.assertEqual(self.drive(item(215, 190, 240, kind)).action, STOP)
            self.assertTrue(self.p.locked)
            self.p.reset()
            for _ in range(20):
                self.assertEqual(self.drive().action, STOP)
            self.drive(item(230, 105, 210, kind))
            self.assertFalse(self.p.confirm(self.t))
            self.drive(count=5)
            self.assertTrue(self.p.confirm(self.t))
            self.assertEqual(self.drive(count=5).action, FORWARD)

    def test_intermittent_side_hazards_restart_clear_interval(self):
        for _ in range(3):
            self.assertEqual(self.drive(item(20), count=3).action, RIGHT)
            for _ in range(9):
                self.assertEqual(self.drive().action, STOP)
        self.p.reset()
        self.assertEqual(self.drive(count=6).action, STOP)
        self.assertEqual(self.drive(count=6).action, FORWARD)

    def test_blocked_unknown_and_swept_width(self):
        self.assertEqual(self.drive(item(10),item(520),count=6).action, STOP)
        self.assertEqual(self.drive(item(70),visible=(True,True,False),count=5).action, STOP)
        self.assertEqual(self.drive(visible=(False,True,False),count=5).action, STOP)
        self.assertEqual(self.drive(item(500,kind="unknown"),item(20),count=5).action, STOP)
        self.assertEqual(self.drive(item(150,250,350,"obstacle"),count=5).action, STOP)
        self.assertEqual(self.drive(item(250,120,340),count=5).action, STOP)
        self.assertEqual(self.drive(item(20,120,360,height=6),count=5).action, STOP)

    def test_clearance_is_invariant_to_padding_and_resolution(self):
        for span, height in [(320, 240), (640, 360), (1000, 600)]:
            for left, right in [(0, 0), (span//3, span//10), (0, span//4)]:
                for mirror in (False, True):
                    w = round(.55*span)
                    x = left + (span-w if mirror else 0)
                    obj = item(x, w, height, "obstacle", height)
                    p = Planner()
                    for tick in range(1, 5):
                        m = p.decide(self.go, tick*.1, tick*.1, [obj],
                                     (height, span+left+right), (True,)*3, margins=(left, right))
                    self.assertEqual(m.action, LEFT if mirror else RIGHT)

    def test_swept_width_grows_with_proximity_and_chassis_width(self):
        self.assertLess(turn_fraction(.5), turn_fraction(1.))
        self.assertLess(turn_fraction(1.), turn_fraction(1., rover_width=260))
        for bottom, expected in ((180, RIGHT), (360, STOP)):
            self.p = Planner()
            self.assertEqual(self.drive(item(0, 400, bottom, "obstacle"), count=4).action, expected)

    def test_visible_lane_outline_matches_turn_boundary(self):
        for margin in ((50, 90), (0, 0)):
            shape = (360, 640)
            obj = item(20, 200, 340, "obstacle")
            (_, _), (start, end) = lane_intervals(shape, margin, [obj])
            self.assertEqual(end, shape[1]-margin[1])
            for extra in (-1, 0, 1):
                box = item(20, start-20+extra, 340, "obstacle")
                lanes = clearance([box], shape, (True,)*3, margin)[0]
                self.assertEqual(lanes[1] == CLEAR, extra <= 0)

    def test_insufficient_ground_and_near_hole_still_stop_with_padding(self):
        for margins, obj in [((240, 100), item(245)),
                             ((160, 0), item(360, 65, 359)),
                             ((0, 100), item(85, 360, 360, "obstacle"))]:
            p = Planner()
            for i in range(1, 10):
                m = p.decide(self.go, i*.1, i*.1, [obj], (360, 640), (True,)*3, margins=margins)
                self.assertEqual((m.action, m.left, m.right), (STOP, 0, 0))

    def test_edge_survives_loss_reset_and_duplicate_images(self):
        self.assertEqual(self.drive(item(465,120,360),count=4).action, LEFT)
        self.p.reset()
        self.assertTrue(self.p.locked)
        self.assertEqual(self.drive(count=4).action, STOP)
        self.t -= .1
        self.assertEqual(self.drive().action, STOP)
        self.assertFalse(self.p.confirm(self.t))
        self.assertEqual(self.drive(count=10).action, STOP)
        self.assertFalse(self.p.confirm(self.t+1))
        self.assertTrue(self.p.confirm(self.t))
        self.assertEqual(self.drive(count=5).action, FORWARD)

    def test_emergency_beats_even_cached_motion(self):
        for x in (30, 480):
            for front, ground, imu in [(190,75,True),(None,75,True),(650,None,True),
                                       (650,150,True),(650,75,False),(650,115,True)]:
                s = Supervisor(UnoModels())
                for _ in range(5):
                    s.sample_ranges(650,75)
                s.sample_ranges(front,ground)
                veto = s.decide("LISSE",imu,set(),0)
                self.assertEqual(veto.pwm,0)
                self.assertNotEqual(self.drive(item(x), count=3).action, STOP)
                self.t -= .1
                self.assertEqual(self.drive(item(x),base=veto).reason,veto.reason)
                self.assertEqual(self.p.motion.action, STOP)
        self.assertEqual(self.drive(item(520),count=3).action,LEFT)
        self.assertEqual(self.drive(item(520),emergency=True).action,STOP)
        self.assertEqual(self.drive(item(520)).action,STOP)

    def test_old_frames_and_blind_side(self):
        self.drive(item(20),count=3)
        self.assertEqual(self.p.decide(self.go,self.t,self.t+.51,[],(360,640),(True,)*3).action,STOP)
        frame = np.full((360,640,3),160,np.uint8)
        frame[:,:190] = 0
        result = self.drive(item(490),count=4,visible=visibility(frame))
        self.assertEqual(result.action,STOP)
        self.assertEqual(result.lanes[0],UNKNOWN)

    def test_uniform_exposure_is_not_clearance(self):
        for level in (0, 75, 130, 255):
            frame = np.full((360,640,3),level,np.uint8)
            self.assertEqual(self.drive(count=8,visible=visibility(frame)).action,STOP)
            self.assertEqual(self.p.empty,0)

    def test_nearly_equal_gaps_keep_turn(self):
        self.assertEqual(self.drive(item(277,60),count=3).action,RIGHT)
        self.assertEqual(self.drive(item(310,60)).action,RIGHT)

    def test_weak_boxes_must_match_across_distinct_frames(self):
        def weak(x):
            obj = item(x, 65, kind="obstacle")
            obj.score = .32
            return obj
        for x in [10, 180]*4:
            self.assertEqual(self.drive(weak(x)).action, STOP)
        self.assertEqual(self.drive(weak(184)).action, STOP)
        self.assertEqual(self.drive(weak(186)).action, RIGHT)
        self.assertEqual(self.drive(weak(10)).action, STOP)
        self.assertEqual(self.drive(weak(500), count=3).action, LEFT)
        self.assertEqual(self.drive(weak(500), emergency=True).action, STOP)

    def test_lost_opening_does_not_immediately_free_a_turn_lane(self):
        for kind in ("hole", "obstacle"):
            self.p = Planner()
            other = item(10, kind="obstacle")
            hazard = item(480, kind=kind)
            self.assertEqual(self.drive(other, hazard, count=4).action, STOP)
            for _ in range(2):
                motion = self.drive(other)
                self.assertEqual((motion.action, motion.lanes[1]), (STOP, UNKNOWN))
                self.t -= .1
                self.assertEqual(self.drive(other), motion)
            self.assertEqual(self.drive(other).action, RIGHT)
            self.assertEqual(self.drive(other, hazard).action, STOP)

    def test_single_uncertain_fragment_never_authorizes_a_turn(self):
        self.assertEqual(self.drive(item(510, kind="unknown"), count=8).action, STOP)

    def test_clipping_preserves_track_but_never_overrides_lost_visibility(self):
        for x, expected, blind in ((0, RIGHT, (True, True, False)), (360, LEFT, (False, True, True))):
            self.p = Planner()
            rim = item(x, 280, kind="rim")
            hole = item(x+10, 260)
            self.assertEqual(self.drive(hole).action, STOP)
            self.assertEqual(self.drive(rim).action, STOP)
            self.t -= .1  # repeated display of the same observation
            self.assertEqual(self.drive(rim).action, STOP)
            self.assertEqual(self.drive(hole).action, expected)
            self.assertEqual(self.drive(rim).action, expected)
            self.assertEqual(self.drive(rim, visible=blind).action, STOP)
            self.assertEqual(self.drive(rim, visible=(True, False, True), count=4).action, STOP)
            self.assertEqual(self.drive(count=16).action, STOP)

    def test_lost_central_opening_stays_unknown_until_confirmed(self):
        self.drive(item(165, 300), count=3)
        for _ in range(10):
            motion = self.drive()
            self.assertEqual(motion.lanes, (UNKNOWN, UNKNOWN))
            self.assertEqual(motion.action, STOP)
        self.assertTrue(self.p.confirm(self.t))
        self.assertEqual(self.drive(count=5).action, FORWARD)

    def test_teleporting_openings_do_not_build_turn_confidence(self):
        for x in (10, 145)*5:
            self.assertEqual(self.drive(item(x, 80)).action, STOP)
        self.assertEqual(self.drive(item(148, 80), count=3).action, RIGHT)
