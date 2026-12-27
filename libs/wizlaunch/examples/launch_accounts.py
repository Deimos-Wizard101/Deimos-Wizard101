"""Run in Deimos' native Python host, or the signed macOS host, with saved accounts."""
import asyncio
import sys

import wizlaunch
from wizwalker import ClientHandler


async def main():
    if len(sys.argv) < 4:
        raise SystemExit("usage: launch_accounts.py GAME_PATH NICKNAME_A NICKNAME_B")
    nicknames = sys.argv[2:]
    assert len(set(nicknames)) == len(nicknames), "supply distinct accounts"
    result = wizlaunch.launch_instances(nicknames, sys.argv[1], timeout_secs=90)
    assert set(result) == set(nicknames), "some accounts did not launch"
    assert len(set(result.values())) == len(nicknames), "accounts share a window"
    handler = ClientHandler()
    clients = handler.get_new_clients()
    try:
        matched = [client for client in clients if client.window_handle in result.values()]
        assert len(matched) == len(nicknames), "wizwalker did not find every launched client"
        for client in matched:
            process = client.hook_handler.process.process_handle
            base, _ = process.module("WizardGraphicalClient.exe")
            assert process.read_bytes(base, 2) == b"MZ"
            await client.activate_hooks(timeout=60)
            print(f"PID {client.process_id}: memory and hooks OK")
        print("All accounts launched, paired, and dispatched login successfully")
    finally:
        await handler.close()


asyncio.run(main())
