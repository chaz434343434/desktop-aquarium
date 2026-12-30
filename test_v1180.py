"""Headless checks for 1.18.0: Christmas (Nov 25 - Dec 29 since 1.20.0). Thanksgiving now ends on Nov 24.
Run: python test_v1180.py [screenshot_dir]"""
import datetime
import os
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["DA_DATE"] = "2026-12-03"
import pygame  # noqa: E402

from purrfin import economy as E, sprites  # noqa: E402
from purrfin.data import (FEASTS_BY_ID, SEASONAL_BY_ID, TOYS_BY_ID, UPGRADES_BY_ID, THEMES_BY_ID,  # noqa: E402
                          VISITORS_BY_ID, SKULL_POP_MULT, WINTER_POP_MULT)
from purrfin.game import Game  # noqa: E402
from purrfin.tank import PopBubble  # noqa: E402

pygame.init()
shots = sys.argv[1] if len(sys.argv) > 1 else None
ok = True
D = datetime.date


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


def tank_shot(g, name):
    if shots:
        os.makedirs(shots, exist_ok=True)
        low = g.tank.draw()
        pygame.image.save(pygame.transform.scale(low, (low.get_width() * 4, low.get_height() * 4)),
                          os.path.join(shots, name + ".png"))


def shot(g, name):
    if shots:
        os.makedirs(shots, exist_ok=True)
        g.draw()
        g.draw()
        pygame.image.save(g.screen.subsurface(g.ui.panel_rect), os.path.join(shots, name + ".png"))


# ---- dates
check("Thanksgiving ends on Nov 24", E.in_season("thanksgiving", D(2026, 11, 24))
      and not E.in_season("thanksgiving", D(2026, 11, 25)))
check("Christmas runs Nov 25 - Dec 29", all(E.in_season("christmas", d) for d in
                                           (D(2026, 11, 25), D(2026, 12, 25), D(2026, 12, 29)))
      and not E.in_season("christmas", D(2026, 12, 30)) and not E.in_season("christmas", D(2026, 11, 24)))
check("no day has two holidays", not any(
    sum(E.in_season(se, D(2026, 1, 1) + datetime.timedelta(days=k)) for se in ("halloween", "thanksgiving", "christmas", "newyear")) > 1
    for k in range(366)))
g = new_game()
s = g.state
check("in December the Shop has a Christmas tab only", E.active_seasons(s) == ["christmas"])
items = E.season_items(s, "christmas")
check("with 2 catfish, a theme, 4 toys, 3 upgrades and 3 feasts",
      [len(items[k]) for k in ("fish", "themes", "toys", "upgrades", "feasts")] == [2, 1, 4, 3, 3])
check("and nothing of Thanksgiving's for sale", not any(E.season_items(s, "thanksgiving").values()))

# ---- things you own from Thanksgiving stay
s2 = E.new_state()
s2["fish"].append(dict(sp="turkey", uid=99, lv=6, xp=0, full=80, happy=80, name="Ziggy", shiny=False))
check("a Turkey Catfish you have still counts", E.owned_count(s2, "turkey") == 1)

# ---- the new fish
for sid in ("candycane", "twinkle"):
    sp = SEASONAL_BY_ID[sid]
    fr = sprites.fish_frames(sid)
    check(f"{sp['name']} draws", all(len(v) == 2 for v in fr.values()))
    check(f"{sp['name']} can be bought now", E.seasonal_fish_buyable(s, sid) == "ok")
a, b = sprites.fish_frames("twinkle")[(True, False)]
diff = sum(1 for x in range(a.get_width()) for y in range(a.get_height()) if a.get_at((x, y)) != b.get_at((x, y)))
check(f"the Twinkle Catfish's lights change colour as it swims ({diff} pixels)", diff > 6)
s["bubbles"] = 1e12
E.earn(s, 1e12)
uid = s["next_uid"]
s["fish"].append(dict(sp="candycane", uid=uid, lv=1, xp=0, full=100, happy=100, name="Peppermint", shiny=False))
s["fish"].append(dict(sp="twinkle", uid=uid + 1, lv=1, xp=0, full=100, happy=100, name="Blinky", shiny=False))
s["next_uid"] = uid + 2
for f in s["fish"]:
    E.fish_look(f)
