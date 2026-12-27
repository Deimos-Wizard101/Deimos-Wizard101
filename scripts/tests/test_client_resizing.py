import asyncio
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from src import client_resizing as resizing
from wizwalker import _macos
from wizwalker.extensions.wizsprinter.resolution_hook import ResolutionForcer


@unittest.skipIf(sys.platform == 'win32', 'native Unix manager')
class NativeResizeTests(unittest.IsolatedAsyncioTestCase):
    async def test_queued_tick_cannot_rearm_an_unhooked_client(self):
        self.manager._forcers.clear()
        self.manager._borders.clear()
        await self.manager.teardown_client(100, self.client)
        with patch.object(self.manager, '_ensure_forcer', new=AsyncMock()) as install:
            await self.manager._service_client(self.client, 100)
            await self.manager._apply_target(self.client, 100)
            self.assertFalse(await self.apply())
        install.assert_not_awaited()
        self.assertNotIn(100, self.manager._clients)

    async def test_rehook_accepts_new_client_but_rejects_old_tick(self):
        self.manager._forcers.clear()
        self.manager._borders.clear()
        await self.manager.teardown_client(100, self.client)
        replacement = SimpleNamespace(window_handle=100)
        with patch.object(self.manager, '_apply_target_locked', new=AsyncMock()) as apply:
            await self.manager._service_client(replacement, 100)
            await self.manager._service_client(self.client, 100)
        apply.assert_awaited_once_with(replacement, 100)
        self.assertIs(self.manager._clients[100], replacement)

    async def test_teardown_waits_for_service_and_rejects_queued_work(self):
        entered, finish = asyncio.Event(), asyncio.Event()
        events = []

        async def service(client, hwnd):
            events.append('service')
            entered.set()
            await finish.wait()
            events.append('finished')

        async def teardown(hwnd):
            events.append('teardown')

        with patch.object(self.manager, '_service_client_locked', side_effect=service), \
                patch.object(self.manager, '_teardown_locked', side_effect=teardown):
            active = asyncio.create_task(self.manager._service_client(self.client, 100))
            await entered.wait()
            lock = self.manager._apply_locks[100]
            queued = asyncio.create_task(self.manager._service_client(self.client, 100))
            closing = asyncio.create_task(self.manager.teardown_client(100, self.client))
            await asyncio.sleep(0)
            self.assertFalse(closing.done())
            finish.set()
            await asyncio.wait_for(asyncio.gather(active, queued, closing), 1)
        self.assertEqual(events, ['service', 'finished', 'teardown'])
        self.assertIs(self.manager._apply_locks[100], lock)

    def setUp(self):
        self.manager = resizing.ClientResizingManager()
        self.client = SimpleNamespace(window_handle=100)
        self.forcer = SimpleNamespace(
            _manager_address=AsyncMock(return_value=123),
            force=AsyncMock(return_value=True),
            wait_applied=AsyncMock(return_value=True),
            release=AsyncMock(),
            enable_sizing=AsyncMock(),
            window_info=AsyncMock(return_value=None),
        )
        self.manager._forcers[100] = self.forcer
        self.manager._borders[100] = SimpleNamespace(update_rect=AsyncMock())
        self.rect = (20, 30, 640, 1000)
        self.addCleanup(patch.stopall)
        self.geometry = patch.object(resizing._wm, 'set_window_geometry').start()
        patch.object(resizing._wm, 'window_rect', side_effect=lambda _: self.rect).start()
        patch.object(resizing, 'correct_aspect', new=AsyncMock(return_value=True)).start()

    async def apply(self, **kw):
        return await self.manager.apply_account_window(
            self.client, 100, 20, 30, 640, 1000,
            kw.get('rw', 640), kw.get('rh', 1000), kw.get('locked', True),
        )

    async def test_launch_places_window_and_forces_matching_resolution(self):
        self.assertTrue(await self.apply())
        self.geometry.assert_called_with(100, 20, 30, 640, 1000)
        self.forcer.force.assert_awaited_once_with(640, 1000)
        self.forcer.wait_applied.assert_awaited_once()
        self.assertIn(100, self.manager._applied)

    @patch.object(resizing.sys, 'platform', 'linux')
    async def test_linux_layout_reapplies_sizing_after_each_mode_change(self):
        for expected in (1, 2, 3):
            self.assertTrue(await self.apply())
            self.assertEqual(self.forcer.force.await_count, expected)
            self.assertEqual(self.forcer.wait_applied.await_count, expected)
            self.assertEqual(self.forcer.enable_sizing.await_count, expected)
        self.forcer.release.assert_not_awaited()

    @patch.object(resizing.sys, 'platform', 'linux')
    async def test_linux_manual_resize_reapplies_sizing_after_each_mode_change(self):
        await self.apply()
        for expected, size in enumerate(((1200, 600), (800, 500)), start=2):
            self.rect = (20, 30, *size)
            await self.manager._service_client(self.client, 100)
            await self.manager._service_client(self.client, 100)
            self.forcer.force.assert_awaited_with(size[0], size[1])
            self.assertEqual(self.forcer.enable_sizing.await_count, expected)
        self.assertEqual(self.manager._sizes[100], (800, 500))
        self.forcer.release.assert_not_awaited()

    @patch.object(resizing.sys, 'platform', 'linux')
    async def test_linux_enable_sizing_runs_after_wait_applied_before_final_placement(self):
        events = []

        async def wait():
            events.append('wait_applied')
            return True

        async def enable():
            events.append('enable_sizing')

        async def place(hwnd, target):
            events.append('place_window')
            return self.rect

        self.forcer.wait_applied.side_effect = wait
        self.forcer.enable_sizing.side_effect = enable
        self.manager._targets[100] = (*self.rect, 640, 1000, True, False)
        with patch.object(self.manager, '_place_window', side_effect=place):
            await self.manager._apply_target(self.client, 100)
        self.assertEqual(events, ['place_window', 'wait_applied', 'enable_sizing', 'place_window'])

    async def test_enabled_without_saved_layout_still_arms_resizing(self):
        with patch.object(self.manager, '_resolve_target', return_value=None):
            await self.manager.tick([self.client], True)
        self.forcer.window_info.assert_awaited()
        self.forcer.force.assert_awaited_once_with(640, 1000)
        self.assertIn(100, self.manager._applied)

    async def test_account_resolved_later_replaces_default_layout(self):
        saved = (20, 30, 640, 1000, 320, 500, False, False)
        with patch.object(self.manager, '_resolve_target', return_value=None):
            await self.manager.tick([self.client], True)
        with patch.object(self.manager, '_resolve_target', return_value=saved):
            await self.manager.tick([self.client], True)
        self.forcer.force.assert_awaited_with(320, 500)
        self.assertNotIn(100, self.manager._unconfigured)

    async def test_manual_resize_wins_over_late_account_layout(self):
        with patch.object(self.manager, '_resolve_target', return_value=None):
            await self.manager.tick([self.client], True)
        self.rect = (20, 30, 1200, 600)
        saved = (20, 30, 640, 1000, 640, 1000, True, False)
        with patch.object(self.manager, '_resolve_target', return_value=saved):
            for _ in range(4):
                await self.manager.tick([self.client], True)
        self.assertEqual(self.manager._targets[100][:4], self.rect)
        self.forcer.force.assert_awaited_with(1200, 600)
        self.assertEqual(self.forcer.force.await_count, 2)

    @patch.object(resizing.sys, 'platform', 'darwin')
    async def test_mac_mode_resize_is_not_fed_back_into_placement(self):
        async def place(x, y, width, height):
            if self.forcer.wait_applied.await_count:
                self.assertEqual(self.forcer.release.await_count,
                                 self.forcer.wait_applied.await_count)
                self.assertEqual(self.forcer.enable_sizing.await_count,
                                 self.forcer.wait_applied.await_count)
            self.rect = (x - 8, y - 31, width + 16, height + 39)

        self.forcer.place_window = AsyncMock(side_effect=place)
        async def info():
            x, y, width, height = self.rect
            return ((x, y, x + width, y + height),
                    (x + 8, y + 31, x + width - 8, y + height - 8), 0x50000)
        self.forcer.window_info.side_effect = info

        async def mode_applied():
            self.rect = (20, 30, 656, 1039)
            return True

        self.forcer.wait_applied.side_effect = mode_applied
        await self.apply()
        self.forcer.release.assert_awaited_once()
        self.forcer.enable_sizing.assert_awaited_once()
        self.assertIn(100, self.manager._applied)
        self.assertEqual(self.rect, (20, 30, 640, 1000))
        placements = self.forcer.place_window.await_count
        self.assertEqual(placements, 2)
        # A completed user drag needs one new render size. The mode reset itself
        # must not trigger an unbounded replay of account placement.
        for index, size in enumerate(((800, 600), (1200, 600)), start=1):
            self.rect = (20, 30, *size)
            await self.manager.tick([self.client], True)
            self.assertEqual(self.forcer.force.await_count, index)
            for _ in range(10):
                await self.manager.tick([self.client], True)
            self.assertEqual(self.forcer.force.await_count, index + 1)
            self.forcer.force.assert_awaited_with(size[0] - 16, size[1] - 39)
            self.assertEqual(self.rect[2:], size)
        self.assertEqual(self.forcer.place_window.await_count, placements + 2)
        self.assertEqual(self.manager._sizes[100], (1200, 600))
        self.assertEqual(self.forcer.enable_sizing.await_count, 3)
        resizing.correct_aspect.assert_awaited()
        # A fresh explicit account request is still actionable.
        await self.apply()
        self.assertEqual(self.forcer.place_window.await_count, placements * 2 + 2)
        self.assertEqual(self.forcer.force.await_count, 4)
        resizing._native_client_sizes.pop(100, None)

    @patch.object(resizing.sys, 'platform', 'darwin')
    async def test_mac_settling_does_not_repeat_account_placement(self):
        self.forcer.window_info.return_value = (
            (20, 30, 660, 1030), (28, 61, 652, 1022), 0,
        )
        async def place(hwnd, target):
            previous = self.rect
            self.rect = (20, 30, 800, 600)
            return previous
        with patch.object(self.manager, '_place_window', side_effect=place) as placement:
            await self.apply()
            for _ in range(5):
                await self.manager.tick([self.client], True)
            self.assertEqual(placement.await_count, 2)
        self.assertIn(100, self.manager._applied)
        self.forcer.force.assert_awaited_once()
        resizing._native_client_sizes.pop(100, None)

    @patch.object(resizing.sys, 'platform', 'darwin')
    async def test_native_client_area_excludes_window_frame(self):
        self.forcer.place_window = AsyncMock()
        self.forcer.window_info.return_value = (
            (20, 30, 660, 1030), (28, 61, 652, 1022), 0x50000,
        )
        await self.apply()
        self.forcer.force.assert_awaited_once_with(624, 961)
        self.manager._borders[100].update_rect.assert_awaited_with(20, 30, 660, 1030, resizing.RESIZE_MARGIN)
        self.assertEqual(resizing._client_size(100), (624, 961))
        resizing._native_client_sizes.pop(100, None)

    @patch.object(resizing.sys, 'platform', 'darwin')
    async def test_mac_launch_queues_without_accessibility_until_wine_ready(self):
        self.forcer.place_window = AsyncMock()
        self.forcer._manager_address.return_value = 0
        self.assertTrue(await self.apply())
        self.geometry.assert_not_called()
        self.forcer.place_window.assert_not_awaited()
        self.assertIn(100, self.manager._targets)
        self.forcer._manager_address.return_value = 123
        self.forcer.window_info.return_value = ((20, 30, 660, 1030), (28, 61, 652, 1022), 0)
        await self.manager.tick([self.client], True)
        self.forcer.place_window.assert_awaited_with(28, 61, 624, 961)
        self.assertIn(100, self.manager._applied)
        placements = self.forcer.place_window.await_count
        for _ in range(5):
            await self.manager.tick([self.client], True)
        self.assertEqual(self.forcer.place_window.await_count, placements)
        self.forcer.force.assert_awaited_once_with(624, 961)
        self.geometry.assert_not_called()
        resizing._native_client_sizes.pop(100, None)

    async def test_x11_resize_does_not_reuse_old_wine_snapshot(self):
        self.forcer.window_info.return_value = (
            (0, 0, 2568, 1114), (4, 30, 2564, 1110), 0x50000,
        )
        await self.apply()
        self.forcer.force.assert_awaited_once_with(640, 1000)
        resizing._native_client_sizes.pop(100, None)

    async def test_ready_client_places_window_through_wine(self):
        self.forcer.place_window = AsyncMock()
        self.forcer.window_info.return_value = ((20, 30, 660, 1030), (0, 0, 640, 1000), 0)
        await self.apply()
        self.forcer.place_window.assert_awaited_with(20, 30, 640, 1000)
        self.geometry.assert_not_called()

    async def test_unacknowledged_wine_placement_is_not_marked_applied(self):
        self.forcer.place_window = AsyncMock(side_effect=RuntimeError('Wine did not acknowledge'))
        self.forcer.window_info.return_value = ((20, 30, 660, 1030), (0, 0, 640, 1000), 0)
        with self.assertRaisesRegex(RuntimeError, 'Wine did not acknowledge'):
            await self.apply()
        self.forcer.force.assert_not_awaited()
        self.assertNotIn(100, self.manager._applied)

    async def test_manager_without_window_defers_geometry_until_capture(self):
        self.forcer.place_window = AsyncMock()
        self.manager._targets[100] = (*self.rect, 640, 1000, True, False)
        await self.manager._apply_target(self.client, 100)
        self.forcer.place_window.assert_not_awaited()
        self.forcer.force.assert_not_awaited()
        self.assertNotIn(100, self.manager._applied)
        self.forcer.window_info.return_value = ((20, 30, 660, 1030), (0, 0, 640, 1000), 0)
        await self.manager._apply_target(self.client, 100)
        self.forcer.place_window.assert_awaited()
        self.assertIn(100, self.manager._applied)

    async def test_wndproc_capture_binds_window_before_reading_info(self):
        self.manager._borders[100].native_window_handle = AsyncMock(return_value=0x10042)
        self.forcer.bind_window = AsyncMock()
        async def info():
            self.forcer.bind_window.assert_awaited_once_with(0x10042)
        self.forcer.window_info.side_effect = info
        await self.manager._sync_native_window(100)

    async def test_not_ready_is_not_marked_applied(self):
        self.forcer._manager_address.return_value = 0
        await self.apply()
        self.geometry.assert_called_once()
        self.forcer.force.assert_not_awaited()
        self.assertNotIn(100, self.manager._applied)

    async def test_compositor_constraint_uses_actual_window_size(self):
        self.rect = (20, 30, 800, 600)
        with patch.object(resizing.asyncio, 'sleep', new=AsyncMock()):
            await self.apply()
        self.forcer.force.assert_awaited_once_with(800, 600)

    async def test_monitor_constraint_becomes_target_without_retries(self):
        self.rect = (0, 0, 5120, 1418)
        self.manager._targets[100] = (0, 0, 5120, 1440, 5120, 1440, True, False)
        await self.manager._apply_target(self.client, 100)
        self.assertEqual(self.manager._targets[100][:4], self.rect)
        self.forcer.force.assert_awaited_once_with(5120, 1418)
        self.geometry.assert_called_with(100, 0, 0, 5120, 1418)
        count = self.geometry.call_count
        await self.manager._service_client(self.client, 100)
        self.assertEqual(self.geometry.call_count, count)

    async def test_resize_during_mode_apply_waits_for_new_stable_size(self):
        self.manager._targets[100] = (*self.rect, 640, 1000, True, False)
        calls = 0
        async def place(hwnd, target):
            nonlocal calls
            calls += 1
            if calls == 2:
                self.rect = (20, 30, 1945, 1418)
            return self.rect
        with patch.object(self.manager, '_place_window', side_effect=place):
            await self.manager._apply_target(self.client, 100)
            self.forcer.release.assert_awaited_once()
            self.assertNotIn(100, self.manager._applied)
            for width in (2299, 3003, 1852):
                self.rect = (20, 30, width, 795)
                await self.manager._service_client(self.client, 100)
            self.assertEqual(calls, 2)
            await self.manager._service_client(self.client, 100)
        self.forcer.force.assert_awaited_with(1852, 795)
        self.assertEqual(self.manager._targets[100][:4], self.rect)
        self.assertIn(100, self.manager._applied)
        self.assertNotIn(100, self.manager._settling)

    async def test_window_closed_during_placement_is_normal(self):
        self.manager._targets[100] = (*self.rect, 640, 1000, True, False)
        self.geometry.side_effect = lambda *args: setattr(self, 'rect', None)
        await self.manager._apply_target(self.client, 100)
        self.forcer.force.assert_not_awaited()
        self.assertNotIn(100, self.manager._applied)

    async def test_force_not_triggered_is_not_marked_applied(self):
        self.forcer.force.return_value = False
        await self.apply()
        self.forcer.wait_applied.assert_not_awaited()
        self.assertNotIn(100, self.manager._applied)

    async def test_failed_apply_releases_override(self):
        self.forcer.wait_applied.return_value = False
        with self.assertRaisesRegex(RuntimeError, 'did not apply'):
            await self.apply()
        self.forcer.release.assert_awaited_once()
        self.assertNotIn(100, self.manager._applied)

    async def test_parallel_requests_do_not_force_twice(self):
        self.manager._targets[100] = (20, 30, 640, 1000, 640, 1000, True, False)
        await asyncio.gather(*(self.manager._apply_target(self.client, 100) for _ in range(2)))
        self.forcer.force.assert_awaited_once()

    async def test_drag_is_debounced_and_updates_render_size(self):
        await self.apply()
        self.rect = (20, 30, 1200, 600)
        await self.manager._service_client(self.client, 100)
        self.assertEqual(self.forcer.force.await_count, 1)
        await self.manager._service_client(self.client, 100)
        self.forcer.force.assert_awaited_with(1200, 600)
        self.geometry.assert_called_with(100, 20, 30, 1200, 600)

    def test_unlocked_render_preserves_window_aspect(self):
        target = (0, 0, 640, 1000, 1920, 1080, False, False)
        self.assertEqual(self.manager._render_size(target, (640, 1000)), (691, 1080))


