"""Headless checks for 1.19.0: 8 more rings at the ends of the branches, and a Christmas branch of 6 rings
(only for sale at Christmas, kept for good). Run: python test_v1190.py [screenshot_dir]"""
import os
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["DA_DATE"] = "2026-12-03"
import pygame  # noqa: E402

from purrfin import economy as E, winutil  # noqa: E402
from purrfin import ringtree as RT  # noqa: E402
from purrfin.data import PEARL_TREE, PEARL_TREE_BY_ID, FEASTS_BY_ID, VISITORS_BY_ID, DIVER  # noqa: E402
from purrfin.game import Game  # noqa: E402
from purrfin.tank import PopBubble  # noqa: E402

winutil.monitors = lambda: [dict(x=0, y=0, w=1920, h=1040, primary=True)]
pygame.init()
shots = sys.argv[1] if len(sys.argv) > 1 else None
ok = True
NEW = ["magpie", "hatchling", "sprout", "echo", "feastring", "cuddle", "storm", "treasure"]
XMAS = ["holly", "adventring", "sleighbell", "snowflake", "giftwrap", "northstar"]


def check(name, cond):
    global ok
    print(("PASS " if cond else "FAIL ") + name)
    ok &= bool(cond)


def new_game():
    g = Game(save_path=os.path.join(tempfile.mkdtemp(), "s.json"), fresh=True)
    g.apply_window(first=True)
    g.toasts.clear()
    g.tank.hour_override = 12
    return g


def shot(g, name):
    if shots:
        os.makedirs(shots, exist_ok=True)
        g.toasts.clear()
        g.update(0.05)
        g.draw()
        pygame.image.save(g.screen.subsurface(g.ui.panel_rect), os.path.join(shots, name + ".png"))


check("8 new rings and 6 Christmas rings", all(i in PEARL_TREE_BY_ID for i in NEW + XMAS) and len(PEARL_TREE) == 56)
check("ids are all different", len({n["id"] for n in PEARL_TREE}) == len(PEARL_TREE))
check("names are all different", len({n["name"] for n in PEARL_TREE}) == len(PEARL_TREE))
check("the Christmas rings are their own branch", all(RT.branch_of(i) == "holly" for i in XMAS))
check("the new normal rings hang off the old branches", all(RT.branch_of(i) != "holly" for i in NEW))
check("each new ring is hidden until the one before it is bought",
      all(not E.tree_visible(E.new_state(), i) for i in NEW + XMAS if i != "holly"))
check("the Christmas branch starts visible", E.tree_visible(E.new_state(), "holly"))

# ---- Christmas: buyable only in season, kept after
s = E.new_state()
s["pearls"] = 500
check("at Christmas you can buy the Holly Ring", E.tree_state(s, "holly") == "ok" and E.tree_buy(s, "holly"))
os.environ["DA_DATE"] = "2027-03-01"
check("in March you can't", E.tree_state(s, "holly") == "season" and not E.tree_buy(s, "holly"))
check("but the one you bought still counts", E.tlv(s, "holly") == 1 and abs(E.present_mult(s) - 1.3) < 1e-9)
kept = E.new_state(keep=s)
check("and survives a Spawning Season", E.tlv(kept, "holly") == 1)
os.environ["DA_DATE"] = "2026-12-03"

# ---- each effect
s = E.new_state()
s["tree"] = {"adventring": 1}
a1 = E.advent_reward(s, 5)
s["tree"] = {}
check("Advent Ring: doors +50%", abs(a1 / E.advent_reward(s, 5) - 1.5) < 1e-9)
w0 = dict(E.event_kinds(s))["sleigh"]
s["tree"] = {"sleighbell": 2}
check("Sleigh Bell Ring: the sleigh comes more often", dict(E.event_kinds(s))["sleigh"] > w0)
s["tree"] = {"feastring": 2}
check("Feast Ring: feasts last longer", E.feast_bites(s, FEASTS_BY_ID["cookies"]) > FEASTS_BY_ID["cookies"]["bites"])
s["tree"] = {"sprout": 2, "headstart": 1}
check("Sprout Ring: new seasons start with Plants", E.new_state(keep=s)["upgrades"].get("plants") == 4)
s = E.new_state()
s["fish"].append(dict(sp="candycane", uid=50, lv=1, xp=0, full=100, happy=100, name="", shiny=False))
r0 = E.fish_rate(s, s["fish"][-1]) if hasattr(E, "fish_rate") else E.income(s)
s["tree"] = {"northstar": 1}
r1 = E.fish_rate(s, s["fish"][-1]) if hasattr(E, "fish_rate") else E.income(s)
check("North Star Ring: holiday catfish earn more", r1 > r0)
s = E.new_state()
baby = s["fish"][0]
E.start_growing(baby)
E.tick_growth(s, 10)
slow = baby["grow"]
E.start_growing(baby)
s["tree"] = {"hatchling": 3}
E.tick_growth(s, 10)
check("Hatchling Ring: babies grow up faster", baby["grow"] < slow)

g = new_game()
s = g.state
s["theme"] = "winter"
m0 = g.pop_mult(PopBubble(0, 0))
s["tree"]["snowflake"] = 2
check("Snowflake Ring: snowflakes worth more", abs(g.pop_mult(PopBubble(0, 0)) / m0 - 1.5) < 1e-9)
s["tree"]["sleighbell"] = 2
g.tank.start_sleigh()
check("Sleigh Bell Ring: more presents per sleigh", g.tank.sleigh["left"] == 7)
g.tank.sleigh = None
s["tree"]["storm"] = 2
g.start_event("storm")
check("Storm Ring: storms last longer", s["buffs"]["storm"] == 20.0 * 1.5)
s["buffs"].clear()
before = s["bubbles"]
p = PopBubble(30, 20)
g.tank.pops.append(p)
s["tree"]["echo"] = 0
g.auto_pop(p)
plain = s["bubbles"] - before
s["tree"]["echo"] = 4
before = s["bubbles"]
g.auto_pop(p)
check("Echo Ring: bubbles at the surface pay more", abs((s["bubbles"] - before) / plain - 1.6) < 1e-6)
import random  # noqa: E402
s["tree"]["treasure"] = 3
eggs = s.get("mystery", 0)
random.seed(1)
got = 0
for _ in range(200):
    g.tank.spawn_visitor(DIVER)
    m = s.get("mystery", 0)
    g.catch_visitor()
    got += s.get("mystery", 0) > m
check(f"Treasure Ring: the diver brings eggs more often ({got}/200, was about 100)", got > 120)
g.toasts.clear()

# ---- the tree screen
for n in PEARL_TREE:
    s["tree"][n["id"]] = max(1, s["tree"].get(n["id"], 0))
s["pearls"] = 99
g.ui.open_rings()
g.draw()
g.ui.rings.fit()
g.ui.rings.pan, g.ui.rings.goal = list(g.ui.rings.goal), None
g.ui.rings.sel = "northstar"
shot(g, "rings_christmas")
os.environ["DA_DATE"] = "2027-03-01"
s["tree"]["giftwrap"] = 1
g.ui.rings.sel = "giftwrap"
shot(g, "rings_offseason")
g.toasts.clear()
g.buy_tree("giftwrap")
check("off season the game says Christmas rings wait for Christmas",
      E.tlv(s, "giftwrap") == 1 and any("Christmas" in str(t) for t in g.toasts))
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
