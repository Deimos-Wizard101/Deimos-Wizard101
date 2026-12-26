"""Sum up the Pirate101 fights Auto Combat recorded: python scripts/pirate_fight_report.py [file]"""
import json
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

EARLY = 3  # turns; a power that comes later rarely decides a fight


def read(path) -> list:
    fights = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            entry = json.loads(line)
            fight = fights.setdefault(entry["fight"], {"start": {}, "turns": [], "blows": [], "end": None})
            if entry["event"] == "turn":
                fight["turns"].append(entry)
            elif entry["event"] == "blows":
                fight["blows"].append(entry)
            else:
                fight[entry["event"]] = entry
    return list(fights.values())


def report(fights: list) -> list:
    """The report's lines."""
    results, strategies = Counter(), defaultdict(Counter)
    lengths = []
    companions = defaultdict(lambda: [0, 0, 0])  # name -> fights, survived, won
    powers = defaultdict(lambda: [0, 0.0, 0.0])  # name -> uses, expected, dealt
    for fight in fights:
        end = fight["end"]
        result = end["result"] if end else "unfinished"
        results[result] += 1
        strategies[fight["start"].get("strategy", "")][result] += 1
        if end and not fight["start"].get("partial"):
            lengths.append(end["turns"])
        units = {unit["unit"]: unit for turn in fight["turns"] for unit in turn["new"]}
        for number, unit in units.items():
            if end and unit["rank"] in ("companion", "mercenary") and unit["commanded"]:
                row = companions[unit["name"]]
                row[0] += 1
                row[1] += end["health"].get(str(number), 0) > 0
                row[2] += result == "won"
        states = [turn["health"] for turn in fight["turns"]] + ([end["health"]] if end else [])
        for turn, after in zip(fight["turns"], states[1:]):
            targeted = Counter(number for order in turn["orders"] for number in order["expected"])
            for order in turn["orders"]:
                # Only where nobody else was sent to share the credit.
                if order["expected"] and all(targeted[number] == 1 for number in order["expected"]):
                    row = powers[order["do"]]
                    row[0] += 1
                    for number, (_, expected) in order["expected"].items():
                        left = turn["health"].get(number, 0)
                        row[1] += min(expected, left)
                        row[2] += max(0, left - after.get(number, 0))
    lines = [f"{len(fights)} fights: " + ", ".join(f"{count} {name}" for name, count in results.most_common())]
    if lengths:
        lines.append(f"{sum(lengths) / len(lengths):.1f} turns on average")
    if len(strategies) > 1:
        lines += ["", "By version of the strategy:"]
        lines += [f"  {name or 'unknown':10} " + ", ".join(f"{n} {result}" for result, n in counts.most_common())
                  for name, counts in strategies.items()]
    if companions:
        lines += ["", f"{'Companion':28}{'fights':>8}{'survived':>10}{'won':>6}"]
        lines += [f"{name:28}{n:8}{alive / n:10.0%}{won / n:6.0%}"
                  for name, (n, alive, won) in sorted(companions.items(), key=lambda item: -item[1][0])]
    if powers:
        lines += ["", "Health its targets lost by the next turn, reactions and everything else included:",
                  f"{'Attack':28}{'uses':>8}{'expected':>10}{'lost':>8}"]
        lines += [f"{name:28}{n:8}{expected / n:10.0f}{dealt / n:8.0f}"
                  for name, (n, expected, dealt) in sorted(powers.items(), key=lambda item: -item[1][0])]
    return lines


def blows(fights: list) -> list:
    """What the enemies' hits did. A kind of hit is the game's own number for it."""
    hits = defaultdict(lambda: defaultdict(list))  # (enemy, ability) -> kind of hit -> damage
    for fight in fights:
        units = {unit["unit"]: unit for turn in fight["turns"] for unit in turn["new"]}
        for entry in fight["blows"]:
            for kind, who, *rest in entry["blows"]:
                if kind == "hit" and who in units and not units[who]["ours"]:
                    _, ability, damage, _, _, result, *_ = rest
                    hits[units[who]["name"], ability][result].append(damage)
    if not hits:
        return []
    return ["", "Enemies' hits, by ability: kind of hit x times, average damage"] + [
        f"  {name:28}{ability:8}  " + ", ".join(f"{result}x{len(d)} {sum(d) / len(d):.0f}" for result, d in sorted(kinds.items()))
        for (name, ability), kinds in sorted(hits.items(), key=lambda item: -sum(map(len, item[1].values())))]


def slots(fights: list) -> list:
    """How often each slot of the powers list came up in the first turns, by the list's length."""
    seen, dealt = defaultdict(Counter), Counter()
    for fight in fights:
        turns = [turn for turn in fight["turns"] if "hand" in turn]
        if not {turn["turn"] for turn in turns}.issuperset(range(1, EARLY + 1)):
            continue
        early = {power for turn in turns if turn["turn"] <= EARLY for power in turn["hand"]}
        deck = turns[0]["deck"]
        dealt[len(deck)] += 1
        seen[len(deck)].update(slot for slot, power in enumerate(deck) if power in early)
    return ["", f"Power slots in hand within the first {EARLY} turns, by number of powers:"] + [
        f"  {length} powers, {count} fights: " + " ".join(f"{seen[length][slot] / count:.0%}" for slot in range(length))
        for length, count in sorted(dealt.items())]


if __name__ == "__main__":
    from src import app_dirs
    file = Path(sys.argv[1]) if len(sys.argv) > 1 else app_dirs.data_dir() / "pirate101_fights.jsonl"
    fights = read(file)
    print("\n".join(report(fights) + blows(fights) + slots(fights)))