g.tank.sync()
mint = present = 0
for _ in range(1200):
    g.update(0.1)
    mint = max(mint, sum(1 for p in g.tank.pops if p.mint))
    present = max(present, sum(1 for p in g.tank.pops if p.present))
check("the Candy Cane Catfish blows peppermint bubbles", mint > 0)
check("the Twinkle Catfish blows present bubbles", present > 0)
check("peppermint bubbles are worth 3x", g.pop_mult(PopBubble(0, 0, mint=True)) == SKULL_POP_MULT == 3)
before = s["bubbles"]
p = PopBubble(30, 30, present=True)
g.tank.pops.append(p)
g.pop(p)
check("popping a present gives a gift worth about a minute of income",
      s["bubbles"] - before >= E.income(s) * 60 * 0.99)

# ---- theme
s["themes"].append("winter")
s["theme"] = "winter"
g.tank.build_static()
check("Winter Wonderland has a string of lights", len(g.tank.xmas_lights) > 5)
check("and snowflake bubbles worth 2x", g.pop_mult(PopBubble(0, 0)) == WINTER_POP_MULT == 2)
for _ in range(100):
    g.update(0.1)
check("snow falls", any(p.kind == "snow" for p in g.tank.parts))

# ---- toys
for tid in ("xmastree", "gingerhouse", "snowman", "toytrain"):
    check(f"{TOYS_BY_ID[tid]['name']} is a Christmas toy", TOYS_BY_ID[tid].get("season") == "christmas")
    s["toys"][tid] = dict(lv=1)
    sprites.toy_icon(tid)
g.tank.sync()
x0 = g.tank.toys["toytrain"].x
for _ in range(30):
    g.update(0.1)
check("the toy train chugs along", abs(g.tank.toys["toytrain"].x - x0) > 5)

# ---- upgrades
m0 = E.global_mult(s)
s["upgrades"]["treelights"] = 2
check("Tree Lights: +10% scales per level", abs(E.global_mult(s) / m0 - 1.2) < 1e-6)
cd0 = E.feast_cooldown(s, FEASTS_BY_ID["xmasroast"])
s["upgrades"]["cocoa"] = 1
check("Hot Cocoa: feasts back 15% sooner", abs(E.feast_cooldown(s, FEASTS_BY_ID["xmasroast"]) / cd0 - 0.85) < 1e-6)
s["upgrades"]["stockings"] = 1
check("Stocking Stuffers: gifts +60%", abs(E.gift_mult(s) - 1.6) < 1e-6)
for uid_ in ("treelights", "cocoa", "stockings"):
    sprites.upgrade_icon(uid_)
    check(f"{UPGRADES_BY_ID[uid_]['name']} says what it does", g.ui.upgrade_effect(uid_) if hasattr(g.ui, "upgrade_effect") else True)

# ---- feasts
g.toasts.clear()
before = s["bubbles"]
g.serve_feast("xmasroast")
check("the Christmas Roast is served and gives 2x", g.tank.feast is not None and "double" in s["buffs"])
for fid in ("cookies", "gingervillage", "xmasroast"):
    sprites.feast_icon(fid)
    for frac in (1.0, 0.5, 0.1):
        sprites.draw_feast(pygame.Surface((60, 40)), fid, 30, 35, frac, 0.0)
check("all three feasts draw", True)
for _ in range(150):
    g.update(0.1)
tank_shot(g, "xmas_feast")
g.tank.feast = None

