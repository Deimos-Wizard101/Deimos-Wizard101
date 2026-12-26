"""Pirate101's built-in free camera.

The client ships one: ``GameClient::ToggleFreeCam`` constructs a
``FreeCamController``, swaps it for the active controller and raises
``FreeCamActivated`` / ``FreeCamDeactivated``. Driving the client's own
implementation is far steadier than rebuilding camera switching from outside,
so the work here is finding it and calling it on the game's own thread.

Wizard101's freecam (wizwalker) has to do the switching itself because that
client has no equivalent toggle.
"""
import math
import struct

from .memory import PirateMemoryError, resolve_unique
from .objects import ClassNames
from .utils import XYZ, Orient

# GameClient::ToggleFreeCam -- __thiscall, no arguments (`ret`, not `ret N`).
# The SEH handler address and the security cookie move every build and are
# wildcarded; the rest is the frame the compiler emits identically.
TOGGLE_PATTERN = (
    "6A FF 68 ?? ?? ?? ?? 64 A1 00 00 00 00 50 83 EC 70 A1 ?? ?? ?? ?? 33 C4 89 44 24 6C "
    "53 55 56 57 A1 ?? ?? ?? ?? 33 C4 50 8D 84 24 84 00 00 00 64 A3 00 00 00 00 33 DB 53 "
    "8D 44 24 24 50 8B F9 E8"
)
# One of the 62 `mov ecx,[GameClient*]; call <GameClient method>` sites. The
# global itself is read out of the match rather than hardcoded, so a build that
# relocates it still resolves.
GAME_CLIENT_PATTERN = (
    "88 9C 24 80 00 00 00 8B 0D ?? ?? ?? ?? E8 ?? ?? ?? ?? 85 C0 74 09 83 C0 24 89 44 24 1C EB 04"
)
GAME_CLIENT_GLOBAL_OFFSET = 9  # the abs32 of `mov ecx,[abs32]` inside the match

LIST_NODE_VALUE = 8  # std::list node: next, prev, value
MAX_CONTROLLERS = 16  # a list changing under us must not loop forever


# CameraController's constructor -- `lea edi,[esi+camera]`. A second constructor
# matches as well; both must agree on the offset.
CONTROLLER_PATTERN = "33 C0 8D 7E ?? 50 8B CF C6 44 24 34 01 E8"
# Camera::SetSize -- stores width/height and rebuilds the frustum from them.
SET_SIZE_PATTERN = (
    "8B 44 24 04 83 EC 1C 56 8B F1 8B 4C 24 28 89 4E ?? 6A 00 8D 4C 24 08 89 46 ?? "
    "E8 ?? ?? ?? ?? 8D 54 24 04 52 8B CE E8 ?? ?? ?? ?? 8B 8E ?? ?? ?? ?? 8D 44 24 04 50 E8"
)
# Camera::SetPosition.
SET_POSITION_PATTERN = "8B 44 24 04 F3 0F 7E 00 66 0F D6 41 ?? 8B 40 08 89 41 ?? C2 04 00"

# Windows narrower than this grow the view vertically instead of cropping its
# sides, the rule Deimos applies to Wizard101.
DESIGN_ASPECT = 16.0 / 9.0


def _f32(value: float) -> float:
    """Rounded the way the client stores it, so read-backs compare equal."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _multiply(a, b) -> list:
    return [sum(a[row + k] * b[3 * k + column] for k in range(3))
            for row in (0, 3, 6) for column in range(3)]


def rotated(base, orientation) -> list:
    """The matrix the client's Camera::SetOrientation derives from these angles."""
    pitch, roll, yaw = orientation
    sin, cos = math.sin, math.cos
    matrix = _multiply(base, (cos(yaw), 0, -sin(yaw), 0, 1, 0, sin(yaw), 0, cos(yaw)))
    matrix = _multiply(matrix, (cos(pitch), sin(pitch), 0, -sin(pitch), cos(pitch), 0, 0, 0, 1))
    return _multiply(matrix, (1, 0, 0, 0, cos(roll), sin(roll), 0, -sin(roll), cos(roll)))


