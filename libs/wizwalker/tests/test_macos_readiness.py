import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from wizwalker.errors import HookNotReady
from wizwalker.memory.handler import HookHandler

HOOKS = ('player', 'quest', 'player_stat', 'client', 'root_window', 'render_context',
         'movement_teleport', 'drops_toggle', 'auto_puzzle', 'update_zone_counter',
         'server_move_snapback', 'calescent_tracker_active', 'calescent_tracker_position')


class MacReadinessTests(unittest.IsolatedAsyncioTestCase):
    def handler(self):
        handler = SimpleNamespace()
        for name in ('client', 'player', 'player_stat', 'root_window', 'render_context'):
            setattr(handler, f'read_current_{name}_base', AsyncMock(return_value=123))
        return handler

    async def test_waits_for_character_and_ui_pointers(self):
        handler = self.handler()
        handler.read_current_client_base.side_effect = [HookNotReady('Client'), 0, 123, 123]
        handler.read_current_root_window_base.side_effect = [0, 123]
        await HookHandler._wait_for_macos_ready(handler, 2)
        self.assertEqual(handler.read_current_client_base.await_count, 4)
        handler.read_current_render_context_base.assert_awaited_once()

    async def test_timeout_and_cancellation_remain_available(self):
        handler = self.handler()
        handler.read_current_client_base.side_effect = HookNotReady('Client')
        with self.assertRaises(TimeoutError):
            await HookHandler._wait_for_macos_ready(handler, 0.01)
        task = asyncio.create_task(HookHandler._wait_for_macos_ready(handler))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_real_errors_are_not_retried(self):
        handler = self.handler()
        handler.read_current_client_base.side_effect = RuntimeError('read failed')
        with self.assertRaisesRegex(RuntimeError, 'read failed'):
            await HookHandler._wait_for_macos_ready(handler)
        handler.read_current_client_base.assert_awaited_once()

    def activating_handler(self):
        handler = self.handler()
        handler.installed = []

        def activator(name):
            async def activate(**_):
                handler.installed.append(name)
                handler._code_write_batch.append((len(handler.installed), b'jump'))
            return activate

        for name in HOOKS:
            setattr(handler, f'activate_{name}_hook', activator(name))
        handler._supports_inline_hooks = False
        handler._prepare_autobot = AsyncMock()
        handler._flush_code_batch = AsyncMock()
        handler._wait_for_macos_ready = AsyncMock()
        return handler

    async def test_activation_honors_wait_for_ready(self):
        handler = self.activating_handler()
        with patch('wizwalker.memory.handler.sys.platform', 'darwin'):
            await HookHandler.activate_all_hooks(handler, timeout=42)
            handler._wait_for_macos_ready.assert_awaited_once_with(42)
            handler._wait_for_macos_ready.reset_mock()
            await HookHandler.activate_all_hooks(handler, wait_for_ready=False)
            handler._wait_for_macos_ready.assert_not_awaited()

    async def test_installs_every_hook_but_the_camera_resolved_ones(self):
        handler = self.activating_handler()
        with patch('wizwalker.memory.handler.sys.platform', 'darwin'):
            await HookHandler.activate_all_hooks(handler)
        self.assertEqual(handler.installed, [h for h in HOOKS if h not in ('player', 'player_stat', 'client')])

    async def test_a_failed_optional_hook_leaves_no_jumps_behind(self):
        handler = self.activating_handler()

        async def fail(**_):
            handler._code_write_batch.append((99, b'half'))
            raise RuntimeError('pattern failed')

        handler.activate_movement_teleport_hook = fail
        with patch('wizwalker.memory.handler.sys.platform', 'darwin'):
            await HookHandler.activate_all_hooks(handler)
        handler._flush_code_batch.assert_awaited_once()
        self.assertNotIn((99, b'half'), handler._code_write_batch)
        self.assertIn('calescent_tracker_position', handler.installed)


if __name__ == '__main__':
    unittest.main()
