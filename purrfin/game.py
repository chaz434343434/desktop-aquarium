"""Game controller: state, economy ticking, input, window layout, saving."""
import json
import os
import random
import re
import sys
import time

import pygame

from . import economy as E
from . import winutil
from . import webstore
from .data import MORPHS_BY_ID
from .data import (SPECIES, SPECIES_BY_ID, FOODS, FOODS_BY_ID, TOYS_BY_ID, UPGRADES_BY_ID, CLUTCHES_BY_ID,
                   MYSTERY_FROM_GOLDEN, MYSTERY_FROM_VISITOR,
                   THEMES_BY_ID, SEASONAL_BY_ID, SEASONS, SKULL_POP_MULT, HAUNTED_POP_MULT,
                   RUB_COOLDOWN, RUB_EVERY, FEASTS_BY_ID, HARVEST_POP_MULT, DIVER, EVENTS, EVENT_FIRST, EVENT_EVERY, CURIOUS_BONUS,
                   TOY_MAX_LEVEL, TANK_NAMES, FISH_NAMES, WINTER_POP_MULT, PRESENT_SECS, SLEIGH_PRESENT_SECS,
                   ADVENT_DAYS, MIDNIGHT_POP_MULT)
from .sound import Sounds, Ambience
from . import share
from .online import Online
from .online import ID as ONLINE_ID
from .pngsave import save_png
from .updater import Updater
from .version import VERSION
from .tank import Tank, TANK_H
from .ui import UI

KEY = (255, 0, 255)          # transparent colour key - never used in art
SYNC_EVERY = 300             # seconds between checks that your shared tank is up to date
AUTOSAVE_EVERY = 30          # seconds between saves while playing
BACKUP_EVERY = 300           # every 5 minutes the save is also copied to a backup (3 kept)
BACKUPS = 3
WIN_H = 660
HUD_W = 1000                 # Mac: the narrowest window that fits every button on the HUD
HUD_W_OPEN = 1120            # Windows: room for the HUD, or the Shop with a fish's stats beside it
STRIP_H = 30


def default_save_path():
    if webstore.WEB:
        return "/save.json"              # only a name: the web version keeps its save in the browser
    if sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "DesktopAquarium", "save.json")
    old = os.path.join(base, "DesktopPurrfin", "save.json")     # the game's old name
    if not os.path.exists(path) and os.path.exists(old):
        import shutil
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy2(old, path)                                 # old save stays put as a backup
    return path


