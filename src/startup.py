import asyncio


async def wait_for_client_or_close(discover, gui_task):
    """Keep close requests effective while no game client is running yet."""
    discovery = asyncio.create_task(discover)
    try:
        done, _ = await asyncio.wait((discovery, gui_task), return_when=asyncio.FIRST_COMPLETED)
        if gui_task in done:
            await gui_task
            return False
        await discovery
        return True
    finally:
        discovery.cancel()
        await asyncio.gather(discovery, return_exceptions=True)