class MacWindowSelectionTests(unittest.TestCase):
    @staticmethod
    def window(pid, width):
        return {'kCGWindowOwnerPID': pid, 'kCGWindowName': 'Wizard101',
                'kCGWindowBounds': {'X': 0, 'Y': 0, 'Width': width, 'Height': 1000}}

    def test_pid_match_wins_over_larger_other_account(self):
        own, other = self.window(10, 640), self.window(20, 1920)
        with patch.dict('sys.modules', {'Quartz': Mock()}), patch.object(_macos, '_WINDOW_OWNER_CACHE', {}), patch.object(_macos, '_cg_window_list', return_value=[own, other]):
            self.assertIs(_macos._find_game_window(10), own)

    def test_ambiguous_title_does_not_select_another_account(self):
        with patch.dict('sys.modules', {'Quartz': Mock()}), patch.object(_macos, '_WINDOW_OWNER_CACHE', {}), patch.object(_macos, '_cg_window_list', return_value=[self.window(10, 640), self.window(20, 1920)]):
            self.assertIsNone(_macos._find_game_window(30))


class ModeCompletionTests(unittest.IsolatedAsyncioTestCase):
    async def test_waits_until_engine_clears_pending_flag(self):
        handler = SimpleNamespace(read_bytes=AsyncMock(side_effect=[b'\x01', b'\x00']))
        forcer = ResolutionForcer(SimpleNamespace(hook_handler=handler))
        forcer._manager_address = AsyncMock(return_value=123)
        self.assertTrue(await forcer.wait_applied())
        self.assertEqual(handler.read_bytes.await_count, 2)

    async def test_missing_manager_is_not_completion(self):
        forcer = ResolutionForcer(SimpleNamespace(hook_handler=None))
        self.assertFalse(await forcer.wait_applied())


if __name__ == '__main__':
    unittest.main()
