"""Local screenshot and search regressions. No capture or click required."""
from dataclasses import replace
import unittest
import sys
if sys.platform != 'win32':
    raise unittest.SkipTest('Windows capture integration tests')
from PIL import Image

import autoplay as game
from board_search import Search, choose
from experiments.public_rollout.screen_vision import Card, Observation


def load_frame(name):
    if not (game.DATA / (name + '.png')).is_file():
        raise unittest.SkipTest('Local screenshot required: ' + name)
    with Image.open(game.DATA / (name + '.png')) as image:
        return image.convert('RGB')


class Regressions(unittest.TestCase):
    def test_gold_occlusion(self):
        player = game.AutoPlayer()
        for name,tray in [('gold-moving-sheep',(3,5)),('gold-midgame',(11,11))]:
            view,matrix,frame,_ = player.analyze(load_frame(name))
            self.assertEqual(player.theme,'gold')
            self.assertEqual(view.tray,tray)
            self.assertEqual(frame.info['occupied'],len(tray))
            if name == 'gold-moving-sheep':
                plan = choose(view)
                self.assertEqual(plan.mode,'exact-observed')
                self.assertEqual(len(plan.route),4)
                self.assertEqual(sorted(c.face for c in game._tops(view)),[3,3,5,5])

    def test_visible_first(self):
        view = Observation((Card(10,10,1),Card(50,10,1),Card(90,10,1),
                            Card(10,60,2,blind=True),Card(30,10,3,(1,))),())
        plan = choose(view)
        self.assertEqual((plan.mode,plan.index,plan.clear_in),('visible-clear',1,3))
        pair = choose(replace(view,tray=(1,1,4,5,6,7)))
        self.assertEqual(pair.clear_in,1)
        self.assertEqual(view.cards[pair.index].face,1)
        tight = choose(replace(view,tray=(2,4,5,6,7)))
        self.assertNotEqual(tight.mode,'visible-clear')

    def test_ice(self):
        player = game.AutoPlayer()
        for name,tray,face in (('ice-reference',(11,14,14,15,8),14),
                               ('ice-bucket',(8,11,11,10),11)):
            view,*_ = player.analyze(load_frame(name))
            self.assertEqual(player.theme,'ice')
            self.assertEqual(view.tray,tray)
            self.assertEqual(view.cards[choose(view).index].face,face)
            if name == 'ice-reference':
                self.assertEqual(sum(c.blind for c in view.cards),2)

    def test_move_out_offer(self):
        image = load_frame('free-move-offer')
        page, _ = game.navigation(image,game.DATA,game.popup_state(image),game.looks_like_board(image))
        self.assertEqual(page,'free-move')
        # A changed diamond selector must invalidate the video shortcut.
        altered = image.copy()
        altered.paste((255,255,255),(180,643,202,664))
        page, _ = game.navigation(altered,game.DATA,game.popup_state(altered),game.looks_like_board(altered))
        self.assertNotEqual(page,'free-move')

    def test_cookie(self):
        image = load_frame('cookie-reference')
        player = game.AutoPlayer()
        view, matrix, *_ = player.analyze(image)
        self.assertEqual(player.theme, 'cookie')
        self.assertEqual(view.tray, (1, 1, 10))
        tops = game._tops(view)
        self.assertEqual(len(tops), 13)
        self.assertEqual(sum(c.reserve for c in tops), 3)
        self.assertTrue(any(c.blind and c.face == 12 for c in tops))
        for c in tops:
            x, y = game.canvas_to_client(matrix, c.x, c.y)
            self.assertFalse(285 < x < 312 and 570 < y < 596)

    def test_navigation(self):
        for name, expected in (('cookie-ad-won','reward-ad'),('dialog2','rank'),
                               ('cookie-revive','revive'), ('cookie-reference',None)):
            image = load_frame(name)
            page, _ = game.navigation(image, game.DATA, game.popup_state(image),
                                      game.looks_like_board(image))
            self.assertEqual(page, expected, name)

    def test_seventh(self):
        view, _, frame, _ = game.AutoPlayer().analyze(load_frame('check_1040'))
        self.assertEqual(len(view.tray), 6)
        action = choose(view)
        card = view.cards[action.index]
        self.assertEqual(view.tray.count(card.face), 2)
        self.assertTrue(game.verify_seventh(frame,view,card))
        wrong = next(c for c in game._tops(view) if view.tray.count(c.face) != 2)
        fake = replace(wrong, face=card.face)
        self.assertIsNone(game.verify_seventh(frame,replace(view,cards=(fake,)),fake))
        self.assertIsNone(choose(replace(view,cards=(wrong,))).index)

    def test_exact(self):
        view = Observation((Card(0,0,1), Card(1,0,2,(0,)), Card(2,0,2,(1,))), (1,1,2))
        plan = choose(view)
        self.assertEqual(plan.mode, 'exact-observed')
        search = Search(view)
        state = (0,search.ready,search.tray)
        for index in plan.route:
            self.assertIn(index,search.legal(state[1],state[2]))
            state = search.advance(*state,index)
        self.assertEqual(state,(search.full,0,()))


if __name__ == '__main__':
    unittest.main()
