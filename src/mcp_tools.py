"""Dependency-free MCP game tools. Read-only access plus validated delegation
to an injected async ``control`` callable; no Deimos/game imports here."""
import asyncio, json, math, sys

GAMES = ("wizard101", "pirate101")
_COORD = {"type": "number", "description": "Finite coordinate value."}

def _is_number(v):
    try: return math.isfinite(float(v))
    except (TypeError, ValueError): return False

def _schema(props, required=()):
    return {"type": "object", "properties": props, "required": list(required),
            "additionalProperties": False}
def _tool(name, desc, schema):
    return {"name": name, "description": desc, "inputSchema": schema}

class GameTools:
    def __init__(self, clients, control):
        self._clients = clients; self._control = control
        self._locks = {g: asyncio.Lock() for g in GAMES}
        game = {"game": {"type": "string", "enum": list(GAMES), "description": "Required: 'wizard101' or 'pirate101'."}}
        pid = {"pid": {"type": "integer", "description": "Required exact process_id of a hooked client in this game."}}
        self.tools = [
            _tool("list_clients", "List already-hooked clients for game (pid=process_id, title). Read-only; no hook is created.",
                  _schema(game, ("game",))),
            _tool("status", "Per-pid status: zone_name, combat (Pirate in_combat / Wizard in_battle), position XYZ. Read-only.",
                  _schema({**game, **pid}, ("game", "pid"))),
            _tool("read_ui", "Bounded UI text scan for one pid, optional text/path filter. Password fields are redacted. Read-only.",
                  _schema({**game, **pid,
                           "filter": {"type": "string", "description": "Optional substring matched against text or path/name."},
                           "max_results": {"type": "integer", "description": "1-500, default 100."},
                           "max_depth": {"type": "integer", "description": "0-16, default 8 (Wizard tree walk)."}},
                          ("game", "pid"))),
            _tool("quest_objective", "Per-pid current quest objective preserving actual wording/progress, with source; explicit unavailable if none. Includes structured metadata and quest arrow position when available. Read-only.",
                  _schema({**game, **pid}, ("game", "pid"))),
            _tool("hook_status", "Source-only (not sys.frozen) diagnostics for one pid: installed hook names. No eval/memory/arbitrary dispatch. Read-only.",
                  _schema({**game, **pid}, ("game", "pid"))),
            _tool("teleport", "Per-pid teleport via control. Finite x/y/z required, yaw optional finite. Mutating; serialized per game.",
                  _schema({**game, **pid, "x": _COORD, "y": _COORD, "z": _COORD,
                           "yaw": {"type": "number", "description": "Optional finite yaw."}}, ("game", "pid", "x", "y", "z"))),
            _tool("hotkey", "Per-pid hotkey via control: interact, quest_teleport, or xyz_sync. Mutating; serialized per game.",
                  _schema({**game, **pid, "action": {"type": "string", "enum": ["interact", "quest_teleport", "xyz_sync"]}}, ("game", "pid", "action"))),
            _tool("automation", "Game-wide automation via control (client=None). action combat/questing/dialogue/sigil/speed/potions with required enabled boolean. Mutating; serialized per game.",
                  _schema({**game, "action": {"type": "string", "enum": ["combat", "questing", "dialogue", "sigil", "speed", "potions"]},
                           "enabled": {"type": "boolean"}}, ("game", "action", "enabled"))),
            _tool("automation_status", "Game-wide automation status via control (client=None). Read-only delegation.",
                  _schema(game, ("game",))),
            _tool("set_playstyle", "Game-wide set playstyle text via control (client=None). Mutating; serialized per game.",
                  _schema({**game, "text": {"type": "string", "description": "Playstyle text (non-empty)."}}, ("game", "text"))),
            _tool("start_bot", "Wizard101 only, game-wide: start bot with text via control (client=None; text <= 32768 chars). Standard lines use the basic allowlist; Expert Mode requires first line '###deimos_expertmode' with a non-empty body and bypasses the basic allowlist, compiled via the VM before starting. No Python exec or web requests. Mutating; serialized per game.",
                  _schema({**game, "text": {"type": "string", "description": "Bot text, 1-32768 chars."}}, ("game", "text"))),
            _tool("stop_bot", "Wizard101 only, game-wide: stop bot via control (client=None). Mutating; serialized per game.",
                  _schema(game, ("game",))),
        ]
        if getattr(sys, "frozen", False):
            self.tools = [t for t in self.tools if t["name"] != "hook_status"]
        self._by_name = {t["name"]: t for t in self.tools}

    # ---- validation ----
    def _validate(self, name, args):
        spec = self._by_name.get(name)
        if spec is None: raise ValueError(f"unknown tool: {name!r}")
        if not isinstance(args, dict): raise ValueError("args must be an object")
        props, req = spec["inputSchema"]["properties"], spec["inputSchema"]["required"]
        unknown = set(args) - set(props)
        if unknown: raise ValueError(f"unknown argument(s): {sorted(unknown)}")
        missing = [k for k in req if k not in args]
        if missing: raise ValueError(f"missing required argument(s): {missing}")
        for k, v in args.items():
            t = props[k].get("type")
            if t == "string" and (not isinstance(v, str)): raise ValueError(f"{k} must be a string")
            if t == "integer" and (isinstance(v, bool) or not isinstance(v, int)): raise ValueError(f"{k} must be an integer")
            if t == "number" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)): raise ValueError(f"{k} must be a finite number")
            if t == "boolean" and not isinstance(v, bool): raise ValueError(f"{k} must be a boolean")
            if "enum" in props[k] and v not in props[k]["enum"]: raise ValueError(f"{k} must be one of {props[k]['enum']}")
        if "game" in args and args["game"] not in GAMES: raise ValueError("game must be 'wizard101' or 'pirate101'")
        if "pid" in args and args["pid"] <= 0: raise ValueError("pid must be a positive integer")
        if "max_depth" in args and not 0 <= args["max_depth"] <= 16: raise ValueError("max_depth must be 0-16")
        if "max_results" in args and not 1 <= args["max_results"] <= 500: raise ValueError("max_results must be 1-500")
        if name == "set_playstyle" and not args["text"].strip(): raise ValueError("text must be non-empty")
        if name == "start_bot":
            if args["game"] != "wizard101": raise ValueError("start_bot is wizard101 only")
            if not 1 <= len(args["text"]) <= 32768: raise ValueError("text must be 1-32768 characters")
            self._validate_bot_text(args["text"])
        if name == "stop_bot" and args["game"] != "wizard101": raise ValueError("stop_bot is wizard101 only")
        return args

    @staticmethod
    def _validate_bot_text(text):
        import re
        lines = text.splitlines()
        if lines and lines[0].strip() == "###deimos_expertmode":
            if not "\n".join(lines[1:]).strip(): raise ValueError("expert mode requires a non-empty body")
            return
        if "###deimos_expertmode" in text.lower(): raise ValueError("expert mode marker must be the first line")
        actions = {"teleport","tp","setpos","walkto","goto","sendkey","press","presskey",
            "waitfordialog","waitfordialogue","waitforbattle","waitforcombat",
            "waitforzonechange","wait_for_zone_change","waitforfree","usepotion",
            "buypotions","refillpotions","buypots","refillpots","logoutandin","relog",
            "click","clickwindow","waitforwindow","waitforpath","friendtp","friendteleport",
            "entitytp","entityteleport","tozone","to_zone"}
        banned = {"webpage","pull","embed","eval","exec","python","import","open","read","write","delete","kill","killbot","stop","stopbot","end","exit"}
        selector = re.compile(r"^(mass|except)?[a-z]*\d+(:[a-z]*\d+)*$", re.I)
        for line in text.splitlines():
            if not line.strip(): raise ValueError("bot text must not contain blank lines")
            if "://" in line or "www." in line.lower() or any(c in line for c in ";|&`$><\\"): raise ValueError(f"disallowed bot line: {line!r}")
            parts = line.replace(",", " ").split()
            if not parts or parts[0].lower() in banned: raise ValueError(f"disallowed bot line: {line!r}")
            if any(p.lower() in banned for p in parts[1:]): raise ValueError(f"disallowed bot line: {line!r}")
            if parts[0].lower() in ("sleep","wait","delay"):
                if len(parts) != 2 or not _is_number(parts[1]): raise ValueError(f"invalid sleep line: {line!r}")
            elif parts[0].lower() in ("log","debug","print"):
                pass
            elif selector.match(parts[0]) and len(parts) >= 2 and parts[1].lower() in actions:
                pass
            elif parts[0].lower() == "except" and len(parts) >= 3 and selector.match(parts[1]) and parts[2].lower() in actions:
                pass
            else: raise ValueError(f"disallowed bot line: {line!r}")
        return

    async def _maybe(self, v):
        return await v if asyncio.iscoroutine(v) or hasattr(v, "__await__") else v

    def _client_list(self, game):
        clients = self._clients(game)
        if not isinstance(clients, list): raise ValueError("clients(game) must return a list")
        return clients

    def _find(self, game, pid):
        for c in self._client_list(game):
            if getattr(c, "process_id", None) == pid: return c
        raise ValueError(f"no hooked {game} client with pid {pid}")

    @staticmethod
    def _xyz(v):
        if v is None: return None
        try: return {"x": float(v.x), "y": float(v.y), "z": float(v.z)}
        except Exception: raise ValueError("invalid XYZ from client")

    async def _delegate(self, name, game, client, args):
        async with self._locks[game]:
            result = await self._control(name, game, client, args)
            if isinstance(result, (dict, list, str, int, float, bool)) or result is None: return result
            return {"result": str(result)}

    async def call(self, name, args=None):
        args = self._validate(name, {} if args is None else args)
        game = args["game"]
        if name == "list_clients":
            out = []
            for c in self._client_list(game):
                out.append({"pid": getattr(c, "process_id", None),
                            "title": await self._maybe(getattr(c, "title", None)) if not isinstance(getattr(c, "title", None), str) else c.title})
            return {"game": game, "clients": out}
        client = self._find(game, args["pid"]) if "pid" in args else None
        if name == "status": return await self._status(game, client)
        if name == "read_ui": return await self._read_ui(game, client, args)
        if name == "quest_objective": return await self._quest(game, client)
        if name == "hook_status":
            if getattr(sys, "frozen", False): raise ValueError("hook_status is source-only (sys.frozen)")
            return self._hooks(game, client)
        # Delegated (validated) actions; pass only non-identifying args onward.
        fwd = {k: v for k, v in args.items() if k not in ("game", "pid")}
        return await self._delegate(name, game, client, fwd)

    async def _status(self, game, client):
        zone = await self._maybe(client.zone_name())
        combat = await self._maybe(client.in_combat() if game == "pirate101" else client.in_battle())
        if game == "pirate101": pos = self._xyz(await self._maybe(client.body_position()))
        else:
            body = await self._maybe(client.body); pos = self._xyz(await self._maybe(body.position()))
        return {"game": game, "pid": client.process_id, "zone_name": zone, "combat": bool(combat), "position": pos}

    def _hooks(self, game, client):
        if getattr(sys, "frozen", False): raise ValueError("hook_status is source-only (sys.frozen)")
        if game == "pirate101": names = sorted(getattr(client, "hooks", {}).keys())
        else:
            handler = getattr(client, "hook_handler", None)
            if handler is None: raise ValueError("client has no hook_handler")
            names = sorted(getattr(k, "__name__", str(k)) for k in handler._active_hooks.keys())
        return {"game": game, "pid": client.process_id, "hooks": names}

    @staticmethod
    def _is_password(name, cls):
        return "password" in (name or "").lower() or "password" in (cls or "").lower()
    @staticmethod
    def _redact(name, cls, text, subtree=False):
        if subtree or GameTools._is_password(name, cls): return "[redacted]"
        return text or ""
    @staticmethod
    def _strip_tags(text):
        import re
        return re.sub(r"<[^>]*>", "", text or "").strip()

    async def _read_ui(self, game, client, args):
        filt = (args.get("filter") or "").lower(); limit = args.get("max_results", 100); depth = args.get("max_depth", 8)
        entries = []; visits = 0; MAX_VISITS = 5000
        if game == "pirate101":
            stack = []; redacted_depth = None  # (depth,) of password ancestor
            for d, n, c, t in await self._maybe(client.window_tree(depth)):
                if visits >= MAX_VISITS: break
                visits += 1
                while stack and stack[-1][0] >= d: stack.pop()
                if redacted_depth is not None and d <= redacted_depth: redacted_depth = None
                in_redacted = redacted_depth is not None or self._is_password(n, c)
                if self._is_password(n, c): redacted_depth = d
                path = "/".join([str(x[1]) for x in stack] + [str(n)])
                entries.append({"path": path, "name": n, "class": c, "text": self._redact(n, c, t, in_redacted), "depth": d})
                stack.append((d, n))
        else:
            async def walk(node, d, path, in_redacted):
                nonlocal visits
                if visits >= MAX_VISITS or d > depth: return
                visits += 1
                n = await self._maybe(node.name()); c = await self._maybe(node.maybe_read_type_name())
                t = await self._maybe(node.maybe_text()); p = "/".join(path + [str(n)])
                child_redacted = in_redacted or self._is_password(n, c)
                entries.append({"path": p, "name": n, "class": c, "text": self._redact(n, c, t or "", child_redacted), "depth": d})
                for ch in await self._maybe(node.children()): await walk(ch, d + 1, path + [str(n)], child_redacted)
            await walk(await self._maybe(client.root_window), 0, [], False)
        if filt: entries = [e for e in entries if filt in (e["text"] or "").lower() or filt in e["path"].lower() or filt in (e["name"] or "").lower()]
        return {"game": game, "pid": args["pid"], "entries": entries[:limit], "count": min(len(entries), limit)}

    async def _quest(self, game, client):
        base = {"game": game, "pid": client.process_id, "available": False, "objective": None,
                "progress": None, "source": None, "metadata": {}, "arrow": None, "candidates": []}
        if game == "pirate101":
            try: goal = await self._maybe(client.quest_goal())
            except Exception: goal = None
            try: base["arrow"] = self._xyz(await self._maybe(client.quest_position()))
            except Exception: base["arrow"] = None
            # Actual UI text in QuestTracker/goal subtree; unlabeled children count.
            explicit, fallback, stack = [], [], []
            for d, n, c, t in await self._maybe(client.window_tree(16)):
                while stack and stack[-1][0] >= d: stack.pop()
                in_tracker = any("questtracker" in str(x[1]).lower().replace("_", "") for x in stack) or "questtracker" in (n or "").lower().replace("_", "")
                in_quest = in_tracker or any("quest" in str(x[1]).lower() or "goal" in str(x[1]).lower() for x in stack) or "quest" in (n or "").lower() or "goal" in (n or "").lower() or "quest" in (c or "").lower()
                if t and in_quest and not self._is_password(n, c):
                    txt = self._strip_tags(t)[:500]
                    if txt and ("goal" in (n or "").lower() or "objective" in (n or "").lower() or "goal" in (c or "").lower()):
                        if txt not in explicit: explicit.append(txt)
                    elif in_tracker and not ("title" in (n or "").lower() or "title" in (c or "").lower()):
                        if txt not in fallback: fallback.append(txt)
                stack.append((d, n))
            texts = explicit or fallback
            if len(texts) == 1: base.update(available=True, objective=texts[0], source="window_tree:quest_tracker")
            elif len(texts) > 1: base.update(candidates=texts[:10], source="window_tree:ambiguous")
            if goal is not None:
                base["metadata"] = {"quest_id": getattr(goal, "quest_id", None), "goal_id": getattr(goal, "goal_id", None),
                    "quest": getattr(goal, "quest", None), "name": getattr(goal, "name", None),
                    "type": str(getattr(getattr(goal, "type", None), "name", getattr(goal, "type", None))),
                    "zone": getattr(goal, "zone", None), "done": getattr(goal, "done", None),
                    "object_id": getattr(goal, "object_id", None), "enemy": getattr(goal, "enemy", "")}
            return base
        # Wizard: exact quest_name_path from src/paths.py, followed like src/utils.py.
        from src.paths import quest_name_path
        node = await self._maybe(client.root_window)
        for part in quest_name_path:
            found = None
            for ch in await self._maybe(node.children()):
                if await self._maybe(ch.name()) == part: found = ch; break
            if found is None: return base
            node = found
        text = self._strip_tags(await self._maybe(node.maybe_text()))[:500]
        if not text: return base
        try:
            base["arrow"] = self._xyz(await self._maybe(client.quest_position.position()))
        except Exception: pass
        return {**base, "available": True, "objective": text, "source": "quest_name_path"}

    def __repr__(self): return f"GameTools({len(self.tools)} tools)"
