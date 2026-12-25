"""Offline tests for the release-only controls. Do not connect to a window."""
import sys
import unittest
from unittest.mock import patch
from types import SimpleNamespace

if sys.platform != 'win32':
    raise unittest.SkipTest("Windows controller required")

import autoplay as game


class Guards(unittest.TestCase):
    def test_no_page_or_item_in_single_attempt(self):
        player = game.AutoPlayer(live=True, single_attempt=True)
        with patch.object(game, 'click') as click, patch.object(game, 'navigation') as nav:
            self.assertFalse(player.handle_page(None, None, 'dialog', False))
            self.assertFalse(player._item(None, None, (1,2,3,4,5,6), 'no-safe-pick'))
            nav.assert_not_called()
            click.assert_not_called()

    def test_unknown_offer(self):
        player = game.AutoPlayer(live=True)
        player.pending_item = 'move_out'
        with patch.object(game, 'navigation', return_value=(None,None)):
            self.assertFalse(player.handle_page(None,None,'item_dialog',False))
            self.assertEqual(player.pending_item, 'move_out')

    def test_repeated_dead_end_cannot_trigger_overflow(self):
        for mode in ('no-safe-pick', 'speculative'):
            player = game.AutoPlayer(live=True, single_attempt=True)
            tile = SimpleNamespace(x=10,y=10,face=2,parents=())
            view = SimpleNamespace(tray=(1,2,3,4,5,6), cards=(tile,))
            decision = SimpleNamespace(mode=mode, route=(), clear_in=None, index=None)
            player.analyze = lambda img: (view,None,None,SimpleNamespace(refs=[]))
            player.recommend = lambda *args: (decision,'ordinary')
            with patch.object(game, 'log'), patch.object(game,'revival_pick') as pick:
                for _ in range(3):
                    self.assertFalse(player.play(None,None))
                pick.assert_not_called()
                self.assertFalse(player.revive_requested)
