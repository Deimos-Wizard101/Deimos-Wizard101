"""Which game Deimos is set to, and what is available in each."""
from piratepacer import GAME_ID as PIRATE, GAME_NAME as PIRATE_NAME

WIZARD = "wizard101"
GAMES = {WIZARD: "Wizard101", PIRATE: PIRATE_NAME}

# The Discord application each game is shown as; its name follows "Playing".
DISCORD_APPS = {WIZARD: 1000159655357587566, PIRATE: 1586076163992719473}

# Hotkey manager actions that exist in only one of the games.
WIZARD_ACTIONS = {
    "toggle_auto_pet", "friend_tp",
}
PIRATE_ACTIONS = {"toggle_combat_speedup", "toggle_auto_chest", "toggle_auto_wisps"}

# Settings that only matter to one of the games.
WIZARD_SETTINGS = {
    "buy_potions", "auto_puzzle",
    "use_team_up", "client_to_follow",
    "client_to_boost", "friend_teleport", "gear_switching_in_solo_zones", "hitter_client",
    "ignore_pet_level_up", "only_play_dance_game",
    "kill_minions_first", "automatic_team_based_combat", "discard_duplicate_cards",
    "chained_teleport",
}
PIRATE_SETTINGS = {"combat_speedup", "use_wounded_companions", "pick_companions", "pick_powers"}


def valid(game) -> str:
    return game if game in GAMES else WIZARD


def has_action(game: str, action_id: str) -> bool:
    return action_id not in (WIZARD_ACTIONS if game == PIRATE else PIRATE_ACTIONS)


def has_setting(game: str, key: str) -> bool:
    return key not in (WIZARD_SETTINGS if game == PIRATE else PIRATE_SETTINGS)
