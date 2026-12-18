import asyncio
import ctypes
import ctypes.wintypes
import sys

import wizwalker
from wizwalker import user32
from wizwalker.memory.hooks import MouselessCursorMoveHook

if sys.platform == "darwin":
    from wizwalker import _macos as _linux  # same OS-boundary surface
elif sys.platform != "win32":
    from wizwalker import _linux


class MouseHandler:
    """
    Handles clicking/moving the mouse position
    """

    def __init__(self, client: "wizwalker.Client"):
        self.client = client
        self.click_lock = None
        self.click_predelay = 0.02
        # only for context managing
        self._ref_lock = None
        self._ref_count = 0
        # Make our app dpi aware so scaling works for free (Windows only).
        import sys as _sys
        if _sys.platform == "win32":
            ctypes.windll.shcore.SetProcessDpiAwareness(2)

    async def __aenter__(self):
        if self._ref_lock is None:
            self._ref_lock = asyncio.Lock()

        async with self._ref_lock:
            if self._ref_count == 0 and not self.client.hook_handler._check_if_hook_active(MouselessCursorMoveHook):
                await self._activate_mouseless()
            self._ref_count += 1

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self._ref_lock is None: # may god have mercy if this happens during exit
            self._ref_lock = asyncio.Lock()

        async with self._ref_lock:
            self._ref_count -= 1
            if self._ref_count == 0 and self.client.hook_handler._check_if_hook_active(MouselessCursorMoveHook):
                await self._deactivate_mouseless()
    
    async def _activate_mouseless(self):
        # Linux drives the real X11 pointer via xdotool, so no in-game cursor
        # hook is needed; the context manager still ref-counts, just no-ops here.
        if sys.platform != "win32":
            return
        await self.client.hook_handler.activate_mouseless_cursor_hook()

    async def _deactivate_mouseless(self):
        if sys.platform != "win32":
            return
        await self.client.hook_handler.deactivate_mouseless_cursor_hook()

    async def activate_mouseless(self):
        """
        Activates the mouseless hook
        """
        if self._ref_lock is not None or self._ref_count > 0:
            raise RuntimeError("You can't mix managed mouseless with unmanaged mouseless")
        await self._activate_mouseless()

    async def deactivate_mouseless(self):
        """
        Deactivates the mouseless hook
        """
        if self._ref_lock is not None or self._ref_count > 0:
            raise RuntimeError("You can't mix managed mouseless with unmanaged mouseless")
        await self._deactivate_mouseless()

    async def set_mouse_position_to_window(
        self, window: "wizwalker.memory.window.DynamicWindow", **kwargs
    ):
        """
        Set the mouse position to a window
        kwargs are passed to set_mouse_position

        Args:
            window: The window to set the mouse position to
        """
        scaled_rect = await window.scale_to_client()
        center = scaled_rect.center()

        await self.set_mouse_position(*center, **kwargs)

    async def click_window(
        self, window: "wizwalker.memory.window.DynamicWindow", **kwargs
    ):
        """
        Click a window
        kwargs are passed to .click

        Args:
            window: The window to click
        """
        scaled_rect = await window.scale_to_client()
        center = scaled_rect.center()

        await self.click(*center, **kwargs)

    async def click_window_with_name(self, name: str, **kwargs):
        """
        Click a window with a name
        kwargs are passed to .click

        Args:
            name: The name of the window to click

        Raises:
            ValueError: If no or too many windows where found
        """
        possible_window = await self.client.root_window.get_windows_with_name(name)

        if not possible_window:
            raise ValueError(f"Window with name {name} not found.")

        elif len(possible_window) > 1:
            raise ValueError(f"Multiple windows with name {name}.")

        await self.click_window(possible_window[0], **kwargs)

    # TODO: add errors (HookNotActive)
    async def click(
        self,
        x: int,
        y: int,
        *,
        right_click: bool = False,
        sleep_duration: float = 0.0,
        use_post: bool = False,
    ):
        """
        Send a click to a certain x and y
        x and y positions are relative to the top left corner of the screen

        Args:
            x: x to click at
            y: y to click at
            right_click: If the click should be a right click
            sleep_duration: How long to sleep between messages
            use_post: If PostMessage should be used instead of SendMessage
        """
        if sys.platform != "win32":
            # Mouseless click: deliver a synthetic button event straight to the
            # game's X window (zhol.X11Input) at window-relative (x, y). The real
            # pointer never moves and the window needn't be foreground. The native
            # call holds the press briefly (Wine ignores a zero-length press), so
            # run it off the event loop. Then park the game pointer off-client to
            # clear the hover, matching Windows.
            button = 3 if right_click else 1
            hold_ms = int(sleep_duration * 1000) if sleep_duration > 0 else 40
            if self.click_lock is None:
                self.click_lock = asyncio.Lock()
            async with self.click_lock:
                loop = asyncio.get_event_loop()
                await loop.run_in_executor(
                    None,
                    _linux.synthetic_click,
                    self.client.window_handle, x, y, button, hold_ms,
                )
                await loop.run_in_executor(
                    None,
                    _linux.synthetic_move,
                    self.client.window_handle, -100, -100,
                )
            return

        # We don't have to check if the hook is active since it will just error
        if right_click:
            button_down_message = 0x204
        else:
            button_down_message = 0x201

        if use_post:
            send_method = user32.PostMessageW
        else:
            send_method = user32.SendMessageW

        # so MouseHandler can be inited in sync funcs like other __init__s
        if self.click_lock is None:
            self.click_lock = asyncio.Lock()

        # prevent multiple clicks from happening at the same time
        async with self.click_lock:
            # TODO: test passing use_post
            await self.set_mouse_position(x, y)
            await asyncio.sleep(self.click_predelay)
            # mouse button down
            send_method(self.client.window_handle, button_down_message, 1, 0)
            if sleep_duration > 0:
                await asyncio.sleep(sleep_duration)
            # mouse button up
            send_method(self.client.window_handle, button_down_message + 1, 0, 0)
            # move mouse outside of client area
            await self.set_mouse_position(-100, -100)

    async def set_mouse_position(
        self,
        x: int,
        y: int,
        *,
        convert_from_client: bool = True,
        use_post: bool = False,
    ):
        """
        Set's the mouse position to a certain x y relative to the
        top left corner of the client

        Args:
            x: x to set
            y: y to set
            convert_from_client: If the position should be converted from client to screen
            use_post: If PostMessage should be used instead of SendMessage
        """
        if sys.platform != "win32":
            # Mouseless move: synthetic MotionNotify to the game window at
            # window-relative (client) coords — the real pointer doesn't move.
            # Absolute screen coords (rare) still go through the real pointer.
            if convert_from_client:
                await asyncio.get_event_loop().run_in_executor(
                    None, _linux.synthetic_move, self.client.window_handle, x, y
                )
            else:
                _linux.move_mouse_abs(x, y)
            return None

        if use_post:
            send_method = user32.PostMessageW
        else:
            send_method = user32.SendMessageW

        if convert_from_client:
            point = ctypes.wintypes.tagPOINT(x, y)

            # https://docs.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-clienttoscreen
            if (
                user32.ClientToScreen(self.client.window_handle, ctypes.byref(point))
                == 0
            ):
                raise RuntimeError("Client to screen conversion failed")

            # same point structure is overwritten by ClientToScreen; these are also ints and not
            # c_longs for some reason?
            x = point.x
            y = point.y

        res = await self.client.hook_handler.write_mouse_position(x, y)
        # position doesn't matter here; sending mouse move
        # mouse move is here so that items are highlighted
        send_method(self.client.window_handle, 0x200, 0, 0)
        return res
