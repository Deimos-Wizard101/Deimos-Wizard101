"""Client Resizing for Pirate101.

The client can already follow its window's size (see ``piratepacer.window``), so
unlike Wizard101 there is no resolution to force: this makes the window sizable,
applies the account's saved layout once and keeps the camera's aspect corrected.
The render size therefore always equals the window size; a layout's separate
render resolution does not apply here.
"""
import asyncio

from loguru import logger


class PirateResizingManager:
    def __init__(self):
        self._armed: dict[int, object] = {}   # handle -> client
        self._failures: dict[int, str] = {}   # handle -> last logged error
        self._lock = asyncio.Lock()
        self._shutdown = False

    async def tick(self, clients, enabled: bool, layout_for=lambda client: None):
        """``layout_for(client)`` returns the account's saved (x, y, w, h, res_w,
        res_h, locked, borderless) or None."""
        async with self._lock:
            if self._shutdown:
                return
            if not enabled:
                await self._release_all()
                return
            live = {client.window_handle: client for client in clients}
            for handle in list(self._armed):
                if live.get(handle) is not self._armed[handle]:
                    await self._release(handle)
            for handle, client in live.items():
                try:
                    if handle not in self._armed:
                        await self._arm(client, layout_for(client))
                    await client.fit_camera_aspect()
                    self._failures.pop(handle, None)
                except Exception as e:
                    # Retried every tick (e.g. while loading), so log changes only.
                    if self._failures.get(handle) != str(e):
                        self._failures[handle] = str(e)
                        logger.debug(f"Pirate101 client resizing ({client.title}): {e}")

    async def _arm(self, client, layout):
        await client.enable_window_resizing(borderless=bool(layout and layout[7]))
        self._armed[client.window_handle] = client
        if layout and min(layout[2:4]) > 0:
            x, y, width, height = map(int, layout[:4])
            placed = await client.place_window(x, y, width, height)
            logger.info(
                f"Requested window layout for {client.title}: {width}x{height} @ ({x},{y})"
                f"{'' if placed else ' (the window manager chose another)'}."
            )

    async def _release(self, handle: int):
        client = self._armed.pop(handle, None)
        self._failures.pop(handle, None)
        if client is None or not client.is_running():
            return
        for undo in (client.restore_camera_aspect, client.release_window_resizing):
            try:
                await undo()
            except Exception as e:
                logger.debug(f"Pirate101 client resizing restore ({client.title}): {e}")

    async def _release_all(self):
        for handle in list(self._armed):
            await self._release(handle)

    async def teardown_client(self, client):
        async with self._lock:
            if self._armed.get(client.window_handle) is client:
                await self._release(client.window_handle)

    async def shutdown(self):
        async with self._lock:
            self._shutdown = True
            await self._release_all()
