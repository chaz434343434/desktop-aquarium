"""Headless checks for 1.20.0: New Year's, on December 30 and 31 of 2026 only. Christmas now ends on Dec 29.
Run: python test_v1200.py [screenshot_dir]"""
import datetime
import os
import sys
import tempfile

os.environ["SDL_VIDEODRIVER"] = "dummy"
os.environ["SDL_AUDIODRIVER"] = "dummy"
os.environ["DA_DATE"] = "2026-12-30"
import pygame  # noqa: E402

from purrfin import economy as E, sprites  # noqa: E402
from purrfin.data import FEASTS_BY_ID, SEASONAL_BY_ID, TOYS_BY_ID, FIREWORKS  # noqa: E402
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
on = [d for d in (D(2026, 1, 1) + datetime.timedelta(days=k) for k in range(1200)) if E.in_season("newyear", d)]
check("New Year's is on December 30 and 31, 2026 and never again", on == [D(2026, 12, 30), D(2026, 12, 31)])
check("Christmas is over by then", not E.in_season("christmas", D(2026, 12, 30)) and not E.in_season("christmas", D(2027, 1, 2)))
check("and comes back next year", E.in_season("christmas", D(2027, 12, 1)))
g = new_game()
s = g.state
check("the game says it's on", any("New Year's is on" in t[0] for t in g.toasts))
g.toasts.clear()
check("the Shop has a New Year's tab only", E.active_seasons(s) == ["newyear"])
items = E.season_items(s, "newyear")
check("with 3 catfish (the Twinkle Catfish too), a theme, 4 toys, 2 upgrades and 2 feasts",
      [len(items[k]) for k in ("fish", "themes", "toys", "upgrades", "feasts")] == [3, 1, 4, 2, 2]
      and "twinkle" in [f["id"] for f in items["fish"]])
check("no sleigh or penguin any more", "sleigh" not in [e for e, _ in E.event_kinds()]
      and "penguin" not in [v["id"] for v in E.visitors_now()])
os.environ["DA_DATE"] = "2026-12-31T23:59:59"
check("still on one second before midnight", E.active_seasons(s) == ["newyear"] and E.newyear_left() == 1)
os.environ["DA_DATE"] = "2027-01-01T00:00:00"
check("over at midnight", E.active_seasons(s) == [] and E.newyear_left() is None
      and "fireworks" not in [e for e, _ in E.event_kinds()])
check("nor is the Twinkle Catfish, until Christmas", E.seasonal_fish_buyable(s, "twinkle") == "season"
      and "twinkle" not in [f["id"] for f in E.season_items(s, "christmas")["fish"]])
check("nothing for sale after it", not any(E.season_items(s, "newyear").values()))
os.environ["DA_DATE"] = "2026-12-30"

# ---- the tab lists everything
g.ui.panel, g.ui.tab = "shop", "season:newyear"
rows, row = [], g.ui.row
g.ui.row = lambda *a, **k: (rows.append(a[4]), row(*a, **k))[1]
g.draw()
g.draw()
g.ui.row = row
missing = [i["name"] for part in items.values() for i in part if not any(i["name"] in r for r in rows)]
check(f"the tab lists all of it {missing or ''}", not missing)
shot(g, "newyear_tab")

# ---- buying, using, drawing
s["bubbles"] = 1e12
E.earn(s, 1e12)
s["upgrades"]["tank"] = 5
g.apply_window()
for sid in ("firework", "disco", "twinkle"):
    a, b = sprites.fish_frames(sid)[(True, False)]
    diff = sum(a.get_at((x, y)) != b.get_at((x, y)) for x in range(a.get_width()) for y in range(a.get_height()))
    check(f"the {SEASONAL_BY_ID[sid]['name']} sparkles as it swims ({diff} pixels)", diff > 6)
    s["bubbles"] = 1e15
    g.buy_species(sid)
    check("and can be bought", E.owned_count(s, sid) == 1)
for tid in ("partyclock", "discoball", "sign2027", "popper"):
    s["bubbles"] = 1e15
    g.buy_toy(tid)
    sprites.toy_icon(tid)
    check(f"{TOYS_BY_ID[tid]['name']} can be bought", E.toy_lv(s, tid) == 1)