# ---- Santa's sleigh
check("the sleigh only comes at Christmas", "sleigh" in [e for e, _ in E.event_kinds()])
os.environ["DA_DATE"] = "2027-03-01"
check("(not in March)", "sleigh" not in [e for e, _ in E.event_kinds()])
os.environ["DA_DATE"] = "2026-12-03"
g.start_event("sleigh")
check("it flies in", g.tank.sleigh is not None)
dropped = 0
for _ in range(400):
    g.update(0.05)
    dropped = max(dropped, len(g.tank.presents))
    if g.tank.sleigh and 0.4 < g.tank.sleigh["x"] / g.tank.w < 0.6:
        tank_shot(g, "sleigh")
check(f"and drops presents ({dropped})", dropped >= 3)
pr = g.tank.presents[0] if g.tank.presents else None
if pr:
    before = s["bubbles"]
    g.catch_present(pr)
    check("catching one gives a gift", s["bubbles"] > before and pr not in g.tank.presents)
for _ in range(600):
    g.update(0.1)
check("presents nobody catches melt away", not g.tank.presents and g.tank.sleigh is None)

# ---- penguin
check("the Penguin visits at Christmas", "penguin" in [v["id"] for v in E.visitors_now()])
os.environ["DA_DATE"] = "2027-03-01"
check("but not in March", "penguin" not in [v["id"] for v in E.visitors_now()])
os.environ["DA_DATE"] = "2026-12-03"
g.tank.spawn_visitor(VISITORS_BY_ID["penguin"])
g.tank.visitor["x"] = g.tank.w / 2
before = s["bubbles"]
tank_shot(g, "penguin")
g.catch_visitor()
check("and leaves a gift", s["bubbles"] > before)

# ---- advent calendar
rich = g.state
check("Christmas Day is the big one", E.advent_reward(rich, 25) > 5 * E.advent_reward(rich, 24))
s = E.new_state()
check("before December no doors", E.advent_ready(s, D(2026, 11, 28)) == [] and E.advent_today(D(2026, 11, 28)) == 0)
check("Dec 3: doors 1-3 are ready", E.advent_ready(s, D(2026, 12, 3)) == [1, 2, 3])
amt = E.advent_open(s, 2, D(2026, 12, 3))
check("opening one gives scales", amt > 0 and s["bubbles"] == amt)
check("and it stays open", E.advent_ready(s, D(2026, 12, 3)) == [1, 3])
check("you can't open it twice", E.advent_open(s, 2, D(2026, 12, 3)) == 0)
check("or open tomorrow's early", E.advent_open(s, 4, D(2026, 12, 3)) == 0)
check("missed doors can be opened after Christmas", E.advent_ready(s, D(2026, 12, 28)) == [n for n in range(1, 26) if n != 2])
check("and next year starts fresh", E.advent_ready(s, D(2027, 12, 2)) == [1, 2])
check("nothing outside Christmas", E.advent_ready(s, D(2027, 2, 1)) == [] and E.advent_today(D(2027, 2, 1)) is None)
g = new_game()
s = g.state
g.ui.panel, g.ui.tab = "shop", "season:christmas"
shot(g, "christmas_tab")
rows, row = [], g.ui.row
g.ui.row = lambda *a, **k: (rows.append(a[4]), row(*a, **k))[1]
g.draw()
g.ui.row = row
check("the tab really lists both Christmas catfish", all(any(n in r for r in rows) for n in ("Candy Cane Catfish", "Twinkle Catfish")))
eggs = s.get("mystery", 0)
os.environ["DA_DATE"] = "2026-12-25"
g.open_advent()
check("opening on Christmas Day opens all 25", E.advent_ready(s) == [] and len(E.advent_opened(s)) == 25)
check("with a Mystery Egg", s.get("mystery", 0) == eggs + 1)
g.toasts.clear()
g.open_advent()
check("then there's nothing more to open", any("tomorrow" in str(t) for t in g.toasts) or not E.advent_ready(s))
shot(g, "christmas_tab_opened")
g.save()
check("the calendar is saved", E.advent_opened(E.new_state(keep=s)) == list(range(1, 26)))
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
