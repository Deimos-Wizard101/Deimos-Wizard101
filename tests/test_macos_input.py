import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location(
    'macos_input', Path(__file__).resolve().parents[1] / 'wizwalker/_macos.py')
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)


class MacInputTests(unittest.TestCase):
    def setUp(self):
        self.quartz = SimpleNamespace(
            CGPreflightPostEventAccess=Mock(return_value=True),
            CGRequestPostEventAccess=Mock(),
            kCGMouseButtonLeft=0, kCGMouseButtonCenter=2, kCGMouseButtonRight=1,
            kCGEventLeftMouseDown=1, kCGEventLeftMouseUp=2,
            kCGEventRightMouseDown=3, kCGEventRightMouseUp=4,
            kCGEventOtherMouseDown=25, kCGEventOtherMouseUp=26,
            kCGEventMouseMoved=5,
        )
        backend._post_access_requested = False
        self.addCleanup(patch.stopall)
        patch.dict('sys.modules', Quartz=self.quartz).start()

    def test_click_targets_owner_and_refreshes_geometry(self):
        window = {'kCGWindowOwnerPID': 456, 'kCGWindowBounds': {'X': 100, 'Y': 200}}
        with (patch.object(backend, '_find_game_window', return_value=window),
              patch.object(backend, '_ensure_game_key') as activate,
              patch.object(backend, '_mouse_event') as post,
              patch('time.sleep')):
            backend.synthetic_click(123, 10, 20)
            self.assertEqual([c.args for c in post.call_args_list], [
                (456, (110, 220), 5, 0), (456, (110, 220), 1, 0),
                (456, (110, 220), 2, 0)])
            activate.assert_called_once_with(456)
            window['kCGWindowBounds']['X'] = 300
            backend.synthetic_move(123, 10, 20)
            self.assertEqual(post.call_args.args, (456, (310, 220), 5, 0))

    def test_denial_raises_and_later_grant_is_rechecked(self):
        self.quartz.CGPreflightPostEventAccess.return_value = False
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, 'Accessibility'):
                backend.synthetic_click(123, 10, 20)
        self.quartz.CGRequestPostEventAccess.assert_called_once()
        self.quartz.CGPreflightPostEventAccess.return_value = True
        backend._ensure_post_access()

    def test_release_when_hold_is_interrupted(self):
        with (patch.object(backend, '_mouse_target', return_value=(456, (10, 20))),
              patch.object(backend, '_ensure_game_key'),
              patch.object(backend, '_mouse_event') as post,
              patch('time.sleep', side_effect=RuntimeError('interrupted'))):
            with self.assertRaisesRegex(RuntimeError, 'interrupted'):
                backend.synthetic_click(123, 10, 20, button=3)
            self.assertEqual(post.call_args.args, (456, (10, 20), 4, 1))

    def test_missing_window_and_null_event_raise(self):
        with patch.object(backend, '_find_game_window', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'Cannot identify'):
                backend.synthetic_move(123, 0, 0)
        with self.assertRaisesRegex(RuntimeError, 'create an input event'):
            backend._post(None, 123)


if __name__ == '__main__':
    unittest.main()
