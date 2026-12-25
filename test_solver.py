"""Portable safety and decision tests, independent of the Windows client."""
from itertools import product
from types import SimpleNamespace
import unittest

from board_search import choose
from replay import cases, verify


def position(faces, tray):
    cards = tuple(SimpleNamespace(face=f, parents=(), blind=False, marked=False)
                  for f in faces)
    return SimpleNamespace(cards=cards, tray=tray)


class SolverTests(unittest.TestCase):
    def test_examples(self):
        rows = dict(cases())
        self.assertEqual(len(rows), 8)
        for name, view in rows.items():
            with self.subTest(name=name):
                verify(view, choose(view))

    def test_gold_finish(self):
        view = dict(cases())["gold-moving-sheep"]
        plan = choose(view)
        self.assertEqual((plan.mode, len(plan.route)), ("exact-observed", 4))
        self.assertEqual(view.tray, (3,5))

    def test_all_six_slot_patterns(self):
        for counts in product(range(3), repeat=6):
            if sum(counts) != 6:
                continue
            tray = tuple(face for face,n in enumerate(counts,1) for _ in range(n))
            for face in range(1,8):
                action = choose(position([face],tray))
                self.assertEqual(action.index == 0, tray.count(face) == 2)

    def test_wait_on_animations(self):
        for tray in ((1,1,1),(1,1,2,2,3,3,4)):
            self.assertIsNone(choose(position([1,2],tray)).index)

    def test_hidden_third_is_unavailable(self):
        view = position([2,1], (1,1,3,4,5,6))
        view.cards[1].parents = (0,)
        self.assertIsNone(choose(view).index)

    def test_known_triple_over_blind(self):
        view = position([1,1,1,2], ())
        view.cards[-1].blind = True
        self.assertEqual(set(choose(view).route), {0,1,2})


if __name__ == "__main__":
    unittest.main()