class CameraController:
    """One of the client's camera controllers, and the camera it steers."""
    POSITION = 0x3C
    ORIENTATION = 0x48  # pitch, roll, yaw
    ANGLES_SET = 0x54
    CAMERA = 0x58
    # Camera, and the renderer's NiCamera it keeps in step.
    CAMERA_MATRIX = 0x40
    CAMERA_BASE_MATRIX = 0x84
    NI_CAMERA = 0xA8
    NI_MATRIX = 0x30
    NI_POSITION = 0x54
    NI_FRUSTUM = 0xEC  # left, right, top, bottom
    NI_PORT = 0x110    # likewise

    def __init__(self, memory, address: int):
        self.memory = memory
        self.address = address
        self._vtable = memory.read_ptr(address)

    def _check(self):
        """Leaving free camera destroys its controller while we may still hold it."""
        if self.memory.read_ptr(self.address) != self._vtable:
            raise PirateMemoryError("this camera controller no longer exists")

    def _write_f32(self, offset: int, value: float):
        self._check()
        self.memory.write_f32(self.address + offset, value)

    def position(self) -> XYZ:
        return XYZ(*self.memory.read_vec3(self.address + self.POSITION))

    def write_position(self, xyz):
        self._check()
        self.memory.write_vec3(self.address + self.POSITION, (xyz.x, xyz.y, xyz.z))

    def orientation(self) -> Orient:
        return Orient(*self.memory.read_vec3(self.address + self.ORIENTATION))

    def update_orientation(self, orientation):
        """Turn the camera: the client only redoes the matrices in its own setters."""
        self._check()
        memory = self.memory
        pitch, roll, yaw = orientation
        camera = memory.read_ptr(self.address + self.CAMERA)
        ni_camera = memory.read_ptr(camera + self.NI_CAMERA)
        base = struct.unpack("<9f", memory.read_bytes(camera + self.CAMERA_BASE_MATRIX, 36))
        matrix = struct.pack("<9f", *rotated(base, (pitch, roll, yaw)))
        memory.write_vec3(self.address + self.ORIENTATION, (pitch, roll, yaw))
        memory.write_bytes(self.address + self.ANGLES_SET, b"\0")
        memory.write_bytes(camera + self.CAMERA_MATRIX, matrix)
        memory.write_bytes(ni_camera + self.NI_MATRIX, matrix)

    def pitch(self) -> float: return self.orientation().pitch
    def roll(self) -> float:  return self.orientation().roll
    def yaw(self) -> float:   return self.orientation().yaw
    def write_pitch(self, value: float): self.update_orientation(self.orientation()._replace(pitch=value))
    def write_roll(self, value: float):  self.update_orientation(self.orientation()._replace(roll=value))
    def write_yaw(self, value: float):   self.update_orientation(self.orientation()._replace(yaw=value))

    def view(self) -> dict:
        """Where the camera is, its axes, and the frustum and part of the window it fills."""
        memory = self.memory
        ni_camera = memory.read_ptr(memory.read_ptr(self.address + self.CAMERA) + self.NI_CAMERA)
        matrix = struct.unpack("<9f", memory.read_bytes(ni_camera + self.NI_MATRIX, 36))
        return {
            "position": memory.read_vec3(ni_camera + self.NI_POSITION),
            "forward": matrix[0::3], "up": matrix[1::3], "right": matrix[2::3],
            "frustum": struct.unpack("<4f", memory.read_bytes(ni_camera + self.NI_FRUSTUM, 16)),
            "port": struct.unpack("<4f", memory.read_bytes(ni_camera + self.NI_PORT, 16)),
        }


class ElasticCameraController(CameraController):
    """The one that follows the player."""
    TARGET = 0xE0
    CHECK_COLLISIONS = 0xEF
    DISTANCE = 0x100
    DISTANCE_TARGET = 0x104
    MIN_DISTANCE = 0x108
    MAX_DISTANCE = 0x10C

    def distance(self) -> float:     return self.memory.read_f32(self.address + self.DISTANCE)
    def min_distance(self) -> float: return self.memory.read_f32(self.address + self.MIN_DISTANCE)
    def max_distance(self) -> float: return self.memory.read_f32(self.address + self.MAX_DISTANCE)
    def write_distance(self, value: float):        self._write_f32(self.DISTANCE, value)
    def write_distance_target(self, value: float): self._write_f32(self.DISTANCE_TARGET, value)
    def write_min_distance(self, value: float):    self._write_f32(self.MIN_DISTANCE, value)
    def write_max_distance(self, value: float):    self._write_f32(self.MAX_DISTANCE, value)

    def check_collisions(self) -> bool:
        return bool(self.memory.read_u8(self.address + self.CHECK_COLLISIONS))

    def write_check_collisions(self, check: bool):
        self._check()
        self.memory.write_bytes(self.address + self.CHECK_COLLISIONS, bytes([bool(check)]))

    def write_target(self, address: int):
        """Follow another object. Its reference count is left alone, so the client
        still releases the one it took."""
        self._check()
        self.memory.write_u32(self.address + self.TARGET, address)


