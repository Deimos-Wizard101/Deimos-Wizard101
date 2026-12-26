import asyncio
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from wizwalker.errors import HookNotReady
from wizwalker.memory.handler import HookHandler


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

    async def test_activation_honors_wait_for_ready(self):
        handler = self.handler()
        for name in ('quest', 'root_window', 'render_context', 'drops_toggle', 'auto_puzzle',
                     'update_zone_counter', 'server_move_snapback', 'movement_teleport',
                     'calescent_tracker_active', 'calescent_tracker_position'):
            setattr(handler, f'activate_{name}_hook', AsyncMock())
        handler._supports_inline_hooks = False
        handler._prepare_autobot = AsyncMock()
        handler._flush_code_batch = AsyncMock()
        handler._wait_for_macos_ready = AsyncMock()
        with patch('wizwalker.memory.handler.sys.platform', 'darwin'):
            await HookHandler.activate_all_hooks(handler, timeout=42)
            handler._wait_for_macos_ready.assert_awaited_once_with(42)
            handler._wait_for_macos_ready.reset_mock()
            await HookHandler.activate_all_hooks(handler, wait_for_ready=False)
            handler._wait_for_macos_ready.assert_not_awaited()


if __name__ == '__main__':
    unittest.main()
