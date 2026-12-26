import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from src.startup import wait_for_client_or_close


class Closed(Exception):
    pass


class ShutdownTests(unittest.IsolatedAsyncioTestCase):
    async def test_close_interrupts_waiting_for_first_game(self):
        cancelled = asyncio.Event()

        async def discover():
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        async def close():
            await asyncio.sleep(0)
            raise Closed()

        gui = asyncio.create_task(close())
        with self.assertRaises(Closed):
            await asyncio.wait_for(wait_for_client_or_close(discover(), gui), 1)
        self.assertTrue(cancelled.is_set())

    async def test_discovery_leaves_gui_running(self):
        gui = asyncio.create_task(asyncio.Event().wait())
        try:
            self.assertTrue(await wait_for_client_or_close(asyncio.sleep(0), gui))
            self.assertFalse(gui.done())
        finally:
            gui.cancel()
            await asyncio.gather(gui, return_exceptions=True)

    def backend_functions(self):
        # Load the actual cleanup functions without opening the GUI or vault.
        tree = ast.parse(Path("Deimos.py").read_text())
        nodes = [node for node in tree.body
                 if isinstance(node, ast.AsyncFunctionDef) and node.name in {"tool_finish", "run_backend"}]
        for node in nodes:
            node.decorator_list = []
        ns = {
            "asyncio": asyncio,
            "logger": Mock(),
            "client_resizing_manager": SimpleNamespace(shutdown=AsyncMock()),
            "pirate_resizing_manager": SimpleNamespace(shutdown=AsyncMock()),
            "pirate_clients_registry": [],
            "pirate_speeds_registry": {},
            "listener": SimpleNamespace(stop=AsyncMock()),
            "walker": SimpleNamespace(clients=[]),
            "tool_status": True,
            "gui_send_queue": Mock(),
            "deimosgui": SimpleNamespace(ToolClosedException=Closed, GUICommand=Mock(),
                                         GUICommandType=SimpleNamespace(Close="close")),
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "Deimos.py", "exec"), ns)
        return ns

    async def test_close_without_hooked_clients_stops_listener_and_notifies_gui(self):
        ns = self.backend_functions()
        ns["main"] = AsyncMock(side_effect=Closed())
        await ns["run_backend"]()
        ns["listener"].stop.assert_awaited_once()
        ns["client_resizing_manager"].shutdown.assert_awaited_once()
        ns["pirate_resizing_manager"].shutdown.assert_awaited_once()
        ns["gui_send_queue"].put.assert_called_once()
        self.assertFalse(ns["tool_status"])

    async def test_startup_failure_also_cleans_up(self):
        ns = self.backend_functions()
        ns["main"] = AsyncMock(side_effect=RuntimeError("startup failed"))
        with self.assertRaisesRegex(RuntimeError, "startup failed"):
            await ns["run_backend"]()
        ns["listener"].stop.assert_awaited_once()
        ns["gui_send_queue"].put.assert_called_once()


if __name__ == "__main__":
    unittest.main()
