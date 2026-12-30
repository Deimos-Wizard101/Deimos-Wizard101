import asyncio, unittest
from src.mcp_tools import GameTools

class XYZ:
    def __init__(s,x,y,z): s.x,s.y,s.z=x,y,z
class Pirate:
    process_id=101; title="Pirate"
    hooks={"player": object(), "quest": object()}
    async def zone_name(s): return "Port Royal"
    async def in_combat(s): return True
    async def body_position(s): return XYZ(1,2,3)
    async def quest_position(s): return XYZ(4,5,6)
    async def quest_goal(s):
        from types import SimpleNamespace
        return SimpleNamespace(quest_id=1, goal_id=2, quest="key1", name="goal1", type="PERSONA", zone="Z", done=False, object_id=9, enemy="")
    async def window_tree(s, max_depth=12): return [(0,"Root","",""),(1,"QuestTracker","Quest","Talk to the captain (1/2)"),(1,"PasswordField","","secret")]
class NestedPirate(Pirate):
    async def window_tree(s, max_depth=12): return [(0,"Root","",""),(1,"QuestTracker","Quest",""),(2,"","Title","Quest title only"),(2,"","Anonymous","Nested goal (2/4)"),(2,"PasswordField","","secret")]
class QPos:
    async def position(s): return XYZ(10,11,12)
class WNode:
    def __init__(s,name,children=(),text=""): s._n,s._c,s._t=name,list(children),text
    async def name(s): return s._n
    async def maybe_read_type_name(s): return "Window"
    async def maybe_text(s): return s._t
    async def children(s): return s._c
class Wizard:
    process_id=202; title="Wizard"
    def __init__(s):
        leaf=WNode("txtGoalName",text="<color>Defeat Malistaire (0/3)</color>")
        chain=leaf
        for part in reversed(["WorldView","windowHUD","QuestHelperHud","ElementWindow",""]):
            chain=WNode(part,[chain])
        s.root_window=WNode("Root",[chain])
    async def zone_name(s): return "Ravenwood"
    async def in_battle(s): return False
    @property
    def body(s): return s
    @property
    def quest_position(s): return QPos()
    async def position(s): return XYZ(7,8,9)

def make():
    calls=[]
    async def control(name,game,client,args):
        calls.append((name,game,client,args)); return {"ok":True,"name":name}
    wiz,pir=Wizard(),Pirate()
    tools=GameTools(lambda g: [wiz] if g=="wizard101" else [pir], control)
    return tools,calls,wiz,pir

class TestGameTools(unittest.IsolatedAsyncioTestCase):
    async def test_isolation_and_status(self):
        t,_,_,_=make()
        self.assertEqual((await t.call("list_clients",{"game":"pirate101"}))["clients"],[{"pid":101,"title":"Pirate"}])
        self.assertEqual(await t.call("status",{"game":"pirate101","pid":101}),
            {"game":"pirate101","pid":101,"zone_name":"Port Royal","combat":True,"position":{"x":1.0,"y":2.0,"z":3.0}})
        with self.assertRaises(ValueError): await t.call("status",{"game":"wizard101","pid":101})  # cross-game pid
    async def test_quest_wording_and_delegation(self):
        t,calls,_,_=make()
        q=await t.call("quest_objective",{"game":"pirate101","pid":101})
        self.assertEqual(q["objective"],"Talk to the captain (1/2)"); self.assertEqual(q["arrow"],{"x":4.0,"y":5.0,"z":6.0})
        self.assertEqual(q["metadata"]["quest"],"key1")
        w=await t.call("quest_objective",{"game":"wizard101","pid":202})
        self.assertEqual(w["objective"],"Defeat Malistaire (0/3)"); self.assertEqual(w["source"],"quest_name_path")
        self.assertEqual(w["arrow"],{"x":10.0,"y":11.0,"z":12.0})
        nested=GameTools(lambda g: [NestedPirate()], lambda *a: None)
        self.assertEqual((await nested.call("quest_objective",{"game":"pirate101","pid":101}))["objective"],"Nested goal (2/4)")
        import sys
        old=getattr(sys,"frozen",False); sys.frozen=True
        try: names=[t["name"] for t in GameTools(lambda g: [], lambda *a: None).tools]
        finally: sys.frozen=old
        self.assertNotIn("hook_status",names); self.assertNotIn("window_tree",names)
        r=await t.call("read_ui",{"game":"wizard101","pid":202,"filter":"GoalName","max_results":1})
        self.assertEqual(r["entries"][0]["name"],"txtGoalName"); self.assertEqual(r["count"],1)
        await t.call("automation",{"game":"wizard101","action":"combat","enabled":True})
        self.assertEqual(calls[-1][:3],("automation","wizard101",None))
    async def test_validation(self):
        t,_,_,_=make()
        for bad in [("status",{"game":"wizard101","pid":True}),("teleport",{"game":"wizard101","pid":202,"x":1,"y":2,"z":float("nan")}),
                    ("start_bot",{"game":"pirate101","text":"x"}),("unknown",{}),("status",{"game":"wizard101","pid":202,"extra":1}),
                    ("automation",{"game":"wizard101","action":"combat","enabled":1})]:
            with self.assertRaises(ValueError,msg=str(bad)): await t.call(*bad)
    async def test_start_bot_validation(self):
        t,calls,_,_=make()
        await t.call("start_bot",{"game":"wizard101","text":"p1 tp quest\nsleep 1"})
        self.assertEqual(calls[-1],("start_bot","wizard101",None,{"text":"p1 tp quest\nsleep 1"}))
        await t.call("start_bot",{"game":"wizard101","text":"###deimos_expertmode\np1 tp quest"})
        self.assertEqual(calls[-1],("start_bot","wizard101",None,{"text":"###deimos_expertmode\np1 tp quest"}))
        for bad in ["", "webpage http://example.invalid/x", "###deimos_expertmode",
                    "###deimos_expertmode\n   ", "p1 tp quest; eval(1)", "p1 tp quest\n\nsleep 1", "eval(1)", "import os", "p1 unknowncmd", "webpage example", "p1 tp http://example.invalid/x"]:
            with self.assertRaises(ValueError,msg=bad): await t.call("start_bot",{"game":"wizard101","text":bad})
        self.assertEqual(len(calls),2)  # invalid rejected before delegation
    async def test_read_ui_redaction(self):
        t,_,_,_=make()
        r=await t.call("read_ui",{"game":"pirate101","pid":101,"filter":"password"})
        self.assertEqual(r["entries"][0]["text"],"[redacted]")

if __name__=="__main__": unittest.main()