m0, b0 = E.global_mult(s), E.bubble_power(s)
s["upgrades"].update(sparklers=2, confetti=1)
check("Sparklers: +10% scales per level", abs(E.global_mult(s) / m0 - 1.2) < 1e-6)
check("Confetti Bubbles: +40% per level", abs(E.bubble_power(s) / b0 - 1.4) < 1e-6)
for u in ("sparklers", "confetti"):
    sprites.upgrade_icon(u)
s["bubbles"] = 1e15
g.theme_action("midnight")
check("Midnight City can be bought and is in use", s["theme"] == "midnight")
check("its bubbles are worth 2x, party bubbles 3x", g.pop_mult(PopBubble(0, 0)) == 2 and g.pop_mult(PopBubble(0, 0, party=True)) == 3)
g.tank.sync()
party = gold = bang = 0
for _ in range(1500):
    g.update(0.1)
    party = max(party, sum(p.party for p in g.tank.pops))
    gold = max(gold, sum(p.golden for p in g.tank.pops))
    bang = max(bang, g.tank.toys["popper"].open)
check("the Firework Catfish blows party bubbles", party > 0)
check("the Disco Catfish blows golden ones", gold > 0)
check("the Party Popper goes bang when fish pass", bang > 0)
g.tank.pops.clear()

# ---- a fireworks show
g.start_event("fireworks")
most = 0
for i in range(300):
    g.update(0.05)
    most = max(most, sum(p.party for p in g.tank.pops))
    if i in (60, 90, 120, 150):
        tank_shot(g, f"fireworks{i}")
check(f"a fireworks show leaves party bubbles ({most} of {FIREWORKS})", most >= FIREWORKS - 2)
check("and it ends", g.tank.show[0] == 0)
g.tank.draw()

# ---- feasts
for fid in ("partysnacks", "countdowncake"):
    sprites.feast_icon(fid)
    for frac in (1.0, 0.9, 0.6, 0.3, 0.05, 0.0):
        sprites.draw_feast(pygame.Surface((60, 40)), fid, 30, 35, frac, 0.0)
s["bubbles"] = 1e15
g.serve_feast("countdowncake")
check("the Countdown Cake is served and gives 2x", g.tank.feast is not None and "double" in s["buffs"])
for _ in range(80):
    g.update(0.1)
tank_shot(g, "cake")

# ---- the present, once
before, eggs = s["earned_total"], s.get("mystery", 0)
g.open_newyear()
check("the present gives scales and a Mystery Egg", s["earned_total"] > before and s["mystery"] == eggs + 1)
before = s["earned_total"]
g.open_newyear()
check("only once", s["earned_total"] == before and s["mystery"] == eggs + 1)
check("also after a Spawning Season", E.new_state(keep=s)["newyear_gift"] is True and E.newyear_gift(E.new_state(keep=s)) == 0)
shot(g, "newyear_tab_opened")

# ---- midnight with the game open
g.toasts.clear()
seen = []
for sec in range(48, 60):
    os.environ["DA_DATE"] = f"2026-12-31T23:59:{sec:02d}"
    if sec in (52, 55):
        for k in range(4):
            g.toast(f"other news {k}")                   # a crowd of messages must not hide the countdown
    g.update(0.1)
    seen += [t[0] for t in g.toasts if "to 2027" in t[0]]
check("the last 10 seconds are counted down", seen[0].startswith("10...") and seen[-1] == "1... second to 2027!" and len(seen) == 10)
os.environ["DA_DATE"] = "2027-01-01T00:00:00"
g.update(0.1)
check("then Happy New Year, with fireworks", any("Happy New Year" in t[0] for t in g.toasts)
      and not any("..." in t[0] for t in g.toasts) and g.tank.show[0] > 0)
g.draw()
check("the open New Year's tab closes itself", g.ui.tab != "season:newyear")
for _ in range(400):
    g.update(0.05)
g.toasts.clear()
g.serve_feast("partysnacks")
check("feasts are over", any("Only served" in t[0] for t in g.toasts))
got = s["earned_total"]
check("the present can't be opened late", E.newyear_gift(E.new_state()) == 0)
check("your catfish, toys and theme stay", E.owned_count(s, "firework") and E.owned_count(s, "disco")
      and E.toy_lv(s, "sign2027") and s["theme"] == "midnight")
g.save()
g2 = Game(save_path=g.save_path)
check("and are there when you come back", E.owned_count(g2.state, "disco") == 1 and not any("New Year" in t[0] for t in g2.toasts))
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)
