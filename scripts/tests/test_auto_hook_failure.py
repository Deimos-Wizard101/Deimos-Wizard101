import ast
from pathlib import Path
from types import SimpleNamespace
import asyncio
import unittest
from unittest.mock import AsyncMock, Mock


class AutoHookFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_failure_requires_manual_retry_and_clears_registration(self):
        tree = ast.parse(Path('Deimos.py').read_text())
        function = next(node for node in ast.walk(tree)
                        if isinstance(node, ast.AsyncFunctionDef) and node.name == '_auto_hook_client')
        client = SimpleNamespace(activate_hooks=AsyncMock(side_effect=RuntimeError('cannot attach')))
        walker = SimpleNamespace(_managed_handles=[42], clients=[client])
        released = set()
        namespace = dict(asyncio=asyncio, walker=walker, released_handles=released,
                         wizwalker=SimpleNamespace(errors=SimpleNamespace(HookAlreadyActivated=ValueError)),
                         logger=Mock(), _hooking_in_progress={42}, _hooking_tasks={42: object()},
                         _send_hooked_clients_update=Mock())
        exec(compile(ast.Module(body=[function], type_ignores=[]), 'Deimos.py', 'exec'), namespace)
        await namespace['_auto_hook_client'](client, 42)
        self.assertEqual(released, {42})
        self.assertEqual(walker.clients, [])
        self.assertEqual(walker._managed_handles, [])
        self.assertEqual(namespace['_hooking_tasks'], {})
        self.assertEqual(namespace['_hooking_in_progress'], set())
        namespace['logger'].error.assert_called_once()


if __name__ == '__main__':
    unittest.main()