class FreeCamera:
    """Locates the client's free-camera toggle and runs it on the game thread."""

    def __init__(self, memory):
        self.memory = memory
        self.toggle_address = None
        self.game_client_global = None
        self._state_path = None
        self._camera_offsets = None
        self._corrected_fovs = {}  # camera -> (native, written)
        self.classes = ClassNames(memory)

    def locate(self):
        if self.toggle_address is None:
            self.toggle_address = resolve_unique(self.memory, TOGGLE_PATTERN, "freecam toggle")
            match = resolve_unique(self.memory, GAME_CLIENT_PATTERN, "game client global")
            raw = self.memory.read_bytes(match + GAME_CLIENT_GLOBAL_OFFSET, 4)
            self.game_client_global = struct.unpack("<I", raw)[0]
        return self.toggle_address

    def game_client(self) -> int:
        self.locate()
        return self.memory.read_ptr(self.game_client_global)

    def _operand(self, address: int, opcode: str) -> int:
        """The 32-bit operand of the instruction at ``address``, checked against
        the opcode expected there so a rebuilt client fails instead of misreading."""
        expected = bytes.fromhex(opcode)
        raw = self.memory.read_bytes(address, len(expected) + 4)
        if raw[:-4] != expected:
            raise PirateMemoryError(f"freecam state: unexpected code at {address:#x}")
        return struct.unpack("<I", raw[-4:])[0]

    def _callee(self, address: int) -> int:
        return (address + 5 + self._operand(address, "E8")) & 0xFFFFFFFF

    def _resolve_state_path(self):
        """Read the route to the active camera controller out of the toggle, which
        walks it to decide which way to flip."""
        if self._state_path is None:
            toggle = self.locate()
            get_manager = self._callee(toggle + 0x3F)
            get_owner = self._callee(get_manager + 0x37)
            get_camera_owner = self._callee(get_owner + 0x7C)
            lock_manager = self._callee(get_manager + 0x51)
            get_active = self._callee(toggle + 0x5C)
            constructor = self._callee(toggle + 0x1AA)
            self._state_path = (
                self._operand(get_owner + 0x6D, "8B 8F"),
                self._operand(get_camera_owner + 0x06, "81 C1"),
                self._operand(lock_manager + 0x2A, "81 C1"),
                self._operand(get_active + 0x47, "8B 81"),
                self._operand(constructor + 0x52, "C7 06"),
            )
        return self._state_path

    def controllers(self) -> list:
        """The client's camera controllers, active one first; empty out of world."""
        offsets = self._resolve_state_path()[:-1]
        read = self.memory.read_ptr
        head = self.game_client()
        for offset in offsets:
            head = head and read(head + offset)
        found = []
        node = head and read(head)
        while node and node != head and len(found) < MAX_CONTROLLERS:
            controller = read(node + LIST_NODE_VALUE)
            if controller:
                found.append(controller)
            node = read(node)
        return found

    def selected(self) -> CameraController:
        """The controller in charge of the view."""
        controllers = self.controllers()
        if not controllers:
            raise PirateMemoryError("no camera: the player is not in the world")
        return CameraController(self.memory, controllers[0])

    def elastic(self) -> ElasticCameraController:
        """The controller that follows the player, in charge or not."""
        for address in self.controllers():
            if self.classes.of(address)[:1] == ("ElasticCamController",):
                return ElasticCameraController(self.memory, address)
        raise PirateMemoryError("no camera is following the player")

    def render_size(self) -> tuple:
        """Width and height of the picture the client draws, in pixels."""
        cameras = self._cameras()
        if not cameras:
            raise PirateMemoryError("no camera: the player is not in the world")
        at = self._resolve_camera_offsets()
        return (self.memory.read_u32(cameras[0] + at["width"]),
                self.memory.read_u32(cameras[0] + at["height"]))

    def is_active(self) -> bool:
        """Whether the free camera is the client's active controller."""
        controllers = self.controllers()
        vtable = self._resolve_state_path()[-1]
        return bool(controllers) and self.memory.read_ptr(controllers[0]) == vtable

    def _resolve_camera_offsets(self):
        if self._camera_offsets is None:
            source = self.memory
            in_controller = {source.read_u8(hit + 4) for hit in source.scan(CONTROLLER_PATTERN)}
            if len(in_controller) != 1:
                raise PirateMemoryError(
                    f"camera controller: expected one camera offset, found {len(in_controller)}"
                )
            set_size = resolve_unique(source, SET_SIZE_PATTERN, "camera size")
            build_frustum = self._callee(set_size + 0x26)
            set_position = resolve_unique(source, SET_POSITION_PATTERN, "camera position")
            if source.read_bytes(build_frustum + 0x5C, 2) != b"\xD9\x46":  # fld [esi+fov]
                raise PirateMemoryError("camera field of view: unexpected code")
            self._camera_offsets = {
                "camera": in_controller.pop(),
                "position": source.read_u8(set_position + 12),
                "width": source.read_u8(set_size + 25),
                "height": source.read_u8(set_size + 16),
                "fov": source.read_u8(build_frustum + 0x5E),
            }
        return self._camera_offsets

    def _cameras(self) -> list:
        """Every distinct camera in use: controllers commonly share one."""
        offset = self._resolve_camera_offsets()["camera"]
        cameras = (self.memory.read_ptr(c + offset) for c in self.controllers())
        return list(dict.fromkeys(c for c in cameras if c))

    def position(self) -> XYZ:
        """Where the active camera is."""
        cameras = self._cameras()
        if not cameras:
            raise PirateMemoryError("no camera: the player is not in the world")
        offset = self._resolve_camera_offsets()["position"]
        return XYZ(*self.memory.read_vec3(cameras[0] + offset))

    def fit_aspect(self, design_aspect: float = DESIGN_ASPECT):
        """Stop windows narrower than ``design_aspect`` from cropping the sides.

        The client rebuilds the frustum from the vertical field of view and the
        render size every frame, so the field of view is what has to change; it
        already widens the view by itself for wide windows."""
        at = self._resolve_camera_offsets()
        memory = self.memory
        corrected = {}
        for camera in self._cameras():
            width = memory.read_u32(camera + at["width"])
            height = memory.read_u32(camera + at["height"])
            current = memory.read_f32(camera + at["fov"])
            if not width or not height or not 0.0 < current < math.pi:
                continue
            native, written = self._corrected_fovs.get(camera, (current, current))
            if current != written:  # the client chose a new one since
                native = current
            grow = max(1.0, design_aspect * height / width)
            wanted = _f32(2.0 * math.atan(math.tan(native / 2.0) * grow)) if grow > 1.0 else native
            if wanted != current:
                memory.write_f32(camera + at["fov"], wanted)
            corrected[camera] = (native, wanted)
        self._corrected_fovs = corrected

    def restore_aspect(self):
        """Give every corrected camera its own field of view back."""
        corrected, self._corrected_fovs = self._corrected_fovs, {}
        if not corrected:
            return
        offset = self._resolve_camera_offsets()["fov"]
        for camera in self._cameras():
            native, written = corrected.get(camera, (None, None))
            if native is not None and self.memory.read_f32(camera + offset) == written:
                self.memory.write_f32(camera + offset, native)

    def toggle(self, site: int, site_len: int, timeout: float = 5.0):
        """Flip the free camera. ``site``/``site_len`` are a game-thread hook
        site to borrow -- the camera manager is not thread-safe, so the call has
        to run where the client would have made it."""
        toggle = self.locate()
        client = self.game_client()
        if not client:
            raise PirateMemoryError("the Pirate101 game client is not constructed yet")
        self.memory.one_shot_thiscall(site, site_len, toggle, client, timeout)