class Game:
    def __init__(self, save_path=None, monitor=None, fresh=False):
        self.save_path = save_path or default_save_path()
        self.web = webstore.WEB
        self.hold = None              # web: [position, when, done] while a finger is held down
        self.state = None
        self.last_backup = 0.0         # 0 = make a backup on the first save
        self.restored_from = None      # set if the save was damaged and a backup was loaded instead
        self.migrated = None           # (old pearls, new pearls, ring levels) when an old save was converted
        if not fresh:
            self.state = self.load()
        self.toasts = []
        self.now = 0.0
        self.welcome = None
        if self.state is None:
            self.state = E.new_state()
            self.toast("Welcome! Pet Sunny and pop bubbles to collect scales. Feed with the flakes button.", (255, 220, 120), 9)
        else:
            away, amt = E.apply_offline(self.state)
            if amt > 0:
                self.welcome = (away, amt)
        if self.restored_from:
            i, ago = self.restored_from
            self.toast(f"Your save was damaged, so your backup from {E.fmt_time(max(0, ago))} ago was loaded.",
                       (255, 210, 150), 10)
        if E.advent_ready(self.state):
            n = len(E.advent_ready(self.state))
            self.toast(f"Advent calendar: {n} door{'s' if n > 1 else ''} ready to open! Shop > Christmas.",
                       (255, 120, 120), 8)
        self.ny_left, self.ny_toast = E.newyear_left(), None
        if self.ny_left is not None:
            self.toast("New Year's is on! It ends at midnight on December 31. Shop > New Year's.", (255, 214, 90), 9)
        if self.migrated:
            old, new, lv = self.migrated
            msg = "The Pearl Tree is now Rings, and you kept everything you bought!"
            if old != new:
                msg = f"The Pearl Tree is now Rings (you kept them all). Your {E.fmt(old)} old pearls became {new}."
            self.toast(msg, (210, 190, 255), 12)
        self.monitor_override = monitor
        self.sounds = Sounds(self.state["settings"])
        self.ambience = Ambience(self.sounds)
        self.photo_dir_opened = False
        self.food_cd = {}
        self.last_pet = {}
        self.last_any_pet = -9.0
        self.rub = "ready"            # Fin Scratches ability: ready | armed | active | cooldown
        self.rub_t = 0.0              # seconds left of rubbing / of cooldown
        self.renaming = None      # fish dict being renamed
        self.searching = False    # typing in the Shop search box
        self.event_t = random.uniform(*EVENT_FIRST)
        self.food_drag = None     # [food id, screen pos] while dragging a food from its button
        self.visiting = None      # a friend's tank (state dict) while visiting it
        self.visit_code = None    # the code of the tank being visited
        self.visit_id = None      # its 6-digit code, if it came from the server
        self.online = Online()
        self.sync_t = 20.0        # seconds until we next check whether your shared tank has changed
        self.my_tank = None
        self.rename_text = ""
        self.prev_fg = None
        self.last_input = 0.0
        self.input_earned = 0.0
        self.drag_toy = None
        self.tank_move = None         # [grab x, grab y] inside the tank while it's being carried
        self.tank_press = None        # desktop spot where empty water was pressed (may turn into a carry)
        self.tank_stretch = None      # while pulling an edge: which side, where the far edge stays, grab offset
        self.reveal = False           # the window was rebuilt: keep it see-through until its first picture is up
        self.placed = None            # where the window was last put
        self.drawn_region = None      # the part of the window drawn last frame (None = all of it)
        self.update_rect = None       # the part present() has to send to the screen (None = all of it)
        self.view = pygame.Rect(0, 0, 1, 1)
        self.ui_below = False         # no room above the tank: panels and messages open below it
        self.drag_spot = None         # [key, start_x, moved] while holding the jar / nest
        self.mouse_low = None
        self.save_timer = AUTOSAVE_EVERY
        self.rate_hist = []
        self.updater = Updater()
        self.update_told = False
        self.manual_check = False     # the player pressed "Check for updates" and wants an answer
        self.feeder_timer = 10.0
        self.hwnd = None
        self.screen = None
        self.running = True
        self.minimized = False
        # Mac (no see-through windows): the window hugs the tank, and grows taller while a panel is open
        self.compact = winutil.COMPACT or bool(os.environ.get("DA_COMPACT"))
        # every platform: the window only covers the tank + buttons until a panel opens. A smaller window
        # is much cheaper for Windows to draw over other programs (a full-width one made Chrome lag).
        self.compact_tall = False
        self.layout()
        self.tank = Tank(self, self.tank_rect.w // self.S)
        self.ui = UI(self)

    # ------------------------------------------------------------ persistence
    def backup_path(self, i):
        root, ext = os.path.splitext(self.save_path)
        return f"{root}.backup{i}{ext}"

    def load(self):
        s = self.read_save(self.save_path)
        if s is None:
            # the save is missing or damaged: try the 5-minute backups, newest first
            for i in range(1, BACKUPS + 1):
                s = self.read_save(self.backup_path(i))
                if s is not None:
                    self.restored_from = (i, time.time() - s.get("last_time", time.time()))
                    break
            if s is None:
                return None
        base = E.new_state()
        for k, v in base.items():
            s.setdefault(k, v)
        for k, v in E.default_settings().items():
            s["settings"].setdefault(k, v)
        if s.get("version", 1) < 2:          # v2: smaller default tank, currency is scales
            s["settings"]["width"] = 0.30
            s["version"] = 2
        if s.get("version", 1) < 3:          # v3: Pearl Tree -> Rings + Tank Bills; old pearls could be trillions
            old = s.get("pearls", 0)
            s["pearls"] = E.exchange_old_pearls(old)
            s["version"] = 3
            self.migrated = (old, s["pearls"], sum(s.get("tree", {}).values()))
        if s.get("version", 1) < 4:          # v4: no more bills. Pearls waiting from paid bills are yours now.
            s["pearls"] = s.get("pearls", 0) + int(s.get("bill_pearls", 0) or 0)
            s["version"] = 4
        for k in ("bill_pearls", "bills_paid", "bill_due"):
            s.pop(k, None)
        s["fish"] = [f for f in s["fish"] if f.get("sp") in SPECIES_BY_ID]
        for f in s["fish"] + [p for p in s.get("pending", []) if isinstance(p, dict)]:
            if f.get("morph") not in MORPHS_BY_ID:
                f.pop("morph", None)
        s["morphs_seen"] = [m for m in s.get("morphs_seen", []) if m in MORPHS_BY_ID] \
            if isinstance(s.get("morphs_seen"), list) else []
        for f in s["fish"]:
            # fish renamed before name tags existed: any name that isn't a built-in default counts as named
            if "named" not in f and f.get("name") not in FISH_NAMES:
                f["named"] = True
        if not s["fish"]:
            E.add_fish(s, "sunflower", "Sunny")
        share.clean_friends(s)
        return s

    @staticmethod
    def read_save(path):
        try:
            if webstore.WEB:
                text = webstore.read("save")
                s = json.loads(text) if text else None
            else:
                with open(path, "r", encoding="utf-8") as fh:
                    s = json.load(fh)
        except (OSError, ValueError):
            return None
        return s if isinstance(s, dict) and isinstance(s.get("fish"), list) else None

    def save(self):
        """written to a temp file, flushed to the disk, then swapped in: a power cut halfway through
        can't leave a half-written save. Every 5 minutes it's also copied to a backup."""
        self.state["last_time"] = time.time()
        data = json.dumps(self.state)
        if webstore.WEB:
            webstore.write("save", data)
            now = time.time()
            if now - self.last_backup >= BACKUP_EVERY:
                self.last_backup = now
                webstore.write("backup", data)
            return
        os.makedirs(os.path.dirname(self.save_path), exist_ok=True)
        tmp = self.save_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.save_path)
        now = time.time()
        if now - self.last_backup >= BACKUP_EVERY:
            self.last_backup = now
            try:
                for i in range(BACKUPS - 1, 0, -1):          # backup1 -> backup2 -> backup3
                    if os.path.exists(self.backup_path(i)):
                        os.replace(self.backup_path(i), self.backup_path(i + 1))
                with open(self.backup_path(1), "w", encoding="utf-8") as fh:
                    fh.write(data)
            except OSError:
                pass

    def tick_events(self, dt):
        """now and then a surprise: a bubble storm, a golden moment, or a treasure diver"""
        s = self.state
        if s["chill"] or self.visiting or self.minimized:
            return
        self.event_t -= dt
        if self.event_t > 0:
            return
        self.event_t = random.uniform(*EVENT_EVERY) / (1 + 0.1 * E.tlv(self.state, "curious"))
        kinds = E.event_kinds(s)
        self.start_event(random.choices([e for e, _ in kinds], weights=[w for _, w in kinds])[0])

    def start_event(self, kind):
        s = self.state
        if kind == "storm":
            s["buffs"]["storm"] = 20.0 * (1 + 0.25 * E.tlv(s, "storm"))
            self.toast("A bubble storm! Pop as many bubbles as you can!", (170, 230, 255), 6)
            for _ in range(4):
                self.tank.spawn_pop()
        elif kind == "golden":
            s["buffs"]["golden"] = 12.0 * (1 + 0.25 * E.tlv(s, "storm"))
            self.toast("Golden moment! Every bubble is golden for a few seconds!", (255, 220, 110), 6)
        elif kind == "diver" and self.tank.visitor is None:
            self.tank.spawn_visitor(DIVER)
        elif kind == "sleigh" and self.tank.sleigh is None:
            self.tank.start_sleigh()
            self.toast("Ho ho ho! Santa's sleigh is dropping presents. Click them to catch them!", (255, 120, 120), 7)
        elif kind == "fireworks":
            self.tank.start_fireworks()
            self.toast("Fireworks! Pop the party bubbles they leave behind!", (255, 150, 230), 7)
        self.sounds.play("golden", 0, self.now)

    def tick_newyear(self):
        """the last seconds of 2026: count down, then one last show at midnight"""
        left, before = E.newyear_left(), self.ny_left
        self.ny_left = left
        if left is not None:
            if left <= 10:
                n = max(1, int(-(-left // 1)))
                if not any(t is self.ny_toast for t in self.toasts):      # new, or pushed out by other messages
                    self.toast("", (255, 214, 90), 15)
                    self.ny_toast = self.toasts[-1]
                if not self.ny_toast[0].startswith(f"{n}..."):
                    self.ny_toast[0] = f"{n}... {'second' if n == 1 else 'seconds'} to 2027!"
                    self.sounds.play("pop", 0, self.now)
        elif before is not None and before < 60:             # it just turned midnight with the game open
            if self.ny_toast in self.toasts:
                self.toasts.remove(self.ny_toast)
            self.ny_toast = None
            self.toast("Happy New Year! Welcome to 2027!", (255, 214, 90), 12)
            self.tank.start_fireworks(14, bubbles=False)
            self.sounds.play("level", 0, self.now)

    def open_newyear(self):
        self.come_home()
        amt = E.newyear_gift(self.state)
        if not amt:
            return self.deny("You already opened your New Year's present.")
        self.found_mystery(self.tank.w / 2, 20)
        self.toast(f"Happy New Year! +{E.fmt(amt)} scales and a Mystery Egg!", (255, 214, 90), 8)
        self.tank.start_fireworks(5, bubbles=False)
        self.sounds.play("level", 0, self.now)

    def test_hooks(self, dt):
        """only for the real-window tests (DA_STATUS_FILE set): hide on request, report state"""
        path = os.environ.get("DA_STATUS_FILE")
        if not path:
            return
        self._hook_t = getattr(self, "_hook_t", 0.0) - dt
        if self._hook_t > 0:
            return
        self._hook_t = 0.3
        hide = os.path.join(os.path.dirname(path), "hide.txt")
        if os.path.exists(hide):
            os.remove(hide)
            self.ui.minimize()
        with open(path, "w") as fh:
            fh.write(f"minimized={self.minimized} {'woken' if getattr(self, 'woken', False) else ''}")

    def session_ending(self, msg, wparam):
        """Windows is shutting down / restarting / signing out, or going to sleep: save this instant.
        Also: someone tried to open the game again -> come back on screen."""
        if msg == winutil.show_message_id():
            self.minimized = False
            self.woken = True
            self.toast("Desktop Aquarium is already running - here it is!", (200, 220, 255), 4)
            return
        self.save_now("windows")
        if msg == 0x0016 and wparam:          # WM_ENDSESSION, really ending: stop the game too
            self.running = False

    def save_now(self, why=""):
        """save right away (closing, Windows shutting down, going to sleep...). Never raises."""
        try:
            self.save()
            return True
        except Exception:
            return False

    # ------------------------------------------------------------ window
    def wide_panel(self):
        """menus you've dragged somewhere need the monitor's whole width. The window stays that wide all the
        time, open or closed, so opening a menu never has to rebuild it."""
        ui = getattr(self, "ui", None)
        if not ui or self.compact:
            return False
        return bool(ui.drag or self.state["settings"].get("panel_pos"))

    def tank_pos(self):
        """where the player dropped the tank (its centre on the desktop), or None if it's docked at the bottom"""
        p = self.state["settings"].get("tank_pos")
        try:
            return int(p[0]), int(p[1])
        except (TypeError, ValueError, IndexError):
            return None

    def web_layout(self):
        """the web version: the whole page is the game. Tank along the bottom, everything else above it."""
        m = winutil.monitors()[0]
        self.mon = m
        st = self.state["settings"]
        self.S = 3 if m["h"] >= 620 else 2          # phones: a smaller tank, so the menus have room
        tw = m["w"] // self.S * self.S
        th = TANK_H * self.S
        self.win_x = self.win_y = 0
        self.win_w, self.win_h = m["w"], m["h"]
        self.ui_below = False
        self.tank_rect = pygame.Rect((m["w"] - tw) // 2, m["h"] - th, tw, th)
        self.view = pygame.Rect(0, 0, m["w"], m["h"])
        st["uiscale"] = 1.0

    def layout(self):
        if self.web:
            return self.web_layout()
        st = self.state["settings"]
        mons = winutil.monitors()
        pos = self.tank_pos()
        idx = self.monitor_override if self.monitor_override is not None else st.get("monitor", -1)
        if pos and self.monitor_override is None:
            def away(mm):
                dx = max(mm["x"] - pos[0], 0, pos[0] - mm["x"] - mm["w"] + 1)
                dy = max(mm["y"] - pos[1], 0, pos[1] - mm["y"] - mm["h"] + 1)
                return dx + dy
            idx = min(range(len(mons)), key=lambda i: away(mons[i]))      # also copes with an unplugged monitor
        if idx is None or idx < 0 or idx >= len(mons):
            idx = 0
        m = mons[idx]
        self.mon = m
        self.S = int(st["scale"])
        ui_k = float(st.get("uiscale", 1.0))
        k = max(1.0, ui_k)
        tw = max(480, int(m["w"] * st["width"]))
        if self.compact:
            # Mac: the window can't be see-through, so the tank fills it edge to edge (no empty box
            # beside it). That means it's at least as wide as the row of buttons above it.
            tw = max(tw, int(HUD_W * k))                   # every HUD button fits, Update! included
        tw = min(tw, m["w"]) // self.S * self.S
        th = TANK_H * self.S
        hud = int((2 * STRIP_H + 12) * k)
        # ---- where the tank is on the desktop
        if pos:
            tsx = max(m["x"], min(m["x"] + m["w"] - tw, pos[0] - tw // 2))
            tsy = max(m["y"] + hud, min(m["y"] + m["h"] - th, pos[1] - th // 2))
        else:
            tsx = m["x"] + {"left": 0, "center": (m["w"] - tw) // 2}.get(st["align"], m["w"] - tw)
            tsy = m["y"] + m["h"] - th
        # ---- how big the window around it needs to be
        ui = getattr(self, "ui", None)
        big = bool(ui and ui.big_panel()) and not self.minimized             # the Ring Tree gets the whole screen
        full = min(int(WIN_H * k), m["h"])
        fits_exactly = self.compact and (self.minimized or not self.compact_tall)
        if big:
            total = min(m["h"], int(840 * k)) if self.compact else m["h"]
        elif self.compact and self.minimized:
            total = min(full, int(50 * k))
        elif self.compact and not self.compact_tall:       # Mac: just the tank and its two rows of buttons
            total = min(full, th + int((2 * STRIP_H + 10) * k))
        else:                                              # the same size with a menu open or closed
            total = full
        if self.compact:                                   # exactly the tank's width, even with the shop open
            win_w = min(m["w"], tw)
        elif self.tank_stretch:                            # room to grow without rebuilding the window each time
            win_w = m["w"]
        elif big or self.wide_panel():
            win_w = m["w"]
        else:                                              # see-through anyway: room for the HUD row and the Shop
            win_w = min(m["w"], max(tw, int(HUD_W_OPEN * k)))
        if not pos and st["align"] == "center":
            win_x = m["x"] + (m["w"] - win_w) // 2
        else:
            win_x = max(m["x"], min(m["x"] + m["w"] - win_w, tsx + tw - win_w))
        # ---- tank at the bottom of the window with everything above it, unless there's no room up there,
        # then the panels and messages open below the tank instead
        self.ui_below = False
        if big:
            win_y = max(m["y"], min(m["y"] + m["h"] - total, tsy + th - total))
            ty = tsy - win_y
        elif fits_exactly or total <= tsy - m["y"] + th:
            win_y = tsy + th - total
            ty = total - th
        else:
            room_up = tsy - m["y"] + th
            room_down = m["y"] + m["h"] - (tsy - hud)
            if room_down > room_up:
                self.ui_below = True
                total = min(total, room_down)
                win_y = tsy - hud
                ty = hud
            else:
                total = room_up
                win_y = m["y"]
                ty = total - th
        self.win_x, self.win_y, self.win_w, self.win_h = win_x, win_y, win_w, total
        self.tank_rect = pygame.Rect(tsx - win_x, ty, tw, th)
        # the part that changes when nothing is open: only that part gets redrawn, to keep the game light
        tall = th + hud + int(170 * k)
        self.view = pygame.Rect(0, 0 if self.ui_below else max(0, ty + th - tall), win_w, tall).clip((0, 0, win_w, total))

    # ------------------------------------------------------------ picking the tank up
    def screen_mouse(self):
        c = winutil.cursor_pos()
        if c:
            return c
        p = pygame.mouse.get_pos()
        return self.win_x + p[0], self.win_y + p[1]

    def begin_tank_move(self):
        if self.visiting or self.minimized or self.web:
            return
        self.ui.panel = None
        self.ui.confirm = None
        self.tank_press = None
        c = self.screen_mouse()
        self.tank_move = [c[0] - (self.win_x + self.tank_rect.x), c[1] - (self.win_y + self.tank_rect.y)]

    def tick_tank_move(self):
        """the window follows the mouse, every frame, until the button is let go"""
        if not self.tank_move:
            return
        if not winutil.left_button_down():
            return self.drop_tank()
        c = self.screen_mouse()
        r = self.tank_rect
        mons = winutil.monitors()
        hud = int((2 * STRIP_H + 12) * max(1.0, float(self.state["settings"].get("uiscale", 1.0))))
        x = max(min(m["x"] for m in mons), min(max(m["x"] + m["w"] for m in mons) - r.w, c[0] - self.tank_move[0]))
        y = max(min(m["y"] for m in mons) + hud, min(max(m["y"] + m["h"] for m in mons) - r.h, c[1] - self.tank_move[1]))
        win_x, win_y = x - r.x, y - r.y
        self.state["settings"]["tank_pos"] = [x + r.w // 2, y + r.h // 2]
        if (win_x, win_y) != (self.win_x, self.win_y):
            self.win_x, self.win_y = win_x, win_y
            winutil.move(self.hwnd, win_x, win_y, self.win_w, self.win_h, self.state["settings"]["topmost"])

    def begin_tank_stretch(self, side):
        """pull the left or right edge of the tank to change its width"""
        if self.visiting or self.minimized or self.web:
            return
        self.ui.panel = None
        self.ui.confirm = None
        self.tank_press = None
        left = self.win_x + self.tank_rect.x
        right = left + self.tank_rect.w
        edge, anchor = (right, left) if side == "right" else (left, right)
        self.tank_stretch = dict(side=side, anchor=anchor, grab=self.screen_mouse()[0] - edge, next=0.0)
        self.relayout()

    def tick_tank_stretch(self):
        ts = self.tank_stretch
        if not ts:
            return
        if not winutil.left_button_down():
            return self.drop_stretch()
        if self.now < ts["next"]:
            return
        st = self.state["settings"]
        m = self.mon
        edge = self.screen_mouse()[0] - ts["grab"]
        room = (m["x"] + m["w"] - ts["anchor"]) if ts["side"] == "right" else (ts["anchor"] - m["x"])
        smallest = 480
        if self.compact:
            smallest = int(HUD_W * max(1.0, float(st.get("uiscale", 1.0))))
        tw = max(smallest, min(room, abs(edge - ts["anchor"])))
        tw = min(tw, m["w"]) // self.S * self.S
        if tw == self.tank_rect.w:
            return
        ts["next"] = self.now + (0.12 if self.compact else 0.05)
        st["width"] = (tw + 0.5) / m["w"]
        left = ts["anchor"] if ts["side"] == "right" else ts["anchor"] - tw
        docked = not self.tank_pos() and (st["align"], ts["side"]) in (("right", "left"), ("left", "right"))
        if not docked:          # the far edge stays put, wherever that leaves the middle of the tank
            st["tank_pos"] = [left + tw // 2, self.win_y + self.tank_rect.y + self.tank_rect.h // 2]
        self.relayout()

    def drop_stretch(self):
        self.tank_stretch = None
        self.relayout()
        self.save()
        self.sounds.play("plop", 0, self.now)

    def paste_tank_code(self):
        """Ctrl+V or the Paste button in the Type a code box"""
        text = winutil.get_clipboard() or ""
        if share.PREFIX in text:              # a long code works here too
            self.finish_rename(False)
            return self.visit(text)
        found = re.search(r"(?<![0-9])[1-9][0-9]{5}(?![0-9])", text)
        if found:
            self.rename_text = found.group()
        else:
            self.deny("Copy a tank code first, then paste it here.")

    def drop_tank(self):
        self.tank_move = None
        self.relayout()                     # settle on whichever monitor it was dropped on
        self.state["settings"]["monitor"] = winutil.monitors().index(self.mon) if self.mon in winutil.monitors() else -1
        self.save()
        self.sounds.play("plop", 0, self.now)

    def apply_window(self, first=False):
        st = self.state["settings"]
        if first:
            os.environ["SDL_VIDEO_WINDOW_POS"] = f"{self.win_x},{self.win_y}"
        size = (self.win_w, self.win_h)
        resized = self.screen is None or self.screen.get_size() != size
        if resized and self.screen is not None:
            winutil.set_alpha(self.hwnd, KEY, 0)      # see-through until the new window has something on it
        if resized:
            if self.screen is None:
                from . import sprites
                pygame.display.set_icon(pygame.transform.scale(sprites.fish_icon("sunflower", 1), (32, 18)))
            self.screen = pygame.display.set_mode(size, pygame.NOFRAME)
            if self.web:
                webstore.refit()
            pygame.display.set_caption("Desktop Aquarium")
            self.hwnd = pygame.display.get_wm_info().get("window")
            winutil.style_overlay(self.hwnd, KEY, 0, st["topmost"])
            winutil.on_session_end(self.hwnd, self.session_ending)
            self.reveal = True
            self.drawn_region = None
        place = (self.win_x, self.win_y, self.win_w, self.win_h, st["topmost"])
        if place != self.placed:
            winutil.move(self.hwnd, *place)
            self.placed = place
        winutil.set_alpha(self.hwnd, KEY, 0 if self.reveal else st["opacity"])

    def relayout(self):
        self.layout()
        self.apply_window()
        if self.tank.w != self.tank_rect.w // self.S:
            self.tank.resize(self.tank_rect.w // self.S)

    def fit_compact(self):
        """the window is tall while a panel or popup is open, short (just the tank + buttons) otherwise"""
        if self.screen is None:
            return
        ui = self.ui
        tall = bool(ui.panel or ui.closing or (ui.animate and ui.shown_panel) or self.renaming or ui.update_prompt or self.welcome
                    or self.state.get("pending")) and not self.visiting
        big = ui.big_panel()
        if tall != self.compact_tall or self.minimized != getattr(self, "_was_min", False) \
                or big != getattr(self, "_was_big", False) or self.wide_panel() != getattr(self, "_was_wide", False):
            self.compact_tall = tall
            self._was_min = self.minimized
            self._was_big = big
            self._was_wide = self.wide_panel()
            self.relayout()

    def to_low(self, pos):
        r = self.tank_rect
        if not r.collidepoint(pos):
            return None
        return ((pos[0] - r.x) / self.S, (pos[1] - r.y) / self.S)

    def to_screen(self, x, y):
        return self.tank_rect.x + x * self.S, self.tank_rect.y + y * self.S

    # ------------------------------------------------------------ messages
    def toast(self, text, col=(240, 240, 250), dur=4.0):
        self.toasts.append([text, col, dur])
        self.toasts = self.toasts[-4:]

    # ------------------------------------------------------------ tick
    def update(self, dt):
        self.now += dt
        self.tick_tank_move()
        self.tick_tank_stretch()
        if self.web:
            self.tick_copy()
            self.tick_modal()
        self.tick_online(dt)
        s = self.state
        s["stats"]["playtime"] += dt
        E.earn(s, E.income(s) * dt)
        self.show_shedding(dt)
        if s.get("pending") and len(s["fish"]) < E.capacity(s):
            self.place_pending()
        E.tick_jar(s, dt)
        E.tick_eggs(s, dt)
        for e in s["eggs"]:
            if e["left"] <= 0 and not e.get("told"):
                e["told"] = True
                self.toast(f"{CLUTCHES_BY_ID[e['c']]['name']} is ready to hatch! Click the nest.", (255, 230, 150), 6)
        self.rate_hist.append((self.now, s["earned_total"]))
        while len(self.rate_hist) > 2 and self.now - self.rate_hist[0][0] > 10:
            self.rate_hist.pop(0)
        for f, n in E.tick_needs(s, dt):
            self.level_up(f, n)
        for f in E.tick_growth(s, dt):
            self.grew_up(f)
        self.test_hooks(dt)
        self.tick_events(dt)
        self.tick_newyear()
        self.ambience.tick()
        if self.searching and self.ui.panel != "shop":      # shop closed: stop typing
            self.stop_search()
        self.auto_feed(dt)
        self.tick_rub(dt)
        self.tick_updater()
        self.tank.mouse = self.mouse_low
        self.tank.update(dt)
        for t in self.toasts:
            t[2] -= dt
        self.toasts = [t for t in self.toasts if t[2] > 0]
        self.save_timer -= dt
        if self.save_timer <= 0:
            self.save_timer = AUTOSAVE_EVERY
            try:
                self.save()
            except OSError:
                pass

    def real_rate(self):
        """everything earned per second over the last ~10s (toys, bubbles, petting included)"""
        h = self.rate_hist
        if len(h) < 2 or h[-1][0] - h[0][0] < 1:
            return E.income(self.state)
        return max(E.income(self.state), (h[-1][1] - h[0][1]) / (h[-1][0] - h[0][0]))

    def show_shedding(self, dt):
        """income is credited every frame; every few seconds each fish shows what it made"""
        if self.visiting:
            return
        g = E.fish_mult(self.state)
        for a in self.tank.fish.values():
            a.shed += E.fish_rate(self.state, a.f) * g * dt
            a.shed_t -= dt
            if a.shed_t <= 0:
                a.shed_t = random.uniform(5, 8)
                if a.shed >= 1:
                    self.tank.float_text(a.x, a.y - 5, "+" + E.fmt(a.shed), (255, 214, 90))
                    self.tank.burst(a.x, a.y, (255, 214, 90), 2)
                a.shed = 0.0

    def auto_pop(self, p):
        if self.visiting:
            return
        """bubbles left at the surface collect themselves at 30% value"""
        val = E.pop_value(self.state) * (10 if p.golden else 1) * self.pop_mult(p) * 0.3 * (1 + 0.15 * E.tlv(self.state, "echo"))
        E.earn(self.state, val)
        self.tank.float_text(p.x, p.y + 2, "+" + E.fmt(val), (190, 225, 250))

    def report(self, kind):
        """Options > Bugs & Support: opens a pre-filled GitHub issue in the web browser"""
        import platform
        import urllib.parse
        import webbrowser
        from .version import UPDATE_REPO
        s = self.state
        info = (f"Version {VERSION} on {platform.system()} {platform.release()} ({platform.machine()})\n"
                f"Fish: {len(s['fish'])}, scales: {E.fmt(s['bubbles'])}, playtime: {E.fmt_time(s['stats']['playtime'])}")
        if kind == "bug":
            title = "Bug: "
            body = ("**What happened?**\n\n\n**What did you do just before?**\n\n\n"
                    "(A screenshot helps a lot - you can paste one right here.)\n\n---\n" + info)
        else:
            title = "Help: "
            body = "**What do you need help with?**\n\n\n---\n" + info
        url = (f"https://github.com/{UPDATE_REPO}/issues/new?"
               + urllib.parse.urlencode({"title": title, "body": body}))
        try:
            if self.web:
                platform.window.open(url, "_blank")
            else:
                webbrowser.open(url)
            self.toast("Opened GitHub in your browser. Write what happened and press Create!", (200, 220, 255), 6)
        except Exception:
            self.toast(f"Couldn't open the browser. Go to github.com/{UPDATE_REPO}/issues", (255, 170, 150), 8)

    def check_updates(self):
        """the Options button"""
        if not self.updater.enabled:
            return self.toast("Update checking isn't set up in this copy.", (255, 200, 150), 4)
        self.updater.check(force=True)
        self.manual_check = True
        self.toast("Checking for updates...", (200, 220, 255), 2)

    def tick_updater(self):
        u = self.updater
        if self.manual_check and u.state != "checking":
            self.manual_check = False
            if u.state == "none":
                self.toast(f"You're up to date! (v{VERSION})", (150, 230, 160), 4)
            elif u.state == "offline":
                self.toast("Couldn't reach GitHub. Check the internet and try again.", (255, 170, 150), 5)
            elif u.state == "available":
                self.update_told = True
                self.ui.update_prompt = True
        if self.now > 5 and self.state["settings"].get("autoupdate", True):
            u.check()
        if u.state == "available" and os.environ.get("DA_AUTO_INSTALL"):     # end-to-end update test
            self.start_update()
        if u.state == "available" and not self.update_told:
            self.update_told = True
            self.toast(f"A new version ({u.latest['tag']}) is out! Click Update! to get it.", (255, 220, 120), 8)
        elif u.state == "ready":
            self.toast("Update downloaded - restarting...", (255, 220, 120), 3)
            try:
                self.save()
            except OSError:
                pass
            if u.finish():
                self.running = False
        elif u.state == "error":
            u.state = "available"
            self.ui.update_prompt = False
            self.toast("The update didn't download. Try again later.", (255, 150, 150), 5)

    def start_update(self):
        if not self.updater.install():
            msg = self.updater.error or "Updates install from the downloaded app. Get the new version from GitHub."
            self.toast(msg, (255, 200, 150), 6)

    def auto_feed(self, dt):
        if self.visiting:
            return
        lv = E.ulv(self.state, "feeder")
        if not lv:
            return
        self.feeder_timer -= dt
        if self.feeder_timer > 0:
            return
        self.feeder_timer = max(8, 40 - 7 * lv)
        hungry = [a for a in self.tank.fish.values() if a.f["full"] < 25 + 6 * lv]
        if hungry and len(self.tank.foods) < 10:
            a = min(hungry, key=lambda a: a.f["full"])
            self.tank.drop_food(FOODS_BY_ID["flakes"], a.x)

    def level_up(self, f, n):
        a = self.tank.fish.get(f["uid"])
        if a:
            a.levelfx = 2.0
            self.tank.float_text(a.x, a.y - 8, f"Lv {f['lv']}!", (255, 230, 110))
        self.toast(f"{f['name']} reached Lv {f['lv']}!", (255, 230, 110))
        self.sounds.play("level", 0.3, self.now)

    # ------------------------------------------------------------ fish events
    def fish_ate(self, actor, kind):
        f = actor.f
        mult = 1
        if kind.get("pleco_bonus") and actor.sp["shape"] == "pleco":
            mult = kind["pleco_bonus"]
        f["full"] = min(100.0, f["full"] + kind["full"] * mult)
        f["happy"] = min(100.0, f["happy"] + kind["happy"] * mult)
        n = E.gain_xp(self.state, f, kind["xp"] * mult)
        if kind.get("levelup"):
            f["xp"] = 0
            f["lv"] += kind["levelup"]
            n += kind["levelup"]
        if n:
            self.level_up(f, n)
        self.state["stats"]["fed"] += 1
        if kind["id"] != "flakes":
            self.tank.heart(actor.x, actor.y)
        self.sounds.play("plop", 0.15, self.now)

    def fish_played(self, actor, dt):
        if self.visiting:
            return
        f = actor.f
        f["happy"] = min(100.0, f["happy"] + 1.5 * dt)
        n = E.gain_xp(self.state, f, 0.08 * dt * (1 + f["lv"] * 0.05))
        if n:
            self.level_up(f, n)
        actor.play_acc += dt
        toy = actor.toy
        if toy and actor.play_acc >= E.PLAY_PULSE:
            actor.play_acc = 0.0
            val = E.toy_play_value(self.state, f, toy.tid)
            E.earn(self.state, val)
            ty = toy.y - (4 if toy.tid == "ball" else 10)
            self.tank.float_text(toy.x, ty, "+" + E.fmt(val), (255, 214, 90))
            self.tank.burst(toy.x, ty, (255, 214, 90), 4)
            self.sounds.play("pet", 0.25, self.now)

    PET_COOLDOWN = 0.2          # max 5 pet payouts per second, however fast you click

    # ---- Fin Scratches (id 'rub'): press the button, then the first scratch on a fish starts the timer
    def rub_button(self):
        self.come_home()
        if self.rub == "ready":
            self.rub = "armed"
            self.toast(f"Hold the mouse on a fish and wiggle to scratch! You get {E.rub_secs(self.state)} seconds.",
                       (255, 190, 220), 4)
        elif self.rub == "armed":
            self.rub = "ready"
        elif self.rub == "cooldown":
            self.deny(f"Scratches are recharging. Ready in {int(self.rub_t) + 1}s.")

    def tick_rub(self, dt):
        if self.rub in ("active", "cooldown"):
            self.rub_t -= dt
            if self.rub_t <= 0:
                if self.rub == "active":
                    self.rub, self.rub_t = "cooldown", float(E.rub_cooldown(self.state))
                    self.toast("Your fish are happy and relaxed. Scratches recharge in a minute.", (255, 190, 220), 3)
                else:
                    self.rub, self.rub_t = "ready", 0.0
        if self.rub != "ready" and not E.ulv(self.state, "rub"):      # spawned: the upgrade is gone
            self.rub, self.rub_t = "ready", 0.0

    def rubbing(self, actor):
        """mouse held and moving over a fish"""
        if self.rub == "armed":
            self.rub, self.rub_t = "active", float(E.rub_secs(self.state))
        if self.rub == "active" and self.now - self.last_any_pet >= RUB_EVERY:
            self.pet(actor, rub=True)

    def pet(self, actor, rub=False):
        if not rub and self.now - self.last_any_pet < self.PET_COOLDOWN:
            return
        self.last_any_pet = self.now
        s = self.state
        f = actor.f
        hm = E.hands_mult(s)
        reward = E.pet_reward(s, f)
        if actor.beg > 0:                      # it swam over to ask for this
            reward *= CURIOUS_BONUS + E.tlv(s, "cuddle")
            actor.beg = 0.0
            actor.state, actor.timer = "wander", 0.5
            self.tank.float_text(actor.x, actor.y - 12, "Loved it!", (255, 160, 200))
            for _ in range(3):
                self.tank.heart(actor.x, actor.y - 2)
            s["stats"]["loved"] = s["stats"].get("loved", 0) + 1
        E.earn(s, reward)
        f["happy"] = min(100.0, f["happy"] + 6 * (1 + 0.1 * E.ulv(s, "hands")))
        n = E.gain_xp(s, f, 1.5 * hm)
        actor.pet_t = 0.6
        s["stats"]["pets"] += 1
        self.tank.heart(actor.x, actor.y - 2)
        self.tank.float_text(actor.x, actor.y - 6, "+" + E.fmt(reward), (255, 190, 220))
        if actor.sp.get("purrs") or actor.sp["id"] == "sunflower":
            self.sounds.play("purr", 0.55, self.now)
        else:
            self.sounds.play("pet", 0.12, self.now)
        if n:
            self.level_up(f, n)

    def pop(self, p):
        s = self.state
        val = E.pop_value(s) * (10 if p.golden else 1) * self.pop_mult(p)
        E.earn(s, val)
        s["stats"]["pops"] += 1
        self.tank.pops.remove(p)
        self.tank.burst(p.x, p.y, (255, 230, 120) if p.golden else (210, 240, 255), 10 if p.golden else 6)
        self.tank.float_text(p.x, p.y - 4, "+" + E.fmt(val), (255, 230, 120) if p.golden else (210, 240, 255))
        self.sounds.play("golden" if p.golden else "pop", 0, self.now)
        if p.golden and random.random() < MYSTERY_FROM_GOLDEN * (1 + 0.25 * E.tlv(s, "magpie")):
            self.found_mystery(p.x, p.y)
        if p.present:
            self.open_present(p.x, p.y, PRESENT_SECS)

    def open_present(self, x, y, secs):
        """a present from the Twinkle Catfish or Santa's sleigh: a gift of scales, now and then a Mystery Egg"""
        s = self.state
        amt = max(25.0, E.income(s) * secs) * E.present_mult(s)
        E.earn(s, amt)
        st = s["stats"]
        st["presents"] = st.get("presents", 0) + 1
        self.tank.float_text(x, y - 8, "+" + E.fmt(amt), (255, 140, 140))
        self.tank.burst(x, y - 3, (255, 120, 120), 10)
        self.tank.burst(x, y - 3, (120, 240, 140), 6)
        self.sounds.play("golden", 0, self.now)
        if random.random() < MYSTERY_FROM_VISITOR * (1 + 0.3 * E.tlv(s, "giftwrap")):
            self.found_mystery(x, y)
        return amt

    def catch_present(self, pr):
        if pr in self.tank.presents:
            self.tank.presents.remove(pr)
            self.open_present(pr["x"], pr["y"], SLEIGH_PRESENT_SECS)

    def open_advent(self):
        """open every advent door that's ready (missed days too)"""
        self.come_home()
        s = self.state
        ready = E.advent_ready(s)
        if not ready:
            return self.deny("No doors to open yet - come back tomorrow!")
        total = sum(E.advent_open(s, n) for n in ready)
        if ADVENT_DAYS in ready:
            self.found_mystery(self.tank.w / 2, 20)
            self.toast(f"Merry Christmas! Door 25 had +{E.fmt(total)} scales and a Mystery Egg!", (255, 120, 120), 8)
        else:
            doors = f"door {ready[0]}" if len(ready) == 1 else f"{len(ready)} doors"
            self.toast(f"You opened {doors} of the advent calendar: +{E.fmt(total)} scales!", (255, 140, 140), 6)
        self.tank.burst(self.tank.w / 2, 30, (255, 120, 120), 14)
        self.tank.burst(self.tank.w / 2, 30, (120, 240, 140), 10)
        self.sounds.play("level", 0, self.now)

    def pop_mult(self, p):
        if p.skull or p.mint or p.party:
            return SKULL_POP_MULT
        th = self.state.get("theme")
        winter = WINTER_POP_MULT * (1 + 0.25 * E.tlv(self.state, "snowflake"))
        return {"haunted": HAUNTED_POP_MULT, "harvest": HARVEST_POP_MULT, "winter": winter,
                "midnight": MIDNIGHT_POP_MULT}.get(th, 1)

    def found_mystery(self, x, y):
        s = self.state
        s["mystery"] = s.get("mystery", 0) + 1
        self.tank.float_text(x, y - 10, "Mystery Egg!", (200, 160, 255))
        self.tank.burst(x, y, (200, 160, 255), 12)
        hint = "Lay it in Shop > Hatchery." if E.ulv(s, "hatchery") else "Build the Hatchery to hatch it!"
        self.toast(f"You found a Mystery Egg! {hint}", (210, 180, 255), 6)

    # ------------------------------------------------------------ input
    def note_input(self):
        """if the player was gone 5+ minutes, greet them with what the tank made"""
        s = self.state
        if self.now - self.last_input > 300 and not self.welcome:
            self.welcome = (self.now - self.last_input, s["earned_total"] - self.input_earned)
        self.last_input = self.now
        self.input_earned = s["earned_total"]

    def mouse_down(self, pos, button):
        self.note_input()
        if self.ui.click(pos, button):
            return
        if self.visiting:                      # a friend's tank: just looking
            return
        low = self.to_low(pos)
        if low is None or self.minimized:
            return
        if button == 3:
            a = self.tank.fish_at(*low)
            if a:
                self.start_rename(a.f)
            return
        if button != 1:
            return
        self.tank_press = None
        p = self.tank.pop_at(*low)
        if p:
            self.pop(p)
            return
        if self.tank.visitor_at(*low):
            self.catch_visitor()
            return
        pr = self.tank.present_at(*low)
        if pr:
            self.catch_present(pr)
            return
        if self.tank.jar_at(*low):
            self.drag_spot = ["jar", low[0], False]
            return
        if self.tank.nest_at(*low):
            self.drag_spot = ["nest", low[0], False]
            return
        a = self.tank.fish_at(*low)
        if a and self.rub in ("armed", "active"):
            self.rubbing(a)
            return
        if a:                       # petting is click-only: one click = one pet (wiggling needs Fin Scratches)
            if self.now - self.last_pet.get(a.f["uid"], -9) > 0.25:
                self.last_pet[a.f["uid"]] = self.now
                self.pet(a)
            return
        t = self.tank.toy_at(*low)
        if t:
            self.drag_toy = t
            return
        if self.rub not in ("armed", "active"):
            self.tank_press = self.screen_mouse()       # empty water: dragging from here picks up the tank

    def mouse_up(self, pos, button):
        self.ui.release(pos)
        self.ui.drag = None
        self.ui.sb_drag = None
        self.ui.rings.release()
        self.tank_press = None
        if self.tank_move:
            self.drop_tank()
        if self.tank_stretch:
            self.drop_stretch()
        if self.food_drag:
            fid, moved = self.food_drag
            self.food_drag = None
            low = self.to_low(pos)
            if low is not None and moved:
                self.use_food(fid, min(self.tank.w - 4, max(4, low[0])))
            elif not moved:
                self.use_food(fid)                 # a normal click: drops near a hungry fish
        if self.drag_spot:
            key, _, moved = self.drag_spot
            self.drag_spot = None
            if moved:
                self.sounds.play("plop", 0, self.now)
            elif key == "jar":
                self.collect_jar()
            elif any(e["left"] <= 0 for e in self.state["eggs"]):
                self.hatch_ready()
            else:
                self.ui.panel, self.ui.tab = "shop", "hatchery"
        if self.drag_toy:
            self.drag_toy = None
            self.sounds.play("plop", 0, self.now)

    def mouse_motion(self, pos, rel, buttons):
        if self.ui.over_panel(pos) or self.to_low(pos):
            self.note_input()
        self.ui.set_mouse(pos)
        if self.ui.press and buttons[0]:
            self.ui.press_drag(pos)
            return
        if self.tank_move or self.tank_stretch:
            self.mouse_low = None
            return
        if self.tank_press:
            c = self.screen_mouse()
            if not buttons[0]:
                self.tank_press = None
            elif abs(c[0] - self.tank_press[0]) + abs(c[1] - self.tank_press[1]) >= 10:
                return self.begin_tank_move()
        if self.ui.rings.hold:
            if buttons[0]:
                self.ui.rings.drag_to(self.ui.ui_pos(pos))
                self.mouse_low = None
                return
            self.ui.rings.release()
        if self.ui.panel == "rings":
            self.mouse_low = None
            return
        if self.food_drag and buttons[0]:
            self.food_drag[1] = pos                # it's being dragged
            self.mouse_low = self.to_low(pos)
            return
        if self.ui.sb_drag is not None:
            if buttons[0]:
                self.ui.drag_scroll_to(self.ui.ui_pos(pos))
                return
            self.ui.sb_drag = None
        if self.ui.drag:
            if buttons[0]:
                self.ui.drag_to(pos)
                return
            self.ui.drag = None
        low = self.to_low(pos)
        self.mouse_low = low if not self.minimized else None
        if low is None:
            return
        if buttons[0]:
            if self.rub in ("armed", "active") and not (self.drag_spot or self.drag_toy):
                a = self.tank.fish_at(*low)
                if a:
                    self.rubbing(a)
        if self.drag_spot and buttons[0]:
            if self.drag_spot[2] or abs(low[0] - self.drag_spot[1]) > 2:
                self.drag_spot[2] = True
                self.tank.move_spot(self.drag_spot[0], low[0])
        if self.drag_toy and buttons[0]:
            t = self.drag_toy
            t.x = min(self.tank.w - 8, max(8, low[0]))
            t.st["x"] = t.x / self.tank.w

    def mouse_leave(self):
        self.mouse_low = None
        self.ui.mouse = None

    # ------------------------------------------------------------ actions
    def can_afford(self, c):
        return self.state["bubbles"] + 1e-9 >= c

    def deny(self, msg):
        self.toast(msg, (255, 150, 150), 2.5)
        self.sounds.play("nope", 0.2, self.now)

    def buy_species(self, sp_id):
        self.come_home()
        s = self.state
        if sp_id in SEASONAL_BY_ID:
            why = E.seasonal_fish_buyable(s, sp_id)
            if why == "owned":
                return self.deny("You already have one! Only one per tank.")
            if why == "season":
                return self.deny(f"Only for sale at {SEASONS[SEASONAL_BY_ID[sp_id]['season']]['name']}.")
        if len(s["fish"]) >= E.capacity(s):
            return self.deny("Tank is full! Upgrade the tank or rehome a fish.")
        c = E.species_cost(s, sp_id)
        if not E.spend(s, c):
            return self.deny("Not enough scales.")
        new = s["dex"] and sp_id not in s["dex"] and sp_id not in SEASONAL_BY_ID
        f = E.add_fish(s, sp_id)
        self.tank.sync()
        a = self.tank.fish[f["uid"]]
        a.y = 6
        a.levelfx = 2.0
        name = SPECIES_BY_ID[sp_id]["name"]
        self.toast(f"{f['name']} the {name} joined the tank!" + ("  New species! +3%" if new else ""),
                   (150, 230, 160), 5)
        if f.get("shiny"):
            self.toast(f"*** WOW, a SHINY {name}! It earns 2x scales! ***", (255, 150, 230), 8)
            self.tank.burst(a.x, a.y, (255, 200, 240), 20)
            self.sounds.play("golden", 0, self.now)
        else:
            self.sounds.play("buy", 0, self.now)
        self.morph_news(f, name)

    def buy_upgrade(self, uid):
        self.come_home()
        s = self.state
        u = UPGRADES_BY_ID[uid]
        if E.ulv(s, uid) >= u["max"]:
            return
        if not E.seasonal_ok(s, u):
            return self.deny(f"Only for sale at {SEASONS[u['season']]['name']}.")
        if not E.spend(s, E.upgrade_cost(s, uid)):
            return self.deny("Not enough scales.")
        E.remember_seasonal(s, u)
        s["upgrades"][uid] = E.ulv(s, uid) + 1
        if uid == "infinity":
            self.toast(f"Infinity Tank! Room for {E.capacity(s)} catfish.", (150, 230, 160), 5)
            self.place_pending()
        if uid == "tank":
            self.toast(f"Upgraded to {TANK_NAMES[E.ulv(s, 'tank')]}! Room for {E.capacity(s)} fish.", (150, 230, 160), 5)
            self.place_pending()
        elif uid in ("conditioner", "plants"):
            self.tank.build_static()
        elif uid == "jar" and E.ulv(s, "jar") == 1:
            self.toast("Scale Jar placed! It fills while you're away - click it to collect.", (255, 214, 90), 6)
        elif uid == "hatchery" and E.ulv(s, "hatchery") == 1:
            self.toast("Hatchery built! Lay an egg in Shop > Hatchery.", (255, 214, 90), 6)
        self.sounds.play("buy", 0, self.now)

    # ------------------------------------------------------------ jar & hatchery
    def collect_jar(self):
        self.come_home()
        amt = E.collect_jar(self.state)
        if amt < 1:
            self.toast("The Scale Jar is still filling up.", (200, 200, 230), 2.5)
            return 0
        jx, jy = self.tank.jar_pos()
        self.tank.float_text(jx + 6, jy - 14, "+" + E.fmt(amt), (255, 214, 90))
        self.tank.burst(jx, jy - 10, (255, 214, 90), 14)
        self.sounds.play("golden", 0, self.now)
        return amt

    def hatch_ready(self):
        self.come_home()
        s = self.state
        ready = [e for e in s["eggs"] if e["left"] <= 0]
        total = 0.0
        nx, ny = self.tank.nest_pos()
        levels = 0.0
        lv_before = {f["uid"]: f["lv"] for f in s["fish"]}
        empties = 0
        babies = []
        relay = [e["c"] for e in ready if e["c"] != "mystery"]
        for e in ready:
            out = E.hatch(s, e)
            if out.get("mystery"):
                self.mystery_message(out)
            if out["empty"]:
                empties += 1
                continue
            levels += E.clutch_levels(s, e["c"])
            total += out["amt"]
            if out["baby"]:
                babies.append(out["baby"])
            for _ in range(3):
                self.tank.burst(nx, ny - 6, CLUTCHES_BY_ID[e["c"]]["color"], 6)
            self.tank.spawn_fry(nx, ny - 4, {"quick": 5, "class": 9, "golden": 14}.get(e["c"], 6),
                                CLUTCHES_BY_ID[e["c"]]["color"])
        if empties:
            self.toast("No fry came out of " + ("an egg" if empties == 1 else f"{empties} eggs") +
                       " this time. Better luck next egg!", (200, 200, 230), 5)
        if ready and E.ulv(s, "autonest") and not s.get("autonest_off"):
            laid = 0
            for cid in relay:
                if E.lay(s, cid):
                    laid += 1
            if laid:
                self.toast(f"Auto-Nest laid {laid} new egg{'s' if laid > 1 else ''}.", (200, 220, 255), 4)
        self.tank.sync()
        for b in babies:
            name = SPECIES_BY_ID[b["sp"]]["name"]
            if b in s["fish"]:
                a = self.tank.fish.get(b["uid"])
                if a:
                    a.x, a.y, a.levelfx = nx, ny - 6, 2.0
                self.toast(f"A baby {name} hatched! Say hi to {b['name']}." +
                           ("  It's SHINY!" if b.get("shiny") else "") + (f"  It's {MORPHS_BY_ID[b['morph']]['name']}!" if b.get("morph") else ""), (150, 230, 160), 6)
            else:
                self.toast(f"A baby {name} hatched, but the tank is full!", (255, 200, 150), 6)
        if babies:
            self.sounds.play("golden", 0, self.now)
        if total > 0:
            for f in s["fish"]:
                a = self.tank.fish.get(f["uid"])
                if a and f["lv"] > lv_before.get(f["uid"], f["lv"]):
                    a.levelfx = 2.0
            self.tank.float_text(nx - 4, ny - 12, "+" + E.fmt(total), (255, 214, 90))
            grow = f"every fish +{levels:.1f} levels" if levels >= 1 else "every fish got XP"
            self.toast(f"Hatched {len(ready)} egg{'s' if len(ready) > 1 else ''}! +{E.fmt(total)} scales, {grow}",
                       (255, 230, 150), 6)
            self.sounds.play("level", 0, self.now)
        return total

    def mystery_message(self, out):
        b = out.get("baby")
        msg = {"empty": ("The Mystery Egg was empty... spooky!", (200, 200, 230)),
               "scales": (f"The Mystery Egg was full of scales! +{E.fmt(out['amt'])}", (255, 214, 90)),
               "levels": ("The Mystery Egg made every fish grow 2 levels!", (150, 230, 160))}.get(out["mystery"])
        if out["mystery"] == "rare" and b:
            msg = (f"WOW! The Mystery Egg hatched a brand new species: {SPECIES_BY_ID[b['sp']]['name']}!",
                   (255, 150, 230))
        elif out["mystery"] == "baby" and b:
            msg = (f"The Mystery Egg hatched a baby {SPECIES_BY_ID[b['sp']]['name']}!" +
                   ("  It's SHINY!" if b.get("shiny") else "") + (f"  It's {MORPHS_BY_ID[b['morph']]['name']}!" if b.get("morph") else ""), (210, 180, 255))
        if msg:
            self.toast(msg[0], msg[1], 7)

    def toggle_autonest(self):
        self.come_home()
        s = self.state
        s["autonest_off"] = not s.get("autonest_off")
        self.toast("Auto-Nest paused - pick any egg you like." if s["autonest_off"] else
                   "Auto-Nest is back on.", (200, 220, 255), 4)

    def remove_egg(self, egg):
        """take an egg out of the nest (to swap it for a different one)"""
        self.come_home()
        s = self.state
        if egg not in s["eggs"]:
            return
        s["eggs"].remove(egg)
        if egg["c"] == "mystery":
            s["mystery"] = s.get("mystery", 0) + 1
            self.toast("Mystery Egg put back in your stash.", (210, 180, 255), 3)
        else:
            self.toast(f"{CLUTCHES_BY_ID[egg['c']]['name']} removed from the nest.", (200, 200, 230), 3)

    def collect_all(self):
        self.come_home()
        got = 0
        if E.ulv(self.state, "jar") and self.state["jar"] >= 1:
            got += self.collect_jar()
        if any(e["left"] <= 0 for e in self.state["eggs"]):
            got += self.hatch_ready() + 1
        if not got:
            self.toast("Nothing to collect yet.", (200, 200, 230), 2)

    # ------------------------------------------------------------ visitors
    def visitor_arrived(self, kind):
        if self.visiting:
            return
        self.toast(f"A {kind['name']} is visiting! Click it for a gift.", (170, 230, 255), 6)
        self.sounds.play("pet", 0, self.now)

    def catch_visitor(self):
        v = self.tank.visitor
        if not v:
            return
        kind = v["v"]
        amt = (max(25.0, E.income(self.state) * kind["secs"]) * (1 + 0.5 * E.tlv(self.state, "friends")) * (1 + 0.5 * E.tlv(self.state, "giftbag"))
               * (1 + E.ulv(self.state, "bait")) * (1 + 0.6 * E.ulv(self.state, "treats")) * E.gift_mult(self.state))
        E.earn(self.state, amt)
        st = self.state["stats"]
        st["visitors"] = st.get("visitors", 0) + 1
        self.tank.float_text(v["x"], v["y"] - 8, "+" + E.fmt(amt), (255, 214, 90))
        self.tank.burst(v["x"], v["y"] - 3, (255, 230, 150), 12)
        self.tank.visitor = None
        self.toast(f"The {kind['name']} left you a gift: +{E.fmt(amt)} scales!", (255, 230, 150), 5)
        chance = kind.get("treasure", MYSTERY_FROM_VISITOR)
        if kind.get("treasure"):
            chance *= 1 + 0.15 * E.tlv(self.state, "treasure")
        if random.random() < chance:
            self.found_mystery(v["x"], v["y"])
        self.sounds.play("golden", 0, self.now)

    # ------------------------------------------------------------ renaming (needs keyboard focus)
    NAME_MAX = 14

    # ------------------------------------------------------------ photo & share codes
    def take_photo(self):
        """a picture of the tank, saved in Pictures > Desktop Aquarium"""
        low = self.tank.draw().copy()
        k = 4
        big = pygame.transform.scale(low, (low.get_width() * k, low.get_height() * k))
        from .pixfont import PixelFont
        name = (self.visiting or self.state).get("tank_name")
        f = PixelFont(3)
        if name:
            img = f.render(name, True, (60, 40, 12))
            rr = pygame.Rect(0, 0, img.get_width() + 30, img.get_height() + 14)
            rr.midbottom = (big.get_width() // 2, big.get_height() - 2)
            pygame.draw.rect(big, (110, 80, 30), rr)
            pygame.draw.rect(big, (214, 172, 80), rr.inflate(-4, -4))
            big.blit(img, img.get_rect(center=rr.center))
        cap = PixelFont(2).render("Desktop Aquarium  " + time.strftime("%Y-%m-%d"), True, (230, 235, 245))
        big.blit(cap, (big.get_width() - cap.get_width() - 14, 18))
        folder = os.path.join(winutil.pictures_dir(), "Desktop Aquarium")
        try:
            os.makedirs(folder, exist_ok=True)
            path = save_png(big, os.path.join(folder, time.strftime("tank %Y-%m-%d %H-%M-%S.png")))
        except OSError:
            return self.deny("Couldn't save the photo.")
        self.tank.burst(self.tank.w / 2, 20, (255, 255, 255), 16)
        self.sounds.play("buy", 0, self.now)
        self.toast("Photo saved in Pictures > Desktop Aquarium!", (150, 230, 160), 5)
        if not self.photo_dir_opened and not os.environ.get("DA_STATUS_FILE") and not os.environ.get("SDL_VIDEODRIVER") == "dummy":
            self.photo_dir_opened = True
            winutil.open_folder(folder)
        return path

    def copy_backup(self):
        """web version: the whole save as a code, to keep somewhere safe"""
        self.save()
        code = share.backup_code(self.state)
        self.open_modal("show", f"Your backup code ({len(code)} letters). Tap Copy, then paste it into a note or "
                                f"an email to yourself.", code)

    def open_modal(self, kind, title, text="", ok_label="OK"):
        """web: the long-text box (Chrome's own boxes cut long codes). kind says what to do with the answer."""
        mode = "show" if kind == "show" else "paste"
        if webstore.modal(title, text, mode, ok_label):
            self.modal = kind
        elif kind != "show":                  # no box possible: fall back to the browser's own
            answer = webstore.ask(title, text)
            if answer is not None:
                self.modal_answer(kind, answer)
        else:
            webstore.ask(title, text)

    def tick_modal(self):
        if not getattr(self, "modal", None):
            return
        r = webstore.modal_result()
        if r is None:
            return
        kind, self.modal = self.modal, None
        ok, text = r
        if ok and kind != "show":
            self.modal_answer(kind, text)

    def modal_answer(self, kind, text):
        if kind == "restore":
            self.restore_backup(text)
        elif kind == "visit":
            self.visit_pasted(text)

    def web_copy(self, text, done_msg, fallback_title):
        """put text on the phone's clipboard; if the phone says no, show it in a box to copy by hand"""
        if len(text) > 200:                   # long: the full-screen box, which never cuts it
            return self.open_modal("show", fallback_title, text)
        self.copying = None
        if webstore.copy(text):
            self.copying = dict(text=text, done=done_msg, title=fallback_title, t=self.now)
        else:
            webstore.ask(fallback_title, text)

    def tick_copy(self):
        c = getattr(self, "copying", None)
        if not c:
            return
        r = webstore.copy_result()
        if r == "ok":
            self.copying = None
            self.toast(c["done"], (150, 230, 160), 7)
        elif r == "fail" or self.now - c["t"] > 3:
            self.copying = None
            webstore.ask(c["title"], c["text"])

    def restore_backup(self, text=None):
        """web version: replace this tank with the one in a backup code"""
        if text is None:
            if self.web:
                self.open_modal("restore", "Paste your backup code below, then press Restore. "
                                           "This replaces the tank you have now.", "", "Restore")
                return False
            text = winutil.get_clipboard()
            if text is None:
                return False
        s = share.read_backup(text)
        if s is None:
            if share.backup_problem(text) == "cut":
                self.deny("That backup code is cut short or changed. Copy all of it, then try again.")
            else:
                self.deny("That isn't a backup code. Backup codes start with DAS.")
            return False
        webstore.write("save", json.dumps(s))
        self.state = self.load()
        self.state["settings"]["tank_pos"] = None
        self.tank.state = self.state
        self.tank.build_static()
        self.tank.sync()
        self.sounds.settings = self.state["settings"]
        self.relayout()
        self.save()
        self.toast("Tank restored from your backup code!", (150, 230, 160), 6)
        return True

    def copy_tank_code(self):
        code = share.encode(self.state)
        if self.web:
            self.web_copy(code, "Tank code copied! Paste it to a friend so they can visit your tank.",
                          "Your tank code. Copy it and send it to a friend:")
            return code
        if winutil.set_clipboard(code):
            self.toast("Tank code copied! Paste it to a friend so they can visit your tank.", (150, 230, 160), 6)
        else:
            self.deny("Couldn't copy to the clipboard.")
        return code

    def visit_from_clipboard(self):
        if self.web:
            return self.open_modal("visit", "Paste your friend's tank code below, then press Visit.", "", "Visit")
        return self.visit_pasted(winutil.get_clipboard())

    def visit_pasted(self, text):
        if text is None:
            return None
        if ONLINE_ID.match((text or "").strip()):
            return self.visit_online(text.strip())
        return self.visit(text)

    # ---- the tank server. Nothing is sent until you press Share.
    def tick_online(self, dt):
        for r in self.online.poll():
            getattr(self, "online_" + r["kind"])(r)
        me = self.state.get("online")
        if not me or not me.get("open", True):
            return
        self.sync_t -= dt
        if self.sync_t <= 0:
            self.sync_t = SYNC_EVERY
            code = share.encode(self.state)
            if code != me.get("sent"):
                self.online.send("sync", "PUT", f"/v1/tanks/{me['id']}", dict(code=code), me["key"], ctx=code)

    def copy_short_code(self):
        me = self.state.get("online")
        if me and self.web:
            self.web_copy(me["id"], f"Copied {me['id']}!", "Your tank code:")
            return
        if me and winutil.set_clipboard(me["id"]):
            self.toast(f"Copied {me['id']}!", (150, 230, 160), 3)

    def share_tank(self):
        me = self.state.get("online")
        if (me and me.get("open", True)) or not self.online.enabled:
            return
        code = share.encode(self.state)
        if me:                              # it already has its code: just open it again
            sent = self.online.send("reopen", "PUT", f"/v1/tanks/{me['id']}", dict(code=code), me["key"], ctx=code)
        else:
            sent = self.online.send("share", "POST", "/v1/tanks", dict(code=code), ctx=code)
        if sent:
            self.toast("Opening your tank...", (200, 220, 255), 3)

    def online_share(self, r):
        d = r["data"] or {}
        tid, key = d.get("id"), d.get("key")
        if r["status"] == "busy":
            return self.deny("Too many tries. Wait a minute, then try again.")
        if r["status"] != "ok" or not (isinstance(tid, str) and ONLINE_ID.match(tid) and isinstance(key, str)
                                       and re.fullmatch("[0-9a-f]{64}", key)):
            return self.deny("Couldn't reach the tank server. Try again in a bit.")
        self.state["online"] = dict(id=tid, key=key, sent=r["ctx"], open=True)
        self.sync_t = SYNC_EVERY
        self.save()
        self.toast(f"Your tank code is {tid}. It's yours for good!", (150, 230, 160), 8)
        self.sounds.play("level", 0, self.now)

    def online_reopen(self, r):
        me = self.state.get("online")
        if not me:
            return
        if r["status"] == "ok":
            me.update(open=True, sent=r["ctx"])
            self.sync_t = SYNC_EVERY
            self.save()
            self.toast(f"Your tank is open again. Its code is still {me['id']}.", (150, 230, 160), 6)
        elif r["status"] in ("notfound", "denied"):
            self.state["online"] = None
            self.save()
            self.toast("Your old code is gone from the server. Press Open my tank for a new one.", (255, 190, 140), 8)
        elif r["status"] == "busy":
            self.deny("Too many tries. Wait a minute, then try again.")
        else:
            self.deny("Couldn't reach the tank server. Try again in a bit.")

    def online_sync(self, r):
        me = self.state.get("online")
        if not me:
            return
        if r["status"] == "ok":
            me["sent"] = r["ctx"]
        elif r["status"] in ("notfound", "denied"):
            self.state["online"] = None
            self.toast("Your tank's code is no longer on the server. Press Open my tank for a new one.", (255, 190, 140), 8)

    def stop_sharing(self):
        me = self.state.get("online")
        if me and me.get("open", True) and self.online.send("stop", "POST", f"/v1/tanks/{me['id']}/close", key=me["key"]):
            self.toast("Closing your tank...", (200, 220, 255), 3)

    def online_stop(self, r):
        me = self.state.get("online")
        if not me:
            return
        if r["status"] == "ok":
            me.update(open=False, sent=None)
            self.save()
            self.toast(f"Your tank is closed. Its code {me['id']} stays yours.", (200, 200, 230), 5)
        elif r["status"] in ("notfound", "denied"):
            self.state["online"] = None
            self.save()
            self.toast("Your tank is off the server.", (200, 200, 230), 4)
        else:
            self.deny("Couldn't reach the tank server, so your tank is still open. Try again in a bit.")

    def start_code_entry(self):
        if not self.online.enabled:
            return
        self.start_rename({"_code": True, "name": "", "named": False})

    def visit_online(self, tid, friend=None):
        if not self.online.enabled:
            return self.deny("The tank server isn't available.")
        if self.online.send("lookup", "GET", f"/v1/tanks/{tid}", ctx=dict(id=tid, friend=friend)):
            self.toast(f"Looking for tank {tid}...", (200, 220, 255), 2)

    def online_lookup(self, r):
        tid, friend = r["ctx"]["id"], r["ctx"]["friend"]
        code = (r["data"] or {}).get("code")
        vs = None
        if r["status"] == "ok" and isinstance(code, str):
            vs = self.visit(code, quiet=True, tid=tid)
            if vs and friend is not None:
                friend.update(code=self.visit_code, fish=len(vs["fish"]), tank=vs["tank_name"], saved=int(time.time()))
        if vs:
            return
        if friend is not None:                        # no luck: show the copy we kept
            why = ("is closed right now" if r["status"] == "notfound" else "couldn't be reached")
            self.visit(friend["code"], quiet=True)
            return self.toast(f"{friend['name']}'s tank {why}, so this is the copy you saved.", (255, 190, 140), 6)
        if r["status"] == "notfound":
            return self.deny(f"There's no open tank with the code {tid}.")
        if r["status"] == "busy":
            return self.deny("Too many tries. Wait a minute, then try again.")
        self.deny("Couldn't reach the tank server. Try again in a bit.")

    def report_tank(self):
        if not self.visit_id:
            return
        self.online.send("report", "POST", f"/v1/tanks/{self.visit_id}/report")
        self.toast("Thanks. It's been reported.", (200, 200, 230), 4)
        self.leave_visit()

    def online_report(self, r):
        pass

    def online_forget(self, r):
        pass

    def visit(self, text, quiet=False, tid=None):
        try:
            vs = share.decode(text, self.state["settings"])
        except ValueError:
            if quiet:
                return None
            return self.deny("Copy a friend's tank code first, then press Visit.")
        if self.visiting:
            self.leave_visit()
        self.visit_code = share.clean_code(text)
        self.visit_id = tid
        self.ui.panel = None
        self.my_tank = self.tank
        t = Tank(self, self.tank_rect.w // self.S)
        t.state = vs
        t.view_only = True
        t.fish.clear()
        t.toys.clear()
        t.build_static()
        t.sync()
        self.tank = t
        self.visiting = vs
        self.toast(f"Visiting {vs['tank_name'] or 'a friend' + chr(39) + 's tank'}! Press Back to my tank when you're done.",
                   (200, 220, 255), 6)
        return vs

    def come_home(self):
        """anything that changes your own tank happens there: stop visiting first"""
        if self.visiting:
            self.leave_visit()

    def leave_visit(self):
        if not self.visiting:
            return
        self.visiting = None
        self.visit_code = None
        self.visit_id = None
        self.tank = self.my_tank
        self.my_tank = None
        if self.tank.w != self.tank_rect.w // self.S:
            self.tank.resize(self.tank_rect.w // self.S)
        self.tank.sync()

    # ---- the saved friends list. A saved tank is a snapshot: how it looked when the code was copied.
    def friend_for_visit(self):
        """(what the banner offers, the saved friend it's about): 'saved', 'update' or 'new'"""
        friends = self.state["friends"]
        for f in friends:
            if self.visit_id and f.get("id") == self.visit_id:
                return "saved", f
            if f["code"] == self.visit_code and (f.get("id") or not self.visit_id):
                return "saved", f
        name = self.visiting.get("tank_name")
        for f in friends:
            if name and f["tank"] == name and not f.get("id"):
                return "update", f
        return "new", None

    def save_friend(self):
        if not self.visiting:
            return
        friends = self.state["friends"]
        kind, f = self.friend_for_visit()
        vs = self.visiting
        if kind == "saved":
            return
        if kind == "update":
            f.update(code=self.visit_code, fish=len(vs["fish"]), saved=int(time.time()))
            if self.visit_id:
                f["id"] = self.visit_id
            return self.toast(f"Updated {f['name']} with this newer tank.", (150, 230, 160), 4)
        if len(friends) >= share.MAX_FRIENDS:
            return self.deny(f"Your friends list is full ({share.MAX_FRIENDS}). Remove someone first.")
        name = vs.get("tank_name")
        if not name:
            taken = {x["name"] for x in friends}
            name = next(f"Friend {i}" for i in range(1, share.MAX_FRIENDS + 2) if f"Friend {i}" not in taken)
        entry = dict(name=name, tank=vs.get("tank_name", ""), code=self.visit_code, fish=len(vs["fish"]),
                     saved=int(time.time()))
        if self.visit_id:
            entry["id"] = self.visit_id
        friends.append(entry)
        self.toast(f"Saved {name}! Find them under Shop > My Tank.", (150, 230, 160), 5)
        self.sounds.play("buy", 0, self.now)

    def visit_friend(self, f):
        if f.get("id") and self.online.enabled:
            return self.visit_online(f["id"], friend=f)
        return self.visit(f["code"])

    def friend_new_code(self, f):
        """they sent a newer code: copy it, press New code"""
        text = winutil.get_clipboard()
        try:
            vs = share.decode(text, self.state["settings"])
        except ValueError:
            return self.deny(f"Copy {f['name']}'s newest tank code first, then press New code.")
        code = share.clean_code(text)
        if code == f["code"]:
            return self.toast(f"That's the code you already have for {f['name']}.", (200, 200, 230), 4)
        f.update(code=code, tank=vs["tank_name"], fish=len(vs["fish"]), saved=int(time.time()))
        self.toast(f"Updated {f['name']}'s tank!", (150, 230, 160), 4)
        self.sounds.play("buy", 0, self.now)

    def remove_friend(self, f):
        self.state["friends"] = [x for x in self.state["friends"] if x is not f]
        self.toast(f"Removed {f['name']}.", (200, 200, 230), 3)

    def rename_friend(self, f):
        self.start_rename({"_friend": f, "name": f["name"], "named": False})

    def morph_news(self, f, name):
        m = MORPHS_BY_ID.get(f.get("morph"))
        if m:
            big = "*** " if m["mult"] >= 2 else ""
            self.toast(f"{big}A rare {m['name']} {name}! It earns {m['mult']:g}x scales!{big[::-1]}", m["col"], 8)

    def start_tank_name(self):
        name = self.state.get("tank_name", "")
        self.start_rename({"_tank": True, "name": name, "named": bool(name)})

    def start_rename(self, f):
        self.come_home()
        self.stop_search()                  # typing goes to the name now, not the Shop search box
        self.renaming = f
        self.rename_text = f["name"]
        if self.web:                        # the phone's own text box and keyboard
            if f.get("_code"):
                title = "Type your friend's 6-digit tank code"
            elif f.get("_friend"):
                title = "Name this friend"
            elif f.get("_tank"):
                title = "Name your tank (leave empty for no name)"
            else:
                title = f"Name your {SPECIES_BY_ID[f['sp']]['name']} (leave empty to remove its name)"
            answer = webstore.ask(title, f["name"])
            if answer is None:
                return self.finish_rename(False)
            self.rename_text = ""
            self.text_input(answer.strip())
            return self.finish_rename(True)
        self.prev_fg = winutil.foreground()
        winutil.set_activatable(self.hwnd, True)
        pygame.key.start_text_input()

    def finish_rename(self, save):
        f = self.renaming
        if f is None:
            return
        name = self.rename_text.strip()
        if f.get("_tank"):
            if save:
                self.state["tank_name"] = name
                self.toast(f"Your tank is now called {name}!" if name else "Tank name removed.", (150, 230, 160), 3)
            name, save = "", False                 # nothing else to do for a fish
        if f.get("_friend"):
            if save and name:
                f["_friend"]["name"] = name
            name, save = "", False
        if f.get("_code"):
            typed = name if save else None
            name, save = "", False
            if typed is not None and not ONLINE_ID.match(typed):
                self.deny("A tank code is 6 digits.")
            elif typed is not None:
                self.visit_online(typed)
        if save and name:
            f["name"] = name
            f["named"] = True
            self.toast(f"Say hi to {name}!", (150, 230, 160), 3)
        elif save:                    # saved with an empty box = remove the name tag
            self.clear_name(f)
        self.renaming = None
        pygame.key.stop_text_input()
        winutil.set_activatable(self.hwnd, False)
        if self.prev_fg and self.prev_fg != self.hwnd:
            winutil.restore_foreground(self.prev_fg)
        self.prev_fg = None

    def clear_name(self, f):
        """take a fish's custom name away (it gets a normal random name back, no tag)"""
        taken = {x["name"] for x in self.state["fish"] if x is not f}
        pool = [n for n in FISH_NAMES if n not in taken] or FISH_NAMES
        f["name"] = random.choice(pool)
        f["named"] = False
        self.toast("Name tag removed.", (200, 200, 230), 3)

    def remove_name(self):
        self.rename_text = ""
        self.finish_rename(True)

    # ---- Shop search box: typing needs the window to take the keyboard, like renaming a fish
    def start_search(self):
        if self.searching:
            return
        if self.renaming is not None:
            self.finish_rename(False)
        if self.web:
            answer = webstore.ask("Search the Shop", self.ui.search)
            if answer is not None:
                self.ui.search = ""
                self.searching = True
                self.text_input(answer.strip())
                self.searching = False
            return
        self.searching = True
        self.prev_fg = winutil.foreground()
        winutil.set_activatable(self.hwnd, True)
        pygame.key.start_text_input()

    def stop_search(self):
        if not self.searching:
            return
        self.searching = False
        pygame.key.stop_text_input()
        winutil.set_activatable(self.hwnd, False)
        if self.prev_fg and self.prev_fg != self.hwnd:
            winutil.restore_foreground(self.prev_fg)
        self.prev_fg = None

    def key_down(self, e):
        if self.visiting and e.key == pygame.K_ESCAPE:
            return self.leave_visit()
        if self.searching:
            if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.stop_search()
            elif e.key == pygame.K_ESCAPE:
                self.ui.search = ""
                self.stop_search()
            elif e.key == pygame.K_BACKSPACE:
                self.ui.search = self.ui.search[:-1]
            return
        if self.renaming is None:
            if e.key == pygame.K_ESCAPE:
                self.ui.panel = None
            return
        if self.renaming.get("_code") and e.key == pygame.K_v and getattr(e, "mod", 0) & (pygame.KMOD_CTRL | pygame.KMOD_META):
            return self.paste_tank_code()
        if e.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.finish_rename(True)
        elif e.key == pygame.K_ESCAPE:
            self.finish_rename(False)
        elif e.key == pygame.K_BACKSPACE:
            self.rename_text = self.rename_text[:-1]

    def text_input(self, txt):
        if self.searching:
            from .pixfont import _GLYPHS
            for ch in txt:
                if (ch in _GLYPHS or ch.upper() in _GLYPHS) and len(self.ui.search) < 24:
                    self.ui.search += ch
            return
        if self.renaming is None:
            return
        from .pixfont import _GLYPHS
        for ch in txt:
            if self.renaming.get("_code"):
                if ch.isdigit() and ch.isascii() and len(self.rename_text) < 6:
                    self.rename_text += ch
                continue
            limit = 22 if self.renaming.get("_tank") else self.NAME_MAX
            if ch in _GLYPHS and len(self.rename_text) < limit:
                self.rename_text += ch

    # ------------------------------------------------------------ themes
    def theme_action(self, tid):
        self.come_home()
        s = self.state
        th = THEMES_BY_ID[tid]
        if tid not in s["themes"]:
            if not E.theme_visible(s, tid):
                return self.deny(f"Only for sale at {SEASONS[th['season']]['name']}.")
            if not E.spend(s, E.theme_cost(s, tid)):
                return self.deny("Not enough scales.")
            s["themes"].append(tid)
            E.remember_seasonal(s, th)
            self.toast(f"Unlocked {th['name']}! +{th['bonus']}% scales forever.", (150, 230, 160), 5)
            self.sounds.play("buy", 0, self.now)
        s["theme"] = tid
        self.tank.build_static()

    def lay_clutch(self, cid):
        self.come_home()
        s = self.state
        if len(s["eggs"]) >= E.egg_slots(s):
            return self.deny("All nest slots are full. Upgrade the Hatchery for more.")
        if not E.lay(s, cid):
            return self.deny("You don't have a Mystery Egg.")
        self.toast(f"{CLUTCHES_BY_ID[cid]['name']} laid! Hatches in {E.fmt_time(E.clutch_time(s, cid))}.",
                   (255, 230, 150), 4)
        self.sounds.play("plop", 0, self.now)

    def buy_toy(self, tid):
        self.come_home()
        s = self.state
        if E.toy_lv(s, tid) >= TOY_MAX_LEVEL:
            return
        if not E.seasonal_ok(s, TOYS_BY_ID[tid]):
            return self.deny(f"Only for sale at {SEASONS[TOYS_BY_ID[tid]['season']]['name']}.")
        if not E.spend(s, E.toy_cost(s, tid)):
            return self.deny("Not enough scales.")
        E.remember_seasonal(s, TOYS_BY_ID[tid])
        if tid in s["toys"]:
            s["toys"][tid]["lv"] += 1
        else:
            s["toys"][tid] = dict(lv=1)
            self.toast(f"New toy: {TOYS_BY_ID[tid]['name']}! (drag it to move it)", (150, 230, 160), 5)
        self.tank.sync()
        self.sounds.play("buy", 0, self.now)

    def rehome(self, uid):
        """sell a fish from the tank"""
        self.come_home()
        s = self.state
        if len(s["fish"]) <= 1 and not s.get("pending"):
            return
        f = next((x for x in s["fish"] if x["uid"] == uid), None)
        if not f:
            return
        refund = E.sell_value(s, f)
        s["fish"].remove(f)
        E.earn(s, refund)
        self.toast(f"Sold {f['name']} to a good home. (+{E.fmt(refund)})", (200, 200, 230))
        self.place_pending()
        self.tank.sync()

    def grew_up(self, f):
        a = self.tank.fish.get(f["uid"])
        if a:
            a.levelfx = 2.5
            self.tank.burst(a.x, a.y, (255, 240, 150), 14)
            self.tank.float_text(a.x, a.y - 8, "All grown up!", (150, 230, 160))
        self.toast(f"{f['name']} grew up into a big {SPECIES_BY_ID[f['sp']]['name']}!", (150, 230, 160), 5)
        self.sounds.play("level", 0.3, self.now)

    def place_pending(self):
        """move waiting hatchlings into the tank while there's room"""
        s = self.state
        while s.get("pending") and len(s["fish"]) < E.capacity(s):
            b = s["pending"].pop(0)
            E.start_growing(b)
            s["fish"].append(b)
            a_x, a_y = self.tank.nest_pos()
            self.tank.sync()
            a = self.tank.fish.get(b["uid"])
            if a:
                a.x, a.y = a_x, a_y - 6
            self.toast(f"{b['name']} the baby {SPECIES_BY_ID[b['sp']]['name']} moved into the tank!",
                       (150, 230, 160), 5)
        self.tank.sync()

    def sell_pending(self):
        """sell the hatchling that has no room"""
        s = self.state
        if not s.get("pending"):
            return
        b = s["pending"][0]
        val = E.sell_value(s, b)
        s["pending"].pop(0)
        E.earn(s, val)
        self.toast(f"Sold the baby {SPECIES_BY_ID[b['sp']]['name']}. (+{E.fmt(val)})", (200, 200, 230))
        self.sounds.play("buy", 0, self.now)

    # ------------------------------------------------------------ pearl tree
    def buy_tree(self, nid):
        from .data import PEARL_TREE, PEARL_TREE_BY_ID
        st = E.tree_state(self.state, nid)
        if st == "locked":
            n = PEARL_TREE_BY_ID[nid]
            return self.deny(f"Unlock {PEARL_TREE_BY_ID[n['req']]['name']} first.")
        if st == "poor":
            return self.deny("Not enough pearls. Spawn again to earn more!")
        if st == "season":
            return self.deny("Christmas rings are only for sale at Christmas.")
        seen = {n["id"] for n in PEARL_TREE if E.tree_visible(self.state, n["id"])}
        if E.tree_buy(self.state, nid):
            new = [n["id"] for n in PEARL_TREE if E.tree_visible(self.state, n["id"]) and n["id"] not in seen]
            self.ui.rings.bought(nid, new)
            if new:
                self.toast(f"You found {len(new)} new ring{'s' if len(new) > 1 else ''}!", (230, 220, 255), 4)
            self.sounds.play("level", 0, self.now)

    # ------------------------------------------------------------ limited-edition feasts
    def serve_feast(self, fid):
        self.come_home()
        s = self.state
        f = FEASTS_BY_ID[fid]
        if not E.in_season(f["season"]):
            return self.deny(f"Only served at {SEASONS[f['season']]['name']}.")
        if self.tank.feast:
            return self.deny("Let them finish this one first!")
        if self.now < self.food_cd.get(fid, 0):
            return self.deny("The kitchen needs a little longer.")
        if not E.spend(s, E.feast_cost(s, f)):
            return self.deny("Not enough scales.")
        self.food_cd[fid] = self.now + E.feast_cooldown(s, f)
        self.tank.start_feast(f, E.feast_bites(s, f))
        if f.get("buff"):
            name, dur = f["buff"]
            s["buffs"][name] = s["buffs"].get(name, 0) + dur
        self.toast(f"{f['name']}! Everyone's coming to eat!", (255, 200, 120), 5)
        self.sounds.play("golden", 0, self.now)

    def feast_bite(self, actor, f):
        """a fish takes a bite: it gets fed and sheds scales"""
        self.fish_ate(actor, f)
        val = max(1.0, E.income(self.state) * f["bite_secs"])
        E.earn(self.state, val)
        self.tank.float_text(actor.x, actor.y - 6, "+" + E.fmt(val), (255, 200, 120))

    def food_press(self, fid):
        """food button pressed: a quick click feeds like before, dragging lets you drop it where you want"""
        self.food_drag = [fid, None]

    def use_food(self, fid, x=None):
        self.come_home()
        s = self.state
        kind = FOODS_BY_ID[fid]
        if s["earned_total"] < kind["unlock"]:
            return
        if self.now < self.food_cd.get(fid, 0):
            return
        c = E.food_cost(s, fid)
        if not E.spend(s, c):
            return self.deny("Not enough scales.")
        self.food_cd[fid] = self.now + kind["cooldown"]
        self.tank.drop_food(kind, x)
        if kind.get("buff"):
            name, dur = kind["buff"]
            s["buffs"][name] = s["buffs"].get(name, 0) + dur
            self.toast(f"{kind['name']}: {kind['desc'].split('.')[0]}!", (255, 220, 120))
        self.sounds.play("plop", 0, self.now)

    def toggle_chill(self):
        s = self.state
        s["chill"] = not s["chill"]
        self.toast("Chill mode ON: needs paused, no pop-bubbles." if s["chill"] else "Chill mode OFF.",
                   (170, 210, 255))

    def spawn(self):
        self.come_home()
        s = self.state
        pearls = E.pearls_for(s)
        if pearls <= 0:
            return
        keep = dict(s)
        keep["pearls"] = s["pearls"] + pearls
        keep["spawns"] = s["spawns"] + 1
        self.state = E.new_state(keep=keep)
        self.state["chill"] = s["chill"]
        self.tank.state = self.state
        self.tank.foods.clear()
        self.tank.pops.clear()
        self.tank.feast = None
        self.sounds.settings = self.state["settings"]
        self.tank.sync()
        self.save()
        self.toast(f"Spawning Season! +{pearls} pearls to spend on the Ring Tree.", (230, 220, 255), 8)
        self.ui.open_rings()
        self.sounds.play("level", 0, self.now)

    def reset_save(self):
        me = self.state.get("online")
        if me and me.get("open", True):     # a fresh start closes your tank. The code stays yours.
            self.online.send("forget", "POST", f"/v1/tanks/{me['id']}/close", key=me["key"])
        settings = self.state["settings"]
        self.state = E.new_state()
        self.state["settings"] = settings
        if me:
            self.state["online"] = dict(id=me["id"], key=me["key"], sent=None, open=False)
        self.tank.state = self.state
        self.tank.sync()
        self.save()
        self.toast("Fresh tank. Hi again, Sunny!", (255, 220, 120))

    def change_setting(self, key, value):
        self.state["settings"][key] = value
        if key in ("align", "monitor"):
            self.state["settings"]["tank_pos"] = None      # back to the bottom of the screen
        if key == "light":
            self.tank._tint_key = None
            self.tank.night_check = 0.0
        if key in ("width", "align", "scale", "monitor", "uiscale"):
            self.relayout()
        elif key in ("opacity", "topmost"):
            winutil.style_overlay(self.hwnd, KEY, self.state["settings"]["opacity"], self.state["settings"]["topmost"])

    def quit(self):
        self.running = False

    # ------------------------------------------------------------ draw
    def draw(self):
        E.cache_on()
        try:
            self._draw()
        finally:
            E.cache_off()

    def present(self):
        """put the finished frame on screen. Called right after drawing, never before."""
        if self.update_rect is None:
            pygame.display.flip()
        else:
            pygame.display.update(self.update_rect)
        if self.reveal:                     # the rebuilt window has its picture now: show it
            self.reveal = False
            winutil.set_alpha(self.hwnd, KEY, self.state["settings"]["opacity"])

    def _draw(self):
        self.fit_compact()
        scr = self.screen
        base = (18, 22, 34) if self.compact else KEY
        # With nothing open and the mouse elsewhere, only the tank's part of the window is redrawn.
        whole = self.compact or self.compact_tall or self.ui.mouse is not None or self.ui.k != 1.0
        region = None if whole else self.view.copy()
        if region is None or self.drawn_region is None:
            scr.fill(base)
            self.update_rect = None
        else:
            self.update_rect = region.union(self.drawn_region)
            scr.fill(base, self.update_rect)
        self.drawn_region = region
        r = self.tank_rect
        if not self.minimized:
            low = self.tank.draw()
            scr.blit(pygame.transform.scale(low, (r.w, r.h)), r.topleft)
        self.ui.draw(scr)
