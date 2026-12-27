"""The pages that show something the player just got, like a new companion. They stay
until dismissed. The client closes them all itself before it clears the screen, and
that is what gets called here."""
import struct

from .scaleform import callee, guarded, movie_name, reach_movie

# The ones on the client's own list, without its menu of options ("Services").
PAGES = ("RecruitUnit", "NewPower", "NewTalent", "PotionGrant", "ShipGrant")
CLOSE_CALL = -0x21  # from the function's use of the "Dialog" movie, right after its loop over the list
CLOSING = 0x9A      # set on a movie by that call


class Notices:
    def __init__(self, memory, movies):
        self.memory = memory
        self.movies = movies
        self._close = None

    def locate(self) -> int:
        if self._close is None:
            self._close = callee(self.memory, self.movies.locate()["lookup"] + CLOSE_CALL)
        return self._close

    def current(self):
        """The name of a page that is open, or None."""
        for name in PAGES:
            movie = self.movies.find(name)[0]
            if movie and not self.memory.read_u8(movie + CLOSING):
                return name
        return None

    def close(self, name: str, site: int, site_len: int):
        """Close a page from ``current``, if it is still open."""
        if name not in PAGES:
            raise ValueError(f"{name} is not a notice")
        with movie_name(self.memory, name) as text:
            self.memory.one_shot(site, site_len, guarded(
                reach_movie(self.movies.locate(), self.movies.camera.game_client_global, text),
                b"\x8b\xc8\xb8" + struct.pack("<I", self.locate()) + b"\xff\xd0",  # mov ecx, eax; call close
            ))
