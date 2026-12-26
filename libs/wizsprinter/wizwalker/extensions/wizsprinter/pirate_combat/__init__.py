"""Auto combat for Pirate101. Needs piratepacer, so wizsprinter itself never imports it."""
from .auto_combat import PirateAutoCombat
from .playstyle import DEFAULT, STANDARD, Playstyle, PlaystyleError, assign, parse
from .tactics import Memory, Tactics
