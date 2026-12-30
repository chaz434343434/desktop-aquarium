"""Hi-res UI: HUD strip, panels (shop / fishdex / options), tooltips, toasts."""
import os
import time

import pygame

from . import cc_promo
from . import economy as E
from . import sprites
from .ringtree import RingTree
from .pixfont import PixelFont
from .version import VERSION
from .data import MORPHS, MORPHS_BY_ID
from .data import SEASONAL_SPECIES, SEASONS, RUB_COOLDOWN, LIGHTS, FOODS_BY_ID, FEASTS
from .data import (SPECIES, SPECIES_BY_ID, FOODS, TOYS, UPGRADES, TOY_MAX_LEVEL, TANK_NAMES, CLUTCHES, THEMES,
                   CLUTCHES_BY_ID,
                   TANK_CAPACITY, PEARL_BONUS, PEARL_TREE, PEARL_TREE_BY_ID)

BG = (30, 36, 56)
BG2 = (44, 54, 80)
BG3 = (58, 72, 106)
BORDER = (12, 14, 24)
TEXT = (240, 240, 232)
DIM = (150, 160, 186)
ACC = (255, 204, 68)
GOOD = (72, 168, 70)          # the chunky green button
GOLD = (210, 150, 36)
TAB = (40, 104, 72)
NAV = (54, 70, 104)
BAD = (186, 68, 60)
PINK = (255, 150, 190)
SCALE_COL = (255, 214, 90)
SHADOW = (10, 12, 22)

STRIP_H = 30
KEY = (255, 0, 255)           # transparent colour (same as the game window)
UI_SCALES = (1.0, 1.5, 2.0)   # keep to steps of 0.5 so the 2px pixel font stays crisp
ROW_H = 84
PX = 2                        # size of one UI "pixel"


def s_pending(g):
    s = g.state
    return bool(s.get("pending")) and len(s["fish"]) >= E.capacity(s)


def g_state(g):
    """the tank on screen: yours, or the friend's tank you're visiting"""
    return g.visiting if g.visiting else g.state


def _lighten(c, k=0.15):
    return tuple(min(255, int(v + (255 - v) * k)) for v in c)


def _darken(c, k=0.7):
    return tuple(int(v * k) for v in c)


class UI:
    def __init__(self, game):
        self.g = game
        self.f_small = PixelFont(2)
        self.f_norm = PixelFont(2, SHADOW)
        self.f_big = PixelFont(3, SHADOW)
        self.f_huge = PixelFont(4, SHADOW)
        self.panel = None
        self.tab = "fish"
        self.scroll = {}
        self.hits = []
        self.tips = []
        self.mouse = None
        self.confirm = None
        self.dex_sel = None
        self.grip_rect = None
        self.drag = None              # (dx, dy) grab offset while moving a panel
        self.search = ""              # the Shop search box
        self.search_rect = None
        self.sb = None                # scrollbar: (track rect, thumb y, thumb h, max scroll, scroll key)
        self.sb_drag = None           # grab offset inside the thumb while dragging it
        self.update_prompt = False
        self.k = 1.0
        self.W = self.H = 0
        self.tank = pygame.Rect(0, 0, 0, 0)
        self.surf = None
        self.panel_rect = None
        self.content_h = 0
        self.view_h = 0
        self.rings = RingTree(self)
        self.press = None             # web: a finger down on a button or menu (tap or scroll, we'll see)
        self.animate = os.environ.get("SDL_VIDEODRIVER") != "dummy"    # automated tests want the finished picture
        self.clock = time.monotonic
        self.shown_panel = None       # the panel on screen last frame
        self.open_t = 0.0             # when the panel started sliding open
        self.under = None             # what's behind the panel, while it slides open
        self.last_look = None         # (picture, rect, opens below the tank, name) of the open panel
        self.closing = None           # the same, plus the start time, while it slides shut
        self.tank_grip = None

    # ------------------------------------------------------------ helpers
    def box(self, scr, rect, col=BG, radius=7, border=BORDER, bevel=True):
        """chunky pixel box: notched corners, dark outline, light top-left / dark bottom-right bevel"""
        r = pygame.Rect(rect)
        P = PX
        scr.fill(border, (r.x + P, r.y, r.w - 2 * P, r.h))
        scr.fill(border, (r.x, r.y + P, r.w, r.h - 2 * P))
        inner = r.inflate(-2 * P, -2 * P)
        scr.fill(col, inner)
        if bevel and inner.w > 2 * P and inner.h > 2 * P:
            hi, lo = _lighten(col, 0.22), _darken(col, 0.68)
            scr.fill(hi, (inner.x, inner.y, inner.w - P, P))
            scr.fill(hi, (inner.x, inner.y, P, inner.h - P))
            scr.fill(lo, (inner.x + P, inner.bottom - P, inner.w - P, P))
            scr.fill(lo, (inner.right - P, inner.y + P, P, inner.h - P))

    def text(self, scr, s, font, col, pos, anchor="topleft"):
        img = font.render(str(s), True, col)
        r = img.get_rect(**{anchor: pos})
        scr.blit(img, r)
        return r

    def hovered(self, rect):
        return self.mouse is not None and rect.collidepoint(self.mouse)

    def button(self, scr, rect, label, cb, enabled=True, col=GOOD, font=None, tip=None):
        rect = pygame.Rect(rect)
        c = col if enabled else (66, 70, 84)
        if enabled and self.hovered(rect):
            c = _lighten(c, 0.18)
        self.box(scr, rect, c, 6)
        self.text(scr, label, font or self.f_norm, TEXT if enabled else DIM,
                  (rect.centerx, rect.centery + 1), "center")
        if enabled:
            self.hits.append((rect, cb))
        if tip:
            self.tips.append((rect, tip))
        return rect

    def bar(self, scr, rect, k, col):
        r = pygame.Rect(rect)
        scr.fill(BORDER, r)
        w = int((r.w - 4) // PX * max(0.0, min(1.0, k))) * PX
        if w > 0:
            scr.fill(col, (r.x + 2, r.y + 2, w, r.h - 4))
            scr.fill(_lighten(col, 0.35), (r.x + 2, r.y + 2, w, PX))

    def wrap(self, s, font, width):
        words, lines, cur = s.split(), [], ""
        for w in words:
            t = (cur + " " + w).strip()
            if font.size(t)[0] > width and cur:
                lines.append(cur)
                cur = w
            else:
                cur = t
        if cur:
            lines.append(cur)
        return lines

    # ------------------------------------------------------------ input
    # ------------------------------------------------------------ scale
    def ui_pos(self, pos):
        return (int(pos[0] / self.k), int(pos[1] / self.k))

    def set_mouse(self, pos):
        self.mouse = None if pos is None else self.ui_pos(pos)

    def over_panel(self, pos):
        return bool(self.panel_rect and self.panel_rect.collidepoint(self.ui_pos(pos)))

    def to_ui(self, x, y):
        sx, sy = self.g.to_screen(x, y)
        return sx / self.k, sy / self.k

    def begin(self):
        g = self.g
        k = float(g.state["settings"].get("uiscale", 1.0))
        self.k = k if k in UI_SCALES else 1.0
        self.W, self.H = int(g.win_w / self.k), int(g.win_h / self.k)
        r = g.tank_rect
        self.tank = pygame.Rect(int(r.x / self.k), int(r.y / self.k), int(r.w / self.k), int(r.h / self.k))

    def click(self, pos, button):
        if button == 4 or button == 5:
            return False
        pos = self.ui_pos(pos)
        if self.g.searching and not (self.search_rect and self.search_rect.collidepoint(pos)):
            self.g.stop_search()                  # clicked away from the search box: stop typing
        if self.scroll_click(pos):
            return True
        if self.g.web and button == 1:
            # touch screens: a button works when the finger lifts off it, so a drag can scroll instead
            for rect, cb in reversed(self.hits):
                if rect.collidepoint(pos):
                    self.press = dict(cb=cb, rect=rect, start=pos, moved=False, key=(self.panel, self.tab),
                                      base=self.scroll.get((self.panel, self.tab), 0))
                    return True
            if self.panel and self.panel != "rings" and self.panel_rect and self.panel_rect.collidepoint(pos):
                self.press = dict(cb=None, rect=None, start=pos, moved=False, key=(self.panel, self.tab),
                                  base=self.scroll.get((self.panel, self.tab), 0))
                return True
        for rect, cb in reversed(self.hits):
            if rect.collidepoint(pos):
                cb()
                return True
        if self.panel == "rings" and self.rings.press(pos):
            return True
        if self.grip_rect and self.grip_rect.collidepoint(pos) and self.panel_rect:
            self.drag = (pos[0] - self.panel_rect.x, pos[1] - self.panel_rect.y)
            self.g.fit_compact()                  # room to move it around
            return True
        if self.panel_rect and self.panel_rect.collidepoint(pos):
            return True
        return False

    def press_drag(self, pos):
        """a finger moving after touching a menu: past a few pixels it's a scroll, not a tap"""
        p, pr = self.ui_pos(pos), self.press
        dy = p[1] - pr["start"][1]
        if not pr["moved"] and abs(p[0] - pr["start"][0]) + abs(dy) > 10:
            pr["moved"] = True
        if pr["moved"] and pr["key"] == (self.panel, self.tab):
            mx = max(0, self.content_h - self.view_h)
            self.scroll[pr["key"]] = int(max(0, min(mx, pr["base"] - dy)))

    def release(self, pos):
        pr, self.press = self.press, None
        if pr and pr["cb"] and not pr["moved"] and pr["rect"].inflate(16, 16).collidepoint(self.ui_pos(pos)):
            pr["cb"]()

    def drag_to(self, pos):
        pos = self.ui_pos(pos)
        self.g.state["settings"]["panel_pos"] = [pos[0] - self.drag[0], pos[1] - self.drag[1]]

    def reset_panel_pos(self):
        self.g.state["settings"]["panel_pos"] = None

    def wheel(self, pos, dy):
        pos = self.ui_pos(pos)
        if self.panel == "rings" and self.panel_rect and self.panel_rect.collidepoint(pos):
            return self.rings.wheel(dy)
        if self.panel_rect and self.panel_rect.collidepoint(pos):
            key = (self.panel, self.tab)
            mx = max(0, self.content_h - self.view_h)
            self.scroll[key] = max(0, min(mx, self.scroll.get(key, 0) - dy * 40))
            return True
        return False

    def open(self, name):
        self.panel = None if self.panel == name else name
        self.confirm = None

    def open_rings(self):
        if self.panel == "rings":
            self.panel = None
        else:
            self.panel = "rings"
            self.rings.opened()
        self.confirm = None

    def rings_to_spawn(self):
        self.panel, self.tab = "shop", "spawn"
        self.confirm = None

    def open_tab(self, t):
        """HUD shortcut straight to a shop tab; clicking the button that's already lit closes the panel.
        t == "fish" is the Shop button: it reopens whichever normal shop tab you last used."""
        own = ("mine", "hatchery")
        showing = self.panel == "shop" and (self.tab == t if t in own else self.tab not in own)
        if showing:
            self.panel = None
        else:
            self.panel = "shop"
            if t in own or self.tab in own:
                self.tab = t
        self.confirm = None

    def set_tab(self, t):
        self.tab = t
        self.confirm = None

    # ------------------------------------------------------------ main draw
    def draw(self, screen):
        self.begin()
        if self.k == 1.0:
            return self._draw(screen)
        if self.surf is None or self.surf.get_size() != (self.W, self.H):
            self.surf = pygame.Surface((self.W, self.H))
        self.surf.fill(KEY)
        self._draw(self.surf)
        big = pygame.transform.scale(self.surf, screen.get_size())
        big.set_colorkey(KEY)
        screen.blit(big, (0, 0))

    def _draw(self, scr):
        self.hits = []
        self.tips = []
        g = self.g
        if self.upright_phone():
            self.hits, self.tips = [], []
            return self.draw_turn_sideways(scr)
        if g.minimized or g.visiting:
            self.shown_panel = self.closing = None
        if g.minimized:
            self.panel_rect = None
            r = self.tank
            lab = "Aquarium " + E.fmt(g.state["bubbles"])
            w = self.f_norm.size(lab)[0] + 46
            b = pygame.Rect(r.right - w - 6, r.bottom - 40, w, 34)
            self.button(scr, b, "", self.restore, col=GOOD)
            scr.blit(sprites.scale_icon(3), (b.x + 10, b.y + 6))
            self.text(scr, lab, self.f_norm, TEXT, (b.x + 36, b.centery + 1), "midleft")
            return
        self.draw_plaque(scr)
        if g.visiting:
            self.draw_visiting(scr)
            self.draw_floaters(scr)
            self.draw_tips(scr)
            return
        self.draw_strip(scr)
        self.draw_tank_grip(scr)
        if s_pending(g):              # a hatchling has no room: this choice can't be skipped
            self.panel = "baby"
        elif self.panel == "baby":
            self.panel = None
        self.panel_rect = None
        self.grip_rect = None
        self.draw_floaters(scr)          # under the panels, so numbers never show through them
        self.panel_changes()
        if self.panel:
            self.draw_panel(scr)
            self.panel_finish(scr)
        elif self.closing:
            self.draw_closing(scr)
        self.draw_toasts(scr)
        if g.renaming:
            self.draw_rename(scr)
        elif self.update_prompt:
            self.draw_update(scr)
        elif g.welcome:
            self.draw_welcome(scr)
        self.draw_fish_tip(scr)
        self.draw_food_drag(scr)
        self.draw_tips(scr)

    def draw_tank_grip(self, scr):
        """a handle on top of the tank, there when the mouse is near. Dragging empty water works too."""
        r = self.tank
        if self.g.web:                    # the web version fills the page: nothing to move or stretch
            return
        grip = pygame.Rect(r.centerx - 34, r.y + 1, 68, 14)
        self.tank_grip = grip
        carrying = bool(self.g.tank_move or self.g.tank_stretch)
        if not carrying and not (self.mouse and r.inflate(0, 8).collidepoint(self.mouse)):
            self.set_stretch_cursor(False)
            return
        hot = bool(self.g.tank_move) or bool(self.mouse and grip.collidepoint(self.mouse))
        scr.fill((120, 200, 240) if hot else (50, 70, 100), grip)
        pygame.draw.rect(scr, (20, 30, 50), grip, 1)
        for gx in range(grip.x + 8, grip.right - 8, 6):
            for gy in (grip.y + 4, grip.y + 8):
                scr.fill((16, 28, 48) if hot else (130, 160, 190), (gx, gy, 2, 2))
        self.hits.append((grip, self.g.begin_tank_move))
        self.tips.append((grip, ["Move the tank", "Hold and drag it anywhere", "(dragging empty water works too)"]))
        self.draw_stretch_handles(scr, r)

    def draw_stretch_handles(self, scr, r):
        """a handle on each side of the tank: pull to make it wider or narrower"""
        g = self.g
        over = False
        for side, x in (("left", r.x), ("right", r.right - 14)):
            zone = pygame.Rect(x, r.y + 16, 14, r.h - 24)
            hot = (g.tank_stretch or {}).get("side") == side or bool(self.mouse and zone.collidepoint(self.mouse))
            over = over or hot
            bar = pygame.Rect(zone.centerx - 4, zone.centery - 22, 8, 44)
            scr.fill((120, 225, 255) if hot else (225, 235, 245), bar)
            pygame.draw.rect(scr, (20, 30, 50), bar, 1)
            for gy in range(bar.y + 8, bar.bottom - 8, 6):
                scr.fill((30, 50, 80), (bar.x + 3, gy, 2, 2))
            self.hits.append((zone, lambda s=side: g.begin_tank_stretch(s)))
            self.tips.append((zone, ["Stretch the tank", "Pull to make it wider or narrower"]))
        self.set_stretch_cursor(over)

    def set_stretch_cursor(self, on):
        if on == getattr(self, "_stretch_cursor", False):
            return
        self._stretch_cursor = on
        try:
            pygame.mouse.set_cursor(pygame.SYSTEM_CURSOR_SIZEWE if on else pygame.SYSTEM_CURSOR_ARROW)
        except pygame.error:
            pass

    # ---- panels slide open and shut, like a drawer coming out from behind the buttons
    PANEL_OPEN = 0.15
    PANEL_CLOSE = 0.11

    def phone(self):
        """the web version on a screen too short for menus above the tank"""
        return self.g.web and self.H < 560

    def upright_phone(self):
        return self.g.web and self.H > self.W * 1.15

    def draw_turn_sideways(self, scr):
        """phones held upright: the menus need the width, so ask for the phone to be turned"""
        scr.fill((14, 20, 34))
        cx, cy = self.W // 2, self.H // 2
        phone = pygame.Rect(0, 0, 60, 100)
        phone.center = (cx - 50, cy - 60)
        side = pygame.Rect(0, 0, 100, 60)
        side.center = (cx + 60, cy - 60)
        for rr, col in ((phone, (90, 100, 130)), (side, (120, 220, 160))):
            pygame.draw.rect(scr, col, rr, 4, border_radius=8)
        pygame.draw.polygon(scr, (255, 214, 90), [(cx - 6, cy - 72), (cx + 6, cy - 60), (cx - 6, cy - 48)])
        y = cy + 10
        for ln in self.wrap("Turn your phone sideways to play", self.f_big, self.W - 40):
            self.text(scr, ln, self.f_big, ACC, (cx, y), "midtop")
            y += 32
        for ln in self.wrap("Your fish are still swimming! (and earning)", self.f_norm, self.W - 40):
            self.text(scr, ln, self.f_norm, DIM, (cx, y + 6), "midtop")
            y += 22

    def big_panel(self):
        """the Ring Tree needs the whole screen, for as long as it's on it"""
        return (self.panel == "rings" or (self.animate and self.shown_panel == "rings")
                or bool(self.closing and self.closing["name"] == "rings"))

    def panel_changes(self):
        if self.panel == self.shown_panel:
            return
        now = self.clock()
        if self.shown_panel is None:
            self.open_t = now
            self.closing = None
        elif self.panel is None and self.last_look and self.animate:
            img, rr, below, name = self.last_look
            self.closing = dict(img=img, rr=rr, below=below, name=name, t=now)
        else:
            self.open_t = 0.0                  # one panel straight to another: no need to slide
        self.shown_panel = self.panel

    def drawer(self, scr, img, rr, below, k):
        """the part of the panel that's out so far. k goes 0 (shut) to 1 (fully out)."""
        h = max(1, int(rr.h * k))
        if below:
            scr.blit(img, rr.topleft, (0, rr.h - h, rr.w, h))
        else:
            scr.blit(img, (rr.x, rr.bottom - h), (0, 0, rr.w, h))

    def panel_begin(self, scr, rr):
        """called with the panel's rectangle, just before it's drawn"""
        sliding = self.animate and self.clock() - self.open_t < self.PANEL_OPEN
        self.under = scr.subsurface(rr.clip(scr.get_rect())).copy() if sliding else None

    def panel_finish(self, scr):
        if not self.animate or not self.panel_rect:
            return
        rr = self.panel_rect.clip(scr.get_rect())
        img = scr.subsurface(rr).copy()
        self.last_look = (img, rr.copy(), self.g.ui_below, self.panel)
        if self.under is not None and self.under.get_size() == rr.size:
            t = min(1.0, (self.clock() - self.open_t) / self.PANEL_OPEN)
            scr.blit(self.under, rr)
            self.drawer(scr, img, rr, self.g.ui_below, 1 - (1 - t) ** 3)

    def draw_closing(self, scr):
        c = self.closing
        t = (self.clock() - c["t"]) / self.PANEL_CLOSE
        if t >= 1 or not scr.get_rect().contains(c["rr"]):
            self.closing = None
            return
        self.drawer(scr, c["img"], c["rr"], c["below"], (1 - t) ** 2)

    def draw_plaque(self, scr):
        """the tank's name on a little brass plaque on the front of the stand"""
        name = g_state(self.g).get("tank_name")
        if not name:
            return
        img = self.f_small.render(name, True, (60, 40, 12))
        r = self.tank
        rr = pygame.Rect(0, 0, img.get_width() + 18, img.get_height() + 8)
        rr.midbottom = (r.centerx, r.bottom - 1)
        pygame.draw.rect(scr, (110, 80, 30), rr)
        pygame.draw.rect(scr, (214, 172, 80), rr.inflate(-2, -2))
        pygame.draw.line(scr, (245, 215, 140), (rr.x + 2, rr.y + 2), (rr.right - 3, rr.y + 2))
        for sx in (rr.x + 4, rr.right - 5):
            scr.fill((120, 90, 40), (sx, rr.centery - 1, 2, 2))
        scr.blit(img, img.get_rect(center=(rr.centerx, rr.centery + 1)))

    def draw_visiting(self, scr):
        g = self.g
        vs = g.visiting
        r = self.tank
        name = vs.get("tank_name") or "a friend's tank"
        h = 34
        w = min(max(r.w - 8, 680), self.W - 8)
        rr = pygame.Rect(max(4, r.right - 4 - w), r.y - h - 6, w, h)
        kind, saved = g.friend_for_visit()
        room = rr.w - 210 - (0 if kind == "saved" else 130) - (92 if g.visit_id else 0)
        for lab in (f"Visiting {name}  -  {len(vs['fish'])} fish   (just looking: nothing here changes your game)",
                    f"Visiting {name}  -  {len(vs['fish'])} fish  (just looking)",
                    f"Visiting {name}", name):
            if self.f_small.size(lab)[0] <= room:
                break
        self.box(scr, rr, BG)
        self.text(scr, self.clip_text(lab, self.f_small, room), self.f_small, TEXT, (rr.x + 12, rr.centery + 1), "midleft")
        self.button(scr, (rr.right - 190, rr.y + 3, 184, 28), "Back to my tank", g.leave_visit, col=GOOD)
        if kind != "saved":
            self.button(scr, (rr.right - 316, rr.y + 3, 120, 28), "Save friend" if kind == "new" else "Update friend",
                        g.save_friend, col=NAV, font=self.f_small,
                        tip=["Save this tank", "Visit it again any time from", "Shop > My Tank"] if kind == "new"
                        else [f"Update {saved['name']}", "Keep this newer tank instead", "of the one you saved"])
        if g.visit_id:
            sure = self.confirm == ("report",)

            def report():
                if sure:
                    self.confirm = None
                    g.report_tank()
                else:
                    self.confirm = ("report",)
            bx = rr.right - 190 - (0 if kind == "saved" else 126) - 86
            self.button(scr, (bx, rr.y + 3, 80, 28), "Sure?" if sure else "Report", report, col=BAD if sure else NAV,
                        font=self.f_small, tip=["Report this tank", "For a rude name or something", "that shouldn't be here"])

    def clip_text(self, text, font, room):
        if font.size(text)[0] <= room:
            return text
        while text and font.size(text + "...")[0] > room:
            text = text[:-1]
        return text + "..."

    def draw_food_drag(self, scr):
        g = self.g
        if not g.food_drag or not g.food_drag[1] or self.mouse is None:
            return
        fd = FOODS_BY_ID[g.food_drag[0]]
        ic = sprites.food_icon(fd["color"], 3)
        scr.blit(ic, ic.get_rect(center=self.mouse))

    def restore(self):
        self.g.minimized = False

    # ------------------------------------------------------------ My Tank: name, lights, photo, share
    def tank_tools(self, scr, view, y):
        g, s = self.g, self.g.state
        y0 = y
        x = view.x + 8
        name = s.get("tank_name") or "(no name yet)"
        self.text(scr, f"Tank name: {name}", self.f_norm, ACC if s.get("tank_name") else DIM, (x, y + 8))
        bx = view.right - 16
        for lab, cb, col, tip in (("Visit a tank", g.visit_from_clipboard, NAV,
                                   ["Visit a friend's tank", "Copy their tank code first,", "then press this"]),
                                  ("Copy tank code", g.copy_tank_code, NAV,
                                   ["Copy your tank code", "Send it to a friend so they", "can look at your tank"]),
                                  ("Take photo", g.take_photo, GOOD, ["Take a photo", "Saved in Pictures >", "Desktop Aquarium"])
                                  if not g.web else ("", None, None, None),
                                  ("Name", g.start_tank_name, NAV, ["Name your tank", "Shown on a plaque on the front"])):
            if not lab:
                continue
            w = self.f_small.size(lab)[0] + 20
            bx -= w
            self.button(scr, (bx, y + 2, w, 28), lab, cb, col=col, font=self.f_small, tip=tip)
            bx -= 6
        y += 36
        self.text(scr, "Lights:", self.f_small, DIM, (x, y + 8))
        lx = x + 70
        cur = s["settings"].get("light", "auto")
        for lid, lab, col, _ in LIGHTS:
            w = self.f_small.size(lab)[0] + 16
            c = col if col else ((255, 214, 90) if lid == "day" else NAV)
            bcol = _lighten(c, 0.1) if cur == lid else _darken(c, 0.45)
            self.button(scr, (lx, y + 2, w, 26), lab, lambda i=lid: g.change_setting("light", i), col=bcol,
                        font=self.f_small)
            if cur == lid:
                pygame.draw.rect(scr, ACC, (lx - 2, y, w + 4, 30), 2)
            lx += w + 6
        y += 38
        return y - y0

    def share_section(self, scr, view, y):
        """your 6-digit code, or the button that gets you one"""
        g, s = self.g, self.g.state
        y0 = y
        x = view.x + 8
        me = s.get("online")
        is_open = bool(me) and me.get("open", True)
        bx = view.right - 16

        def add(lab, cb, col=NAV, tip=None):
            nonlocal bx
            w = self.f_small.size(lab)[0] + 20
            bx -= w
            self.button(scr, (bx, y + 2, w, 28), lab, cb, col=col, font=self.f_small, tip=tip)
            bx -= 6
        sure = self.confirm == ("share",)

        def press():
            if sure:
                self.confirm = None
                if is_open:
                    g.stop_sharing()
                else:
                    g.share_tank()
            else:
                self.confirm = ("share",)
        add("Type a code", g.start_code_entry, GOOD, ["Visit a friend's tank", "Type their 6-digit code"])
        if is_open:
            add("Sure?" if sure else "Close my tank", press, BAD if sure else NAV,
                ["Close your tank", "Takes it off the server", "Your code stays yours"])
            add("Copy", lambda: g.copy_short_code(), NAV, ["Copy your code"])
            self.text(scr, f"Your tank code: {me['id']}  (open)", self.f_norm, ACC, (x, y + 8))
            y += 36
        else:
            add("Sure? Open it" if sure else "Open my tank", press, GOOD if sure else (120, 100, 190),
                ["Open your tank", "Friends type your code to see it"])
            if me:
                add("Copy", lambda: g.copy_short_code(), NAV, ["Copy your code"])
            self.text(scr, f"Your tank code: {me['id']}  (closed)" if me else "Get your tank code", self.f_norm, ACC,
                      (x, y + 8))
            y += 34
            note = ("Opening puts your fish, their names, toys, theme and tank name on the game's server, where anyone "
                    "with your code can see them. You can close it any time, and you keep the same code.")
            for ln in self.wrap(note, self.f_small, view.w - 30):
                self.text(scr, ln, self.f_small, DIM, (x, y))
                y += 17
            y += 4
        return y - y0

    def tag_colour(self, f):
        m = MORPHS_BY_ID.get(f.get("morph"))
        if f.get("shiny"):
            return (255, 170, 230)
        return _lighten(m["col"], 0.2) if m else TEXT

    def friends_section(self, scr, view, y):
        """saved tanks: visit again, swap in a newer code, rename, remove"""
        g, s = self.g, self.g.state
        y0 = y
        x = view.x + 8
        friends = s["friends"]
        if g.online.enabled:
            y += self.share_section(scr, view, y)
        self.text(scr, f"Friends' tanks ({len(friends)})" if friends else "Friends' tanks", self.f_norm, ACC, (x, y + 4))
        y += 26
        note = ("Visit a friend's tank and press Save friend to keep it here." if not friends
                else "Friends with a 6-digit code show their latest tank. The others show the tank from when they copied their long code."
                if g.online.enabled else "Each one shows the tank as it was when your friend copied the code.")
        for ln in self.wrap(note, self.f_small, view.w - 30):
            self.text(scr, ln, self.f_small, DIM, (x, y))
            y += 17
        y += 6
        for f in list(friends):
            rr = pygame.Rect(view.x + 4, y, view.w - 14, 46)
            self.box(scr, rr, BG2)
            bx = rr.right - 8
            sure = self.confirm == ("friend", id(f))

            def remove(f=f, sure=sure):
                if sure:
                    self.confirm = None
                    g.remove_friend(f)
                else:
                    self.confirm = ("friend", id(f))
            acts = [("Sure?" if sure else "Remove", remove, BAD if sure else NAV, None),
                    ("Rename", lambda f=f: g.rename_friend(f), NAV, None)]
            if not f.get("id"):
                acts.append(("New code", lambda f=f: g.friend_new_code(f), NAV,
                             ["They sent a newer code?", "Copy it, then press this"]))
            acts.append(("Visit", lambda f=f: g.visit_friend(f), GOOD, None))
            for lab, cb, col, tip in acts:
                w = self.f_small.size(lab)[0] + 16
                bx -= w
                self.button(scr, (bx, rr.y + 9, w, 28), lab, cb, col=col, font=self.f_small, tip=tip)
                bx -= 4
            room = bx - rr.x - 18
            self.text(scr, self.clip_text(f["name"], self.f_norm, room), self.f_norm, TEXT, (rr.x + 10, rr.y + 5))
            when = time.strftime("%b %d", time.localtime(f["saved"])) if f["saved"] else "?"
            sub = f"{f['fish']} fish  -  code {f['id']}" if f.get("id") else f"{f['fish']} fish  -  from {when}"
            self.text(scr, self.clip_text(sub, self.f_small, room), self.f_small, DIM, (rr.x + 10, rr.y + 26))
            y += 50
        return y - y0 + 8

    def minimize(self):
        self.g.minimized = True
        self.panel = None

    # ------------------------------------------------------------ strip (two rows)
    def hud_top(self):
        return self.tank.y - 2 * STRIP_H - 12

    def draw_strip(self, scr):
        g, s = self.g, self.g.state
        r = self.tank
        y1 = r.y - STRIP_H - 4                 # row 1: scales + foods
        y2 = y1 - STRIP_H - 4                  # row 2: buffs + menu buttons
        # ---- row 1 widths first so the row can slide left if the tank is narrow
        amt = self.f_big.render(E.fmt(s["bubbles"]), True, SCALE_COL)
        rate = self.f_small.render(f"+{E.fmt(g.real_rate())}/s", True, (170, 220, 250))
        # fixed widths (widest possible number) so the food buttons never shift
        amt_w = max(self.f_big.size("888" + u)[0] for u in E.UNITS)
        rate_w = max(self.f_small.size("+888" + u + "/s")[0] for u in E.UNITS)
        pill_w = 34 + amt_w + 8 + rate_w + 12
        foods = []
        nxt = None
        for fd in FOODS:
            if s["earned_total"] >= fd["unlock"]:
                foods.append(fd)
            elif nxt is None:
                nxt = fd
        row_w = pill_w + 8 + (len(foods) + (1 if nxt else 0)) * (STRIP_H + 4)
        x = min(r.x + 4, r.right - 4 - row_w)
        x = max(4, x)
        pill = pygame.Rect(x, y1, pill_w, STRIP_H)
        self.box(scr, pill, BG)
        scr.blit(sprites.scale_icon(3), (x + 8, y1 + 4))
        scr.blit(amt, (x + 34, y1 + (STRIP_H - amt.get_height()) // 2 + 1))
        scr.blit(rate, (x + 34 + amt_w + 8, y1 + (STRIP_H - rate.get_height()) // 2 + 1))
        tip = [f"Scales: {E.fmt(s['bubbles'])}", f"Earning: {E.fmt(g.real_rate())} scales/s", f"(fish {E.fmt(E.income(s))}/s + toys, bubbles, pets)",
               f"All bonuses: x{E.global_mult(s):.2f}", f"Bubble power boosts fish: x{E.fmt(E.fish_boost(s))}",
               f"Lifetime: {E.fmt(s['earned_total'])}"]
        if s["pearls"]:
            tip.append(f"Pearls: {s['pearls']} to spend (Rings button)")
        self.tips.append((pill, tip))
        x = pill.right + 8
        for fd in foods:
            b = pygame.Rect(x, y1, STRIP_H, STRIP_H)
            c = E.food_cost(s, fd["id"])
            ok = g.can_afford(c)
            col = NAV if ok else (70, 50, 58)
            if self.hovered(b):
                col = _lighten(col, 0.18)
            self.box(scr, b, col)
            ic = sprites.food_icon(fd["color"], 2)
            scr.blit(ic, ic.get_rect(center=b.center))
            cd = g.food_cd.get(fd["id"], 0) - g.now
            if cd > 0:
                k = cd / fd["cooldown"]
                sh = pygame.Surface((b.w - 4, int((b.h - 4) * k)), pygame.SRCALPHA)
                sh.fill((0, 0, 0, 120))
                scr.blit(sh, (b.x + 2, b.y + 2))
            self.hits.append((b, lambda i=fd["id"]: g.food_press(i)))
            self.tips.append((b, [fd["name"], "Free!" if c == 0 else f"Cost: {E.fmt(c)} scales", fd["desc"],
                                  f"+{fd['full']} full  +{fd['happy']} happy  +{fd['xp']} xp",
                                  "Click to feed, or drag it into the tank"]))
            x += STRIP_H + 4
        if nxt:
            b = pygame.Rect(x, y1, STRIP_H, STRIP_H)
            self.box(scr, b, (50, 52, 64))
            self.text(scr, "?", self.f_norm, DIM, (b.centerx, b.centery + 1), "center")
            self.tips.append((b, ["New food", f"Unlocks at {E.fmt(nxt['unlock'])} lifetime scales"]))
        row1_end = x + (STRIP_H + 4 if nxt else 0)
        # ---- row 2: menu buttons on the right
        bx = r.right - 4
        specs = [] if g.web else [("x", g.quit, 30, BAD, "Save & quit"), ("_", self.minimize, 30, NAV, "Hide tank")]
        specs += [
                 ("Options", lambda: self.open("settings"), None, NAV, None),
                 ("Chill", g.toggle_chill, None, (60, 120, 190) if s["chill"] else NAV,
                  ["Chill mode", "Hunger & happiness stop draining", "No pop-bubbles (no pressure)"]),
                 ("Fishdex", lambda: self.open("dex"), None, NAV, None),
                 ("Shop", lambda: self.open_tab("fish"), None, GOOD, None),
                 ("My Tank", lambda: self.open_tab("mine"), None, NAV, ["My Tank", "Your fish: levels, names, selling"])]
        if s["pearls"] or s.get("tree") or s["spawns"]:
            specs.append(("Rings", self.open_rings, None, (120, 100, 190), ["Ring Tree", f"{s['pearls']} pearls to spend"]))
        if E.ulv(s, "hatchery"):
            specs.append(("Hatchery", lambda: self.open_tab("hatchery"), None, NAV, ["Hatchery", "Lay and hatch eggs"]))
        if g.updater.state in ("available", "downloading", "ready"):
            pulse = GOLD if int(g.now * 2) % 2 else _lighten(GOLD, 0.3)
            specs.append(("Update!", lambda: setattr(self, "update_prompt", True), None, pulse,
                          ["New version", f"{g.updater.latest['tag']} is ready to install"]))
        if E.ulv(s, "jar") or E.ulv(s, "hatchery"):
            ready = sum(1 for e in s["eggs"] if e["left"] <= 0)
            cap = E.jar_cap(s)
            jar_k = s["jar"] / cap if cap > 0 else 0
            hot = ready > 0 or jar_k >= 0.5
            tip = ["Collect"]
            if E.ulv(s, "jar"):
                tip.append(f"Scale Jar: {E.fmt(s['jar'])}  ({int(jar_k * 100)}% full)")
            if E.ulv(s, "hatchery"):
                tip.append(f"Eggs ready: {ready}   in nest: {len(s['eggs'])}/{E.egg_slots(s)}")
            pulse = GOLD if int(g.now * 2) % 2 else _lighten(GOLD, 0.25)
            specs.append(("Collect" + (" !" if hot else ""), g.collect_all, None, pulse if hot else NAV, tip))
        if E.ulv(s, "rub"):
            st, left = g.rub, g.rub_t
            pink = (196, 84, 140)
            if st == "ready":
                rub = ("Scratch!", _lighten(pink, 0.2) if int(g.now * 2) % 2 else pink, ["Fin Scratches", "Click, then hold the mouse",
                       f"on your fish and wiggle for {E.rub_secs(s)}s!"])
            elif st == "armed":
                rub = ("Scratch a fish!", _lighten(pink, 0.35), ["Hold the mouse on a fish and wiggle", "Click again to cancel"])
            elif st == "active":
                rub = (f"Scratch! {left:.1f}s", _lighten(pink, 0.45), ["Keep scratching!"])
            else:
                rub = (f"Scratch {int(left) + 1}s", (70, 50, 64), ["Fin Scratches", "Recharging"])
            specs.append((rub[0], g.rub_button, self.f_norm.size("Scratch a fish!")[0] + 20, rub[1], rub[2]))
        for lab, cb, w, col, tip in specs:
            w = w or self.f_norm.size(lab)[0] + 20
            bx -= w
            shop_tab = self.tab if self.panel == "shop" else None
            active = (lab == "Shop" and shop_tab not in (None, "mine", "hatchery")) \
                or (lab == "My Tank" and shop_tab == "mine") or (lab == "Hatchery" and shop_tab == "hatchery") \
                or (lab == "Fishdex" and self.panel == "dex")                 or (lab == "Options" and self.panel == "settings")
            self.button(scr, (bx, y2, w, STRIP_H), lab, cb, col=_lighten(col, 0.25) if active else col, tip=tip)
            bx -= 4
        # ---- buff timers: left of the buttons if there's room, else right of the foods, else a row above.
        # (With Scratch!, Collect and Hatchery showing there often isn't room left of the buttons.)
        names = {"double": ("2x", ACC), "frenzy": ("Frenzy", (255, 160, 120)), "bliss": ("Bliss", (140, 220, 140)),
                 "storm": ("Storm", (170, 230, 255)), "golden": ("Golden", (255, 220, 110))}
        fx = row1_end + 4                       # next free spot right of the foods
        ax = r.right - 4                        # next free spot on the row above (right to left)
        for b, t in s["buffs"].items():
            lab, col = names.get(b, (b, TEXT))
            img = self.f_small.render(f"{lab} {E.fmt_time(t)}", True, col)
            w = max(img.get_width(), self.f_small.size(f"{lab} 88m 88s")[0]) + 16     # fixed width: no jiggling
            if bx - w >= 4:
                bx -= w
                rr = pygame.Rect(bx, y2 + 3, w, STRIP_H - 6)
                bx -= 4
            elif fx + w <= r.right - 4:
                rr = pygame.Rect(fx, y1 + 3, w, STRIP_H - 6)
                fx += w + 4
            else:
                ax -= w
                above = y2 - STRIP_H + 1
                if above < 0:                   # Mac's short window has no room above: over the water instead
                    above = r.y + 4
                rr = pygame.Rect(ax, above, w, STRIP_H - 6)
                ax -= 4
            self.box(scr, rr, BG)
            scr.blit(img, img.get_rect(center=(rr.centerx, rr.centery + 1)))

    def draw_toasts(self, scr):
        g = self.g
        inside = g.compact and not g.compact_tall      # Mac's short window: no room above, so over the water
        below = g.ui_below and not inside
        inside = inside or below
        y = self.tank.bottom + 4 if below else self.tank.y + 8 if inside else self.hud_top() - 4
        for text, col, t in reversed(g.toasts):
            img = self.f_norm.render(text, True, col)
            w = img.get_width() + 20
            x = max(4, min(self.tank.x + 4, self.tank.right - 4 - w))
            h = img.get_height() + 10
            rr = pygame.Rect(x, y if inside else y - h, w, h)
            self.box(scr, rr, BG)
            scr.blit(img, (rr.x + 10, rr.y + 5))
            y = rr.bottom + 4 if inside else rr.y - 4

    def draw_floaters(self, scr):
        g = self.g
        top = self.tank.y + 14
        money = g.state["settings"].get("money_numbers", True)
        for x, y, text, col, life in g.tank.texts:
            if not money and text.startswith("+"):
                continue                  # "Lv 5!" and the like still show
            sx, sy = self.to_ui(x, y)
            img = self.f_norm.render(text, True, col)
            rr = img.get_rect(center=(sx, max(top, sy)))
            rr.clamp_ip(self.tank)
            scr.blit(img, rr)

    def draw_fish_tip(self, scr):
        g = self.g
        if g.mouse_low is None or (self.panel_rect and self.mouse and self.panel_rect.collidepoint(self.mouse)):
            return
        a = g.tank.fish_at(*g.mouse_low)
        if not a:
            return
        f, sp = a.f, a.sp
        w, h = 300, 150
        sx, sy = self.to_ui(a.x, a.y)
        rr = pygame.Rect(int(sx - w / 2), int(self.hud_top() - h - 4), w, h)
        rr.clamp_ip(scr.get_rect())
        pr = self.panel_rect
        if pr and rr.colliderect(pr):
            left = rr.copy()
            left.right = pr.x - 8
            right = rr.copy()
            right.x = pr.right + 8
            if left.x >= 0 and (abs(left.centerx - sx) <= abs(right.centerx - sx) or right.right > scr.get_width()):
                rr = left
            elif right.right <= scr.get_width():
                rr = right
            else:
                rr.bottom = pr.y - 6
            rr.clamp_ip(scr.get_rect())
        self.box(scr, rr, BG)
        self.text(scr, f["name"], self.f_norm, ACC, (rr.x + 12, rr.y + 8))
        self.text(scr, f"Lv {f['lv']}", self.f_norm, TEXT, (rr.right - 12, rr.y + 8), "topright")
        if f.get("shiny"):
            self.text(scr, "SHINY x2", self.f_small, (255, 150, 230), (rr.right - 12, rr.y + 30), "topright")
        self.text(scr, sp["name"], self.f_small, DIM, (rr.x + 12, rr.y + 30))
        m = MORPHS_BY_ID.get(f.get("morph"))
        if m:
            self.text(scr, f"{m['name']} x{m['mult']:g}", self.f_small, m["col"],
                      (rr.x + 18 + self.f_small.size(sp["name"])[0], rr.y + 30))
        rows = [("XP", f["xp"] / E.xp_needed(f["lv"]), (150, 130, 250)),
                ("Full", f["full"] / 100, (240, 170, 80)), ("Happy", f["happy"] / 100, PINK)]
        if f.get("grow"):
            rows = [("Grow", E.growth(f), (150, 230, 160))] + rows[1:]
        yy = rr.y + 52
        for lab, k, col in rows:
            self.text(scr, lab, self.f_small, DIM, (rr.x + 12, yy))
            self.bar(scr, (rr.x + 74, yy + 2, w - 88, 12), k, col)
            yy += 18
        self.text(scr, f"+{E.fmt(E.fish_rate(g.state, f) * E.fish_mult(g.state))}/s  click to pet!",
                  self.f_small, (170, 220, 250), (rr.x + 12, yy + 2))
        if f.get("grow"):
            self.text(scr, f"Baby! Grows up in {E.fmt_time(f['grow'])}", self.f_small, (150, 230, 160),
                      (rr.x + 12, yy + 20))
        else:
            self.text(scr, "Right-click to rename", self.f_small, DIM, (rr.x + 12, yy + 20))

    def draw_tips(self, scr):
        if self.mouse is None:
            return
        for rect, lines in reversed(self.tips):
            if rect.collidepoint(self.mouse):
                if isinstance(lines, str):
                    lines = [lines]
                imgs = [(self.f_norm if i == 0 else self.f_small).render(l, True, ACC if i == 0 else TEXT)
                        for i, l in enumerate(lines)]
                w = max(i.get_width() for i in imgs) + 20
                h = sum(i.get_height() + 2 for i in imgs) + 14
                rr = pygame.Rect(self.mouse[0] - w // 2, rect.y - h - 6, w, h)
                if rr.y < 0:                       # no room above (Mac's short window): show it below
                    rr.y = rect.bottom + 6
                rr.clamp_ip(scr.get_rect())
                self.box(scr, rr, BG)
                y = rr.y + 8
                for i in imgs:
                    scr.blit(i, (rr.x + 10, y))
                    y += i.get_height() + 2
                return

    def draw_rename(self, scr):
        g = self.g
        f = g.renaming
        w = 480
        hint = self.wrap("Type or paste it. Enter to visit, Esc cancels" if f.get("_code") else "Enter saves, Esc cancels", self.f_small, w - 30)
        h = 150 + 16 * (len(hint) - 1)
        r = self.tank
        rr = pygame.Rect(r.centerx - w // 2, self.hud_top() - 8 - h, w, h)
        rr.clamp_ip(scr.get_rect())
        self.box(scr, rr, BG)
        title = "Type your friend's tank code" if f.get("_code") else "Name this friend" if f.get("_friend") else "Name your tank" if f.get("_tank") else f"Name your {SPECIES_BY_ID[f['sp']]['name']}"
        self.text(scr, title, self.f_norm, ACC, (rr.centerx, rr.y + 12), "midtop")
        box = pygame.Rect(rr.x + 30, rr.y + 42, rr.w - 60, 36)
        self.box(scr, box, (18, 22, 36), bevel=False)
        caret = "_" if int(g.now * 2) % 2 else " "
        self.text(scr, g.rename_text + caret, self.f_big, TEXT, (box.x + 10, box.centery + 1), "midleft")
        for i, ln in enumerate(hint):                 # wrapped so it always fits the box
            self.text(scr, ln, self.f_small, DIM, (rr.centerx, rr.y + 84 + 16 * i), "midtop")
        self.button(scr, (rr.centerx - 220, rr.bottom - 44, 120, 32), "Visit" if f.get("_code") else "Save",
                    lambda: g.finish_rename(True), col=GOOD)
        if f.get("_code"):
            self.button(scr, (rr.centerx - 90, rr.bottom - 44, 180, 32), "Paste", g.paste_tank_code, col=NAV,
                        tip=["Paste a copied code", "(Ctrl+V works too)"])
        if not (f.get("_code") or f.get("_friend")):
            self.button(scr, (rr.centerx - 90, rr.bottom - 44, 180, 32), "Remove name", g.remove_name,
                        enabled=bool(f.get("named")), col=BAD,
                        tip=["Remove name", "Takes the name tag off this fish"])
        self.button(scr, (rr.centerx + 100, rr.bottom - 44, 120, 32), "Cancel", lambda: g.finish_rename(False), col=NAV)
        self.panel_rect = self.panel_rect or rr

    def draw_update(self, scr):
        g = self.g
        u = g.updater
        w, h = 480, 160
        r = self.tank
        rr = pygame.Rect(r.centerx - w // 2, self.hud_top() - 8 - h, w, h)
        rr.clamp_ip(scr.get_rect())
        self.box(scr, rr, BG)
        tag = u.latest["tag"] if u.latest else "?"
        self.text(scr, f"Update {tag} is available!", self.f_big, ACC, (rr.centerx, rr.y + 12), "midtop")
        if u.state == "downloading":
            self.text(scr, "Downloading...", self.f_small, DIM, (rr.centerx, rr.y + 50), "midtop")
            self.bar(scr, (rr.x + 40, rr.y + 74, rr.w - 80, 16), u.progress, (255, 214, 90))
            return
        if u.state == "ready":
            self.text(scr, "Installing - the game will reopen in a moment.", self.f_small, DIM,
                      (rr.centerx, rr.y + 50), "midtop")
            return
        self.text(scr, f"You have v{VERSION}. Your fish and progress are kept.", self.f_small, TEXT,
                  (rr.centerx, rr.y + 48), "midtop")
        self.text(scr, "It saves, closes for a moment, then reopens.", self.f_small, DIM,
                  (rr.centerx, rr.y + 68), "midtop")

        def later():
            self.update_prompt = False
        self.button(scr, (rr.centerx - 150, rr.bottom - 44, 170, 32), "Update now", g.start_update, col=GOOD)
        self.button(scr, (rr.centerx + 30, rr.bottom - 44, 120, 32), "Later", later, col=NAV)
        self.panel_rect = self.panel_rect or rr

    def draw_welcome(self, scr):
        g = self.g
        away, amt = g.welcome
        w, h = 500, 160
        r = self.tank
        rr = pygame.Rect(r.centerx - w // 2, self.hud_top() - 8 - h, w, h)
        rr.clamp_ip(scr.get_rect())
        self.box(scr, rr, BG)
        self.text(scr, "Welcome back!", self.f_big, ACC, (rr.centerx, rr.y + 12), "midtop")
        self.text(scr, f"You were away {E.fmt_time(away)}.", self.f_small, DIM, (rr.centerx, rr.y + 46), "midtop")
        self.text(scr, f"Your catfish shed {E.fmt(amt)} scales", self.f_norm, SCALE_COL,
                  (rr.centerx, rr.y + 68), "midtop")
        s = g.state
        extra = []
        if E.ulv(s, "jar") and s["jar"] >= 1:
            extra.append(f"Jar: {E.fmt(s['jar'])}")
        ready = sum(1 for e in s["eggs"] if e["left"] <= 0)
        if ready:
            extra.append(f"{ready} egg{'s' if ready > 1 else ''} ready")
        if extra:
            self.text(scr, "  -  ".join(extra), self.f_small, TEXT, (rr.centerx, rr.y + 90), "midtop")

        def close():
            g.welcome = None

        def collect():
            g.welcome = None
            g.collect_all()
        if extra:
            self.button(scr, (rr.centerx - 125, rr.bottom - 44, 140, 32), "Collect!", collect, col=GOLD)
            self.button(scr, (rr.centerx + 25, rr.bottom - 44, 100, 32), "Later", close, col=NAV)
        else:
            self.button(scr, (rr.centerx - 55, rr.bottom - 44, 110, 32), "Yay!", close, col=GOOD)
        self.panel_rect = self.panel_rect or rr

    # ------------------------------------------------------------ panels
    def draw_panel(self, scr):
        g = self.g
        r = self.tank
        if self.panel == "rings":
            self.hits, self.tips = [], []              # it covers the buttons: nothing under it can be clicked
            self.sb = None
            self.search_rect = None
            if g.searching:
                g.stop_search()
            rr = pygame.Rect(0, 0, min(1240, self.W - 8), min(820, self.H - 8))
            rr.midbottom = (r.centerx, self.H - 4)
            rr.clamp_ip(scr.get_rect())
            self.panel_rect = rr
            self.panel_begin(scr, rr)
            self.rings.draw(scr, rr)
            return
        if self.phone():                  # a short phone screen: the menu covers everything, like an app
            self.hits, self.tips = [], []
            w = min(800, self.W - 8)
            rr = pygame.Rect(0, 0, w, self.H - 8)
            rr.midtop = (self.W // 2, 4)
        elif g.ui_below:
            w = min(800, self.W - 8)
            top = r.bottom + 4
            rr = pygame.Rect(max(4, r.right - w), top, w, min(450, self.H - top - 6))
        else:
            w = min(800, self.W - 8)
            bottom = self.hud_top() - 4
            h = min(450, bottom - 6)
            rr = pygame.Rect(max(4, r.right - w), bottom - h, w, h)
        pp = g.state["settings"].get("panel_pos")
        if pp and not self.phone():
            rr.topleft = pp
        rr.clamp_ip(scr.get_rect())
        self.panel_rect = rr
        self.panel_begin(scr, rr)
        self.box(scr, rr, BG)
        # grip bar: drag here to move the panel
        grip = pygame.Rect(rr.x + 6, rr.y + 5, rr.w - 54, 10)
        self.grip_rect = grip.inflate(0, 6)
        gcol = (120, 130, 160) if (self.drag or self.hovered(self.grip_rect)) else (70, 80, 108)
        for gx in range(grip.x + 4, grip.right - 4, 6):
            scr.fill(gcol, (gx, grip.y + 2, 2, 2))
            scr.fill(gcol, (gx + 3, grip.y + 6, 2, 2))
        self.tips.append((self.grip_rect, ["Drag to move", "Reset it in Options"]))
        if self.panel != "baby":
            self.button(scr, (rr.right - 40, rr.y + 8, 30, 30), "x", lambda: self.open(self.panel), col=BAD)
        extra_rows = 0
        if self.panel == "shop":
            seasons = E.active_seasons(g.state)
            tabs = [("fish", "Catfish"), ("toys", "Toys"), ("upgrades", "Upgrades"), ("hatchery", "Hatchery"),
                    ("themes", "Themes")]
            tabs += [("season:" + se, SEASONS[se]["name"]) for se in seasons]
            tabs += [("mine", "My Tank"), ("spawn", "Spawning")]
            if self.tab.startswith("season:") and self.tab[7:] not in seasons:
                self.tab = "fish"                       # that holiday is over
            room = rr.w - 10 - 44                       # stop short of the close button
            tab_font = self.f_norm
            for tab_font, pad, gap in ((self.f_norm, 22, 6), (self.f_norm, 14, 4), (self.f_norm, 10, 3), (self.f_norm, 7, 3),
                                       (self.f_norm, 5, 2), (self.f_small, 6, 2)):
                text_w = sum(tab_font.size(lab)[0] for _, lab in tabs)
                if text_w + pad * len(tabs) + gap * (len(tabs) - 1) <= room:
                    break
            x = rr.x + 10
            tab_y = rr.y + 20
            for key, lab in tabs:
                tw = tab_font.size(lab)[0] + pad
                if x + tw > rr.x + 10 + room:           # small screen, big UI: carry on along a second row
                    x = rr.x + 10
                    tab_y += 32
                if key.startswith("season:"):
                    col = (232, 120, 30) if self.tab == key else (150, 74, 20)
                else:
                    col = GOOD if self.tab == key else TAB
                self.button(scr, (x, tab_y, tw, 30), lab, lambda k=key: self.set_tab(k), col=col, font=tab_font)
                x += tw + gap
            if self.tab.startswith("season:"):
                draw = self.tab_season
            else:
                draw = {"fish": self.tab_fish, "toys": self.tab_toys, "upgrades": self.tab_upgrades,
                        "mine": self.tab_mine, "spawn": self.tab_spawn, "hatchery": self.tab_hatchery,
                        "themes": self.tab_themes}[self.tab]
            title = None
            extra_rows = tab_y - (rr.y + 20)
        elif self.panel == "dex":
            draw, title = self.tab_dex, "Fishdex"
        else:
            draw, title = self.tab_settings, "Options"
        if self.panel == "baby":
            draw, title = self.tab_baby, "A baby catfish hatched!"
        if title:
            self.text(scr, title, self.f_big, ACC, (rr.x + 14, rr.y + 22))
        top = 58 + (extra_rows if self.panel == "shop" else 0)
        view = pygame.Rect(rr.x + 6, rr.y + top, rr.w - 12, rr.h - top - 6)
        self.search_rect = None
        if self.panel == "shop" and (self.tab in ("fish", "toys", "upgrades", "themes") or self.tab.startswith("season:")):
            self.draw_search(scr, pygame.Rect(view.x + 4, view.y, view.w - 16, 28))
            view = pygame.Rect(view.x, view.y + 34, view.w, view.h - 34)
        elif g.searching:
            g.stop_search()                 # this tab has no search box: stop typing into an invisible one
        self.view_h = view.h
        key = (self.panel, self.tab)
        off = self.scroll.get(key, 0)
        n_hits = len(self.hits)
        n_tips = len(self.tips)
        scr.set_clip(view)
        self.content_h = draw(scr, view, view.y - off)
        scr.set_clip(None)
        # drop hits that are scrolled out of view, clip the rest
        kept = self.hits[:n_hits]
        for hr, cb in self.hits[n_hits:]:
            c = hr.clip(view)
            if c.w > 0 and c.h > 0:
                kept.append((c, cb))
        self.hits = kept
        self.tips = self.tips[:n_tips] + [(t[0].clip(view), t[1]) for t in self.tips[n_tips:]]
        mx = max(0, self.content_h - view.h)
        if off > mx:
            self.scroll[key] = mx
        self.sb = None
        if mx > 0:
            off = min(off, mx)
            k = view.h / self.content_h
            sb_h = max(24, int(view.h * k))
            sb_y = view.y + int((view.h - sb_h) * (off / mx))
            track = pygame.Rect(view.right - 10, view.y, 9, view.h)
            self.sb = (track, sb_y, sb_h, mx, key)
            hot = self.sb_drag is not None or (self.mouse is not None and track.inflate(6, 0).collidepoint(self.mouse))
            scr.fill(BORDER, track)
            scr.fill(_lighten(GOOD, 0.3) if hot else GOOD, (track.x, sb_y, track.w, sb_h))
            for gy in (-3, 0, 3):                 # grip lines on the thumb
                scr.fill(_darken(GOOD, 0.6), (track.x + 2, sb_y + sb_h // 2 + gy, track.w - 4, 1))

    def draw_search(self, scr, r):
        g = self.g
        typing = g.searching
        self.box(scr, r, (34, 40, 58) if typing else (28, 32, 46), border=ACC if typing else BORDER)
        txt = self.search
        if txt or typing:
            caret = "_" if typing and int(g.now * 2) % 2 == 0 else ""
            self.text(scr, txt + caret, self.f_norm, TEXT, (r.x + 30, r.y + 7))
        else:
            self.text(scr, "Search...", self.f_norm, DIM, (r.x + 30, r.y + 7))
        # magnifying glass
        pygame.draw.circle(scr, DIM, (r.x + 14, r.y + 12), 6, 2)
        pygame.draw.line(scr, DIM, (r.x + 18, r.y + 16), (r.x + 22, r.y + 21), 3)
        self.search_rect = r
        self.hits.append((r, g.start_search))
        if txt:
            self.button(scr, (r.right - 30, r.y + 2, 26, 24), "x", self.clear_search, col=NAV, font=self.f_small,
                        tip=["Clear search"])

    def clear_search(self):
        self.search = ""
        self.g.stop_search()

    def scroll_click(self, pos):
        """grab the scrollbar thumb (or click the track to jump there)"""
        if not self.sb:
            return False
        track, sb_y, sb_h, mx, key = self.sb
        if not track.inflate(6, 0).collidepoint(pos):
            return False
        if sb_y <= pos[1] < sb_y + sb_h:
            self.sb_drag = pos[1] - sb_y
        else:
            self.sb_drag = sb_h // 2
            self.drag_scroll_to(pos)
        return True

    def drag_scroll_to(self, pos):
        if not self.sb or self.sb_drag is None:
            return
        track, sb_y, sb_h, mx, key = self.sb
        top = pos[1] - self.sb_drag
        k = (top - track.y) / max(1, track.h - sb_h)
        self.scroll[key] = int(max(0.0, min(1.0, k)) * mx)

    def row(self, scr, view, y, icon, title, lines, btn_label, btn_cb, enabled, tcol=TEXT, btn_col=GOOD,
            tip=None):
        rr = pygame.Rect(view.x + 4, y, view.w - 16, ROW_H - 4)
        self.box(scr, rr, BG2)
        if icon is not None:
            ir = icon.get_rect(center=(rr.x + 44, rr.centery))
            if ir.w > 80:
                icon = pygame.transform.scale(icon, (80, int(icon.get_height() * 80 / icon.get_width())))
                ir = icon.get_rect(center=(rr.x + 44, rr.centery))
            scr.blit(icon, ir)
        tx = rr.x + 92
        bw = max(110, self.f_norm.size(btn_label)[0] + 24) if btn_label else 0
        tw = rr.right - tx - bw - 20
        self.text(scr, title, self.f_norm, tcol, (tx, rr.y + 8))
        yy = rr.y + 30
        out = []
        for ln in lines[:2]:
            col = DIM
            if isinstance(ln, tuple):
                ln, col = ln
            out += [(w, col) for w in self.wrap(ln, self.f_small, tw)]
        for ln, col in out[:3]:
            self.text(scr, ln, self.f_small, col, (tx, yy))
            yy += 16
        if btn_label:
            self.button(scr, (rr.right - bw - 10, rr.centery - 17, bw, 34), btn_label, btn_cb, enabled,
                        col=btn_col, tip=tip)
        return rr

    def tab_fish(self, scr, view, y, season=None):
        g, s = self.g, self.g.state
        cap = E.capacity(s)
        n = len(s["fish"])
        y0 = y
        full = n >= cap
        if not season:
            self.text(scr, f"Tank: {n}/{cap} fish  ({TANK_NAMES[E.ulv(s, 'tank')]})", self.f_norm,
                      ACC if n >= cap else TEXT, (view.x + 8, y + 2))
            self.text(scr, "New species give +3% scales forever.", self.f_small, DIM, (view.x + 8, y + 22))
            y += 42
        found = 0
        for sp in SEASONAL_SPECIES:
            why = E.seasonal_fish_buyable(s, sp["id"])
            if why == "season" or sp["season"] != season:
                continue                      # holiday fish live in their own tab
            if not self.match(sp["name"], sp["blurb"]):
                continue
            found += 1
            c = E.species_cost(s, sp["id"])
            holiday = SEASONS[sp["season"]]["name"]
            ever = sp["id"] in s.get("seasonal_owned", [])
            note = f"{holiday} special! One per tank." if E.in_season(sp["season"]) else "One per tank."
            fish = next((f for f in s["fish"] if f["sp"] == sp["id"]), None)
            each = E.fish_rate(s, fish or dict(sp=sp["id"], lv=1, happy=70, full=80)) * E.fish_mult(s)
            lines = [(f"{E.fmt(each)}/s  -  2x your best catfish. {note}", (255, 170, 80)), sp["blurb"]]
            if why == "owned":
                lab, ok = "In tank", False
            else:
                lab, ok = ("Tank full" if full else E.fmt(c)), (not full) and g.can_afford(c)
            self.row(scr, view, y, sprites.fish_icon(sp["id"], 3), sp["name"] + ("" if ever else "  NEW!"), lines,
                     lab, lambda i=sp["id"]: g.buy_species(i), ok, tcol=(255, 170, 80))
            y += ROW_H
        for sp in ([] if season else SPECIES):
            i = sp["tier"]
            if not E.species_visible(s, i):
                break
            known = E.species_known(s, i) or sp["id"] in s["dex"]
            if not (known and self.match(sp["name"], sp["blurb"])) and self.search.strip():
                continue                      # searching: only show catfish you know that match
            found += 1
            c = E.species_cost(s, sp["id"])
            own = E.owned_count(s, sp["id"])
            if known:
                icon = sprites.fish_icon(sp["id"], 3)
                lines = [(f"{E.fmt(sp['rate'] * E.fish_mult(s))}/s each  -  you have {own}", (170, 220, 250)),
                         sp["blurb"]]
                lab = "Tank full" if full else E.fmt(c)
                self.row(scr, view, y, icon, sp["name"] + ("" if sp["id"] in s["dex"] else "  NEW!"), lines,
                         lab, lambda i=sp["id"]: g.buy_species(i), (not full) and g.can_afford(c))
            else:
                icon = sprites.fish_icon(sp["id"], 3, silhouette=True)
                self.row(scr, view, y, icon, "???", ["Buy the species above to discover this one."],
                         None, None, False, DIM)
            y += ROW_H
        if not season:
            y += self.no_matches(scr, view, y, found)
        return y - y0

    def match(self, name, *_):
        """the Shop search box: does the name contain what was typed? (names only, so it finds what you meant)"""
        q = self.search.strip().lower()
        return not q or q in str(name).lower()

    def section(self, scr, view, y, title, n):
        """a small header over a group of rows (Bought / Not bought yet)"""
        self.text(scr, f"{title}  ({n})", self.f_norm, ACC, (view.x + 8, y + 4))
        return 28

    def tab_toys(self, scr, view, y, season=None):
        g, s = self.g, self.g.state
        y0 = y
        if not season:
            self.text(scr, f"Fish play with toys and shed scales. Total bonus +{int(E.toy_bonus(s) * 100)}%",
                      self.f_small, DIM, (view.x + 8, y + 2))
            y += 24
        items = E.season_items(s, season)["toys"] if season else [t for t in TOYS if E.regular_tab_item(t, E.toy_lv(s, t["id"]))]
        owned = [t for t in items if E.toy_lv(s, t["id"])]
        new = [t for t in items if not E.toy_lv(s, t["id"])]
        if not season:
            new = new[:2]                       # the next two to unlock; the rest stay a surprise
        owned = [t for t in owned if self.match(t["name"], t["desc"])]
        new = [t for t in new if self.match(t["name"], t["desc"])]
        best = max(s["fish"], key=lambda f: E.fish_rate(s, f))
        for title, group in (("Your toys", owned), ("Not bought yet", new)):
            if not group:
                continue
            y += self.section(scr, view, y, title, len(group))
            for t in group:
                lv = E.toy_lv(s, t["id"])
                c = E.toy_cost(s, t["id"])
                maxed = lv >= TOY_MAX_LEVEL
                pay = E.toy_play_value(s, best, t["id"]) if lv else 0
                nxt = f"  (next: +{t['bonus']}%)" if 0 < lv < TOY_MAX_LEVEL else ""
                lines = [(f"Lv {lv}/{TOY_MAX_LEVEL}  +{t['bonus'] * lv}% scales{nxt}", (170, 220, 250)),
                         (f"Pays up to {E.fmt(pay)} scales every time a fish plays with it" if lv else
                          f"{t['desc']} Fish that play with it shed scales!", (255, 214, 90) if lv else DIM)]
                lab = "MAX" if maxed else (("Buy " if lv == 0 else "Up ") + E.fmt(c))
                if t.get("season") and not lv:
                    lines[0] = (f"{SEASONS[t['season']]['name']} special!  +{t['bonus']}% scales per level", (255, 170, 80))
                self.row(scr, view, y, sprites.toy_icon(t["id"], 2), t["name"], lines, lab,
                         lambda i=t["id"]: g.buy_toy(i), (not maxed) and g.can_afford(c),
                         tcol=(255, 170, 80) if t.get("season") else TEXT)
                y += ROW_H
        y += self.no_matches(scr, view, y, owned or new)
        return y - y0

    def no_matches(self, scr, view, y, found):
        if found or not self.search.strip():
            return 0
        self.text(scr, f'Nothing here matches "{self.search.strip()}".', self.f_small, DIM, (view.x + 12, y + 6))
        return 30

    def upgrade_effect(self, uid):
        s = self.g.state
        l = E.ulv(s, uid)
        if uid == "tank":
            nxt = TANK_CAPACITY[min(l + 1, len(TANK_CAPACITY) - 1)]
            return f"{TANK_NAMES[l]}: {E.capacity(s)} fish  ->  {TANK_NAMES[min(l + 1, len(TANK_NAMES) - 1)]}: {nxt}"
        if uid == "filter":
            return f"Now +{20 * l}% scales"
        if uid == "hands":
            return f"Pet power x{E.hands_mult(s):.1f}"
        if uid == "magnet":
            return f"Pop-bubbles worth {E.fmt(E.pop_value(s))}"
        if uid == "bubbler":
            return f"A pop-bubble every ~{E.pop_interval(s):.1f}s"
        if uid == "heater":
            return f"Needs drain x{E.drain_mult(s):.2f}"
        if uid == "light":
            return f"+{E.passive_xp(s):.2f} XP/s per fish"
        if uid == "feeder":
            return "Off" if l == 0 else f"Checks every {max(8, 40 - 7 * l)}s, feeds below {25 + 6 * l}% full"
        if uid == "conditioner":
            return f"Now +{15 * l}% scales  -  water clarity {int(l / 25 * 100)}%"
        if uid == "plants":
            return f"Now +{8 * l}% scales"
        if uid == "pump":
            return f"Toys pay +{int(E.PUMP_EFF * 100 * l)}%"
        if uid == "jar":
            if not l:
                return "Not built yet"
            return f"Fills at {int((0.4 + 0.05 * l) * 100)}% of income, holds {E.jar_minutes(s)} min worth"
        if uid == "hatchery":
            if not l:
                return "Not built yet"
            return f"{E.egg_slots(s)} nest slot(s), hatch time x{E.hatch_speed(s):.2f}, rewards +{10 * (l - 1)}%"
        if uid == "harvestmoon":
            return f"Now +{10 * l}% scales"
        if uid == "seconds":
            return f"Feasts last +{25 * l}% longer"
        if uid == "gravy":
            return f"Feasts come back in x{0.85 ** l:.2f} the time"
        if uid == "reefguard":
            return f"Now +{25 * l}% scales"
        if uid == "moonbubble":
            return f"Pop-bubbles +{25 * l}%"
        if uid == "deepfeed":
            return f"+{E.passive_xp(s):.1f} XP/s per fish"
        if uid == "starfilter":
            return f"Now +{25 * l}% scales"
        if uid == "voidpump":
            return f"Toys pay +{50 * l}%"
        if uid == "eternaltide":
            return f"Now +{50 * l}% scales"
        if uid == "ghostglow":
            return f"Now +{10 * l}% scales"
        if uid == "sparklers":
            return f"Now +{10 * l}% scales"
        if uid == "confetti":
            return f"Bubbles worth +{40 * l}%"
        if uid == "treelights":
            return f"Now +{10 * l}% scales"
        if uid == "cocoa":
            return f"Feasts come back in x{0.85 ** l:.2f} the time"
        if uid == "stockings":
            return f"Gifts +{60 * l}%"
        if uid == "spooky":
            return f"Bubbles worth +{40 * l}%"
        if uid == "treats":
            return f"Visitors x{1 + 0.2 * l:.1f} as often, gifts +{60 * l}%"
        if uid == "rub":
            if not l:
                return "Not learned yet"
            return f"Rub for {E.rub_secs(s)}s, then rest {E.rub_cooldown(s)}s"
        if uid == "autonest":
            return "On - eggs are re-laid for you" if l else "Off"
        if uid == "lucky":
            return f"Golden bubble chance {E.golden_chance(s) * 100:.1f}%"
        if uid == "abyss":
            return f"Now +{50 * l}% scales"
        if uid == "school":
            return f"Now +{2 * l * len(s['fish'])}% scales ({len(s['fish'])} fish)"
        if uid == "polish":
            return f"Pop-bubbles x{1 + l} value"
        if uid == "current":
            return f"Toys pay +{50 * l}%"
        if uid == "timecrystal":
            return f"Eggs x{0.9 ** l:.2f} time, jar +{25 * l}%"
        if uid == "bait":
            return f"Shiny chance {E.shiny_chance(s) * 100:.1f}%, visitor gifts x{1 + l}"
        if uid == "infinity":
            return f"Tank holds {E.capacity(s)} catfish"
        if uid == "care":
            pct, hrs = E.offline_terms(s)
            return f"Offline: {int(pct * 100)}% income for up to {hrs:g}h"
        return ""

    def tab_upgrades(self, scr, view, y, season=None):
        g, s = self.g, self.g.state
        y0 = y
        hidden = 0
        shown = []
        for u in UPGRADES:
            if u.get("season") != season if season else not E.regular_tab_item(u, E.ulv(s, u["id"])):
                continue
            if not E.upgrade_visible(s, u["id"]):
                hidden += 1
                continue
            if self.match(u["name"], u["desc"]):
                shown.append(u)
        bought = [u for u in shown if E.ulv(s, u["id"])]
        new = [u for u in shown if not E.ulv(s, u["id"])]
        for title, group in (("Bought", bought), ("Not bought yet", new)):
            if not group:
                continue
            y += self.section(scr, view, y, title, len(group))
            for u in group:
                l = E.ulv(s, u["id"])
                maxed = l >= u["max"]
                c = E.upgrade_cost(s, u["id"])
                lab = "MAX" if maxed else E.fmt(c)
                self.row(scr, view, y, sprites.upgrade_icon(u["id"], 4), f"{u['name']}  (Lv {l})",
                         [(self.upgrade_effect(u["id"]), (170, 220, 250)), u["desc"]], lab,
                         lambda i=u["id"]: g.buy_upgrade(i), (not maxed) and g.can_afford(c))
                y += ROW_H
        y += self.no_matches(scr, view, y, shown)
        if hidden and not self.search.strip():
            self.text(scr, f"+{hidden} more upgrade{'s' if hidden > 1 else ''} unlock{'' if hidden > 1 else 's'} "
                      "as your tank gets richer...", self.f_small, DIM, (view.x + 12, y + 4))
            y += 26
        return y - y0

    def tab_mine(self, scr, view, y):
        g, s = self.g, self.g.state
        y0 = y
        y += self.tank_tools(scr, view, y)
        y += self.friends_section(scr, view, y)
        gm = E.fish_mult(s)
        for f in sorted(s["fish"], key=lambda f: -E.fish_rate(s, f)):
            sp = SPECIES_BY_ID[f["sp"]]
            rr = pygame.Rect(view.x + 4, y, view.w - 14, ROW_H - 4)
            self.box(scr, rr, BG2)
            ic = sprites.fish_icon(f["sp"], 3, shiny=f.get("shiny", False), look=E.fish_look(f))
            if ic.get_width() > 76:
                ic = pygame.transform.scale(ic, (76, int(ic.get_height() * 76 / ic.get_width())))
            scr.blit(ic, ic.get_rect(center=(rr.x + 40, rr.centery)))
            self.text(scr, f"{f['name']}  Lv {f['lv']}" + E.fish_tags(f), self.f_norm, self.tag_colour(f),
                      (rr.x + 84, rr.y + 4))
            self.button(scr, (rr.right - 230, rr.centery - 13, 92, 26), "Rename",
                        lambda fish=f: g.start_rename(fish), col=TAB, font=self.f_small)
            self.text(scr, f"{sp['name']}  -  +{E.fmt(E.fish_rate(s, f) * gm)}/s", self.f_small, DIM,
                      (rr.x + 84, rr.y + 23))
            bx = rr.x + 84
            for lab, k, col in (("xp", f["xp"] / E.xp_needed(f["lv"]), (150, 130, 250)),
                                ("full", f["full"] / 100, (240, 170, 80)), ("happy", f["happy"] / 100, PINK)):
                self.bar(scr, (bx, rr.y + 41, 70, 8), k, col)
                bx += 78
            if len(s["fish"]) > 1:
                conf = self.confirm == ("rehome", f["uid"])
                lab = "Sure?" if conf else f"Sell +{E.fmt(E.sell_value(s, f))}"

                def cb(u=f["uid"], conf=conf):
                    if conf:
                        self.confirm = None
                        g.rehome(u)
                    else:
                        self.confirm = ("rehome", u)
                bw = max(110, self.f_small.size(lab)[0] + 20)
                self.button(scr, (rr.right - bw - 8, rr.centery - 13, bw, 26), lab, cb,
                            col=BAD if conf else NAV, font=self.f_small)
            y += ROW_H
        return y - y0

    def tab_themes(self, scr, view, y, season=None):
        g, s = self.g, self.g.state
        y0 = y
        if not season:
            self.text(scr, "Change the whole look of the tank. Every theme you own: +5% scales.", self.f_small, DIM,
                      (view.x + 8, y + 2))
            y += 24
        for th in THEMES:
            here = th.get("season") == season if season else E.regular_tab_item(th, th["id"] in s["themes"])
            if not here or not E.theme_visible(s, th["id"]):
                continue
            if not self.match(th["name"], th["desc"]):
                continue
            icon = pygame.Surface((56, 36))
            for yy in range(28):
                k = yy / 27
                icon.fill(tuple(int(th["water"][0][i] + (th["water"][1][i] - th["water"][0][i]) * k) for i in range(3)),
                          (0, yy, 56, 1))
            icon.fill(th["sand"][0], (0, 28, 56, 8))
            for i, pc in enumerate(th["plants"][:3]):
                icon.fill(pc, (8 + i * 16, 12 - i * 3, 3, 16 + i * 3))
            own = th["id"] in s["themes"]
            using = s.get("theme") == th["id"]
            if using:
                lab, ok, col = "In use", False, GOOD
            elif own:
                lab, ok, col = "Use", True, TAB
            else:
                c = E.theme_cost(s, th["id"])
                lab, ok, col = E.fmt(c), g.can_afford(c), GOOD
            extra = f"+{th['bonus']}% scales forever" if th["bonus"] else "Free"
            lines = [(extra, (255, 214, 90)), th["desc"]]
            if th.get("season"):
                if th["id"] == "haunted":
                    for i, pc in enumerate(((240, 238, 245), (230, 116, 24))):
                        icon.fill(pc, (40 + i * 7, 18 - i * 6, 4, 4))
                if th["id"] == "winter":
                    for i, (px, py) in enumerate(((8, 6), (22, 14), (36, 4), (46, 18), (14, 22))):
                        icon.fill((255, 255, 255), (px, py, 3, 3))
                if th["id"] == "midnight":
                    for i, (px, py) in enumerate(((10, 6), (24, 14), (38, 5), (48, 16), (16, 20))):
                        icon.fill(((255, 90, 110), (255, 220, 60), (90, 220, 255), (255, 110, 230), (110, 255, 140))[i],
                                  (px, py, 4, 4))
                if not own:
                    lines[0] = (f"{extra}  -  {SEASONS[th['season']]['name']} only!", (255, 170, 80))
            self.row(scr, view, y, icon, th["name"], lines, lab,
                     lambda i=th["id"]: g.theme_action(i), ok, btn_col=col,
                     tcol=(255, 170, 80) if th.get("season") else TEXT)
            y += ROW_H
        if not season and y - y0 <= 24:
            y += self.no_matches(scr, view, y, False)
        return y - y0

    def tab_feasts(self, scr, view, y, season=None):
        """big meals: one sinks to the sand and every fish comes to eat off it"""
        g, s = self.g, self.g.state
        y0 = y
        for f in FEASTS:
            if f["season"] != season or not E.in_season(season) or not self.match(f["name"]):
                continue
            c = E.feast_cost(s, f)
            wait = g.food_cd.get(f["id"], 0) - g.now
            busy = bool(g.tank.feast)
            lab = "Eating..." if busy else f"Ready in {E.fmt_time(wait + 1)}" if wait > 0 else E.fmt(c)
            ok = not busy and wait <= 0 and g.can_afford(c)
            lines = [(f"{E.feast_bites(s, f)} bites, each worth {f['bite_secs']}s of income", (255, 170, 80)), f["desc"]]
            self.row(scr, view, y, sprites.feast_icon(f["id"]), f["name"], lines, lab,
                     lambda i=f["id"]: g.serve_feast(i), ok, tcol=(255, 170, 80))
            y += ROW_H
        return y - y0

    def tab_season(self, scr, view, y):
        """everything of one holiday in one place: its catfish, theme, toys and upgrades"""
        g, s = self.g, self.g.state
        season = self.tab[7:]
        name = SEASONS[season]["name"]
        y0 = y
        msg = f"{name} specials! Only for sale around {name}."
        if season == "newyear":
            msg = ("New Year's specials! Only until midnight on December 31, 2026! The theme is yours for good. "
                   "The catfish, toys and upgrades stay until your next Spawning Season.")
        for ln in self.wrap(msg, self.f_small, view.w - 30):
            self.text(scr, ln, self.f_small, (255, 190, 120), (view.x + 8, y + 2))
            y += 18
        y += 6
        if season == "christmas":
            y += self.advent_box(scr, view, y)
        if season == "newyear":
            y += self.newyear_box(scr, view, y)
        used, found = self.season_sections(scr, view, y, season)
        y += used
        y += self.no_matches(scr, view, y, found)
        return y - y0

    def newyear_box(self, scr, view, y):
        """the countdown to midnight, and a present to open once"""
        g = self.g
        left = int(E.newyear_left() or 0)
        self.text(scr, f"{left // 3600}h {left % 3600 // 60:02d}m {left % 60:02d}s to 2027!", self.f_norm, (255, 214, 90),
                  (view.x + 8, y + 6))
        if g.state.get("newyear_gift"):
            self.button(scr, (view.right - 230, y, 210, 32), "Present opened", lambda: None, enabled=False)
        else:
            self.button(scr, (view.right - 230, y, 210, 32), "Open your present!", g.open_newyear, col=GOLD)
        return 44

    def advent_box(self, scr, view, y):
        """the advent calendar: 25 little doors, one a day from Dec 1"""
        g, s = self.g, self.g.state
        top = E.advent_today()
        if top is None:
            return 0
        y0 = y
        self.text(scr, "Advent calendar", self.f_norm, (255, 120, 120), (view.x + 8, y + 2))
        ready = E.advent_ready(s)
        if ready:
            lab = "Open today's door!" if len(ready) == 1 else f"Open {len(ready)} doors!"
            self.button(scr, (view.right - 210, y - 2, 190, 30), lab, g.open_advent, col=GOLD)
        y += 30
        opened = set(E.advent_opened(s))
        cols = 13 if view.w >= 13 * 34 + 20 else 9 if view.w >= 9 * 34 + 20 else 5
        size = min(40, (view.w - 24) // cols - 4)
        for n in range(1, 26):
            r, c = divmod(n - 1, cols)
            rr = pygame.Rect(view.x + 10 + c * (size + 4), y + r * (size + 4), size, size)
            if n in opened:
                col, tcol = (60, 110, 70), (200, 240, 200)
            elif n <= top:
                col, tcol = (200, 50, 60), (255, 240, 200)
            else:
                col, tcol = (70, 60, 80), (150, 140, 160)
            self.box(scr, rr, col)
            if n == 25:
                pygame.draw.rect(scr, (255, 214, 90), rr, 2)
            self.text(scr, "ok" if n in opened else str(n), self.f_small, tcol, rr.center, anchor="center")
        y += ((25 + cols - 1) // cols) * (size + 4) + 4
        msg = ("The first door opens on December 1." if top == 0 else
               "One door a day until Christmas. Missed a day? Open it later. Door 25 is a big one!")
        self.text(scr, msg, self.f_small, DIM, (view.x + 8, y))
        y += 26
        return y - y0

    def season_sections(self, scr, view, y, season):
        """one holiday's feasts, catfish, theme, toys and upgrades, under small headers"""
        s = self.g.state
        y0 = y
        items = E.season_items(s, season)
        found = False
        for key, title, fn in (("feasts", "Limited-edition feasts", self.tab_feasts), ("fish", "Catfish", self.tab_fish),
                               ("themes", "Tank theme", self.tab_themes),
                               ("toys", "Toys", self.tab_toys), ("upgrades", "Upgrades", self.tab_upgrades)):
            if not [i for i in items[key] if self.match(i["name"], i.get("desc", ""), i.get("blurb", ""))]:
                continue
            found = True
            self.text(scr, title, self.f_norm, (255, 170, 80), (view.x + 8, y + 2))
            y += 26
            y += fn(scr, view, y, season=season)
            y += 6
        return y - y0, found

    def tab_hatchery(self, scr, view, y):
        g, s = self.g, self.g.state
        y0 = y
        lv = E.ulv(s, "hatchery")
        if not lv:
            for ln in self.wrap("Build the Hatchery (Shop > Upgrades) to lay eggs for free. "
                                "When they hatch, baby fry swim around, every fish grows, and you get a gift of scales.",
                                self.f_small, view.w - 30):
                self.text(scr, ln, self.f_small, TEXT, (view.x + 10, y))
                y += 18
            return y - y0 + 10
        slots = E.egg_slots(s)
        nxt = next((l for l in range(lv + 1, 11) if 1 + (l - 1) // 3 > 1 + (lv - 1) // 3), None)
        more = f"  (next slot at Hatchery Lv {nxt})" if nxt else ""
        self.text(scr, f"Nest: {len(s['eggs'])}/{slots} eggs{more}", self.f_norm, TEXT, (view.x + 8, y + 2))
        ready = [e for e in s["eggs"] if e["left"] <= 0]
        if ready:
            self.button(scr, (view.right - 200, y - 2, 180, 30), f"Hatch {len(ready)} ready!", g.hatch_ready,
                        col=GOLD)
        y += 26
        st = s["stats"]
        self.text(scr, f"Nursery: {st.get('eggs_hatched', 0)} eggs hatched  -  {st.get('babies', 0)} babies  -  "
                       f"{st.get('shiny_babies', 0)} shiny  -  {st.get('empty_eggs', 0)} empty",
                  self.f_small, (200, 180, 255), (view.x + 8, y))
        y += 22
        if E.ulv(s, "autonest"):
            on = not s.get("autonest_off")
            self.button(scr, (view.x + 8, y, 190, 28), "Auto-Nest: ON" if on else "Auto-Nest: OFF",
                        g.toggle_autonest, col=GOOD if on else NAV,
                        tip=["Auto-Nest", "Turn it off to change which eggs you lay"])
            self.text(scr, "Re-lays the same eggs after they hatch." if on else
                      "Paused: lay whichever eggs you want.", self.f_small, DIM, (view.x + 210, y + 7))
            y += 36
        for e in s["eggs"]:
            cl = CLUTCHES_BY_ID[e["c"]]
            rr = pygame.Rect(view.x + 4, y, view.w - 16, 44)
            self.box(scr, rr, BG2)
            pygame.draw.ellipse(scr, cl["color"], (rr.x + 14, rr.y + 8, 20, 26))
            done = e["left"] <= 0
            self.text(scr, cl["name"], self.f_norm, ACC if done else TEXT, (rr.x + 48, rr.y + 6))
            txt = "Ready to hatch!" if done else f"{E.fmt_time(e['left'])} left"
            reward = ("could be anything!" if e["c"] == "mystery" else
                      f"+{E.fmt(E.clutch_reward(s, e))} & +{E.clutch_levels(s, e['c']):.1f} lv each")
            self.text(scr, f"{txt}   {reward}",
                      self.f_small,
                      (255, 214, 90) if done else DIM, (rr.x + 48, rr.y + 25))
            self.bar(scr, (rr.right - 230, rr.y + 16, 170, 12), 1 - e["left"] / max(1, e["total"]),
                     (255, 214, 90) if done else (150, 200, 240))
            conf = self.confirm == ("egg", id(e))

            def rm(e=e, conf=conf):
                if conf:
                    self.confirm = None
                    g.remove_egg(e)
                else:
                    self.confirm = ("egg", id(e))
            self.button(scr, (rr.right - 50, rr.y + 8, 40, 28), "?" if conf else "x", rm, col=BAD if conf else NAV,
                        tip=["Click again to remove" if conf else "Remove this egg",
                             "Mystery Eggs go back to your stash" if e["c"] == "mystery" else "Its timer is lost"])
            y += 48
        y += 6
        full = len(s["eggs"]) >= slots
        if s.get("mystery", 0) > 0:
            from .data import MYSTERY_EGG as M
            icon = pygame.Surface((24, 30), pygame.SRCALPHA)
            pygame.draw.ellipse(icon, M["color"], (2, 2, 20, 26))
            self.text(icon, "?", self.f_small, (255, 255, 255), (12, 16), "center")
            lines = [(f"You have {s['mystery']}  -  hatches in {E.fmt_time(E.clutch_time(s, 'mystery'))}",
                      (210, 180, 255)), M["desc"]]
            self.row(scr, view, y, icon, "Mystery Egg", lines, "Nest full" if full else "Lay (free)",
                     lambda: g.lay_clutch("mystery"), not full)
            y += ROW_H
        for cl in CLUTCHES:
            fake = dict(c=cl["id"], inc=E.income(s))
            lines = [(f"{E.fmt_time(E.clutch_time(s, cl['id']))}  -  +{E.fmt(E.clutch_reward(s, fake))} scales, "
                      f"+{E.clutch_levels(s, cl['id']):.1f} levels to every fish", (255, 214, 90)), cl["desc"]]
            icon = pygame.Surface((24, 30), pygame.SRCALPHA)
            pygame.draw.ellipse(icon, cl["color"], (2, 2, 20, 26))
            pygame.draw.ellipse(icon, (255, 255, 255), (6, 6, 5, 7))
            self.row(scr, view, y, icon, cl["name"], lines, "Nest full" if full else "Lay (free)",
                     lambda i=cl["id"]: g.lay_clutch(i), not full)
            y += ROW_H
        return y - y0

    def tab_baby(self, scr, view, y):
        """mandatory choice: a hatchling arrived but the tank is full"""
        g, s = self.g, self.g.state
        y0 = y
        if not s.get("pending"):
            return 0
        b = s["pending"][0]
        sp = SPECIES_BY_ID[b["sp"]]
        rr = pygame.Rect(view.x + 4, y, view.w - 16, 92)
        self.box(scr, rr, (60, 54, 40))
        ic = sprites.fish_icon(b["sp"], 4, shiny=b.get("shiny", False), look=E.fish_look(b))
        scr.blit(ic, ic.get_rect(center=(rr.x + 70, rr.centery)))
        self.text(scr, f"{b['name']} the baby {sp['name']}" + E.fish_tags(b),
                  self.f_norm, ACC, (rr.x + 150, rr.y + 10))
        self.text(scr, "Your tank is full! Sell this baby, or sell a fish below to make room.", self.f_small,
                  TEXT, (rr.x + 150, rr.y + 34))
        grown = E.fish_rate(s, dict(b, grow=0)) * E.fish_mult(s)
        self.text(scr, f"Earns +{E.fmt(grown)}/s grown  (+{E.fmt(grown * 0.25)}/s as a fry)", self.f_small,
                  (170, 220, 250), (rr.x + 150, rr.y + 52))
        more = len(s["pending"]) - 1
        if more:
            self.text(scr, f"(+{more} more hatchling{'s' if more > 1 else ''} waiting)", self.f_small, DIM,
                      (rr.x + 150, rr.y + 70))
        self.button(scr, (rr.right - 200, rr.bottom - 40, 186, 32), f"Sell baby +{E.fmt(E.sell_value(s, b))}",
                    g.sell_pending, col=BAD)
        y += 100
        self.text(scr, "Or sell one of these to keep the baby:", self.f_norm, TEXT, (view.x + 8, y + 2))
        y += 26
        gm = E.fish_mult(s)
        for f in sorted(s["fish"], key=lambda f: E.fish_rate(s, f)):
            fsp = SPECIES_BY_ID[f["sp"]]
            row = pygame.Rect(view.x + 4, y, view.w - 16, 48)
            self.box(scr, row, BG2)
            fic = sprites.fish_icon(f["sp"], 2, shiny=f.get("shiny", False), look=E.fish_look(f))
            scr.blit(fic, fic.get_rect(center=(row.x + 44, row.centery)))
            self.text(scr, f"{f['name']}  Lv {f['lv']}" + E.fish_tags(f), self.f_norm,
                      TEXT, (row.x + 92, row.y + 6))
            self.text(scr, f"{fsp['name']}  -  +{E.fmt(E.fish_rate(s, f) * gm)}/s", self.f_small, DIM,
                      (row.x + 92, row.y + 26))
            self.button(scr, (row.right - 150, row.centery - 14, 140, 28), f"Sell +{E.fmt(E.sell_value(s, f))}",
                        lambda u=f["uid"]: g.rehome(u), col=NAV, font=self.f_small)
            y += 52
        return y - y0

    def tab_spawn(self, scr, view, y):
        g, s = self.g, self.g.state
        y0 = y
        lines = ("Start a Spawning Season: release your tank into the river, collect pearls and spend them on the "
                 "Ring Tree, which lasts forever. The more you've earned this season, the more pearls you get. You keep "
                 "pearls, Rings, Fishdex, themes and shinies. Scales, fish, toys and upgrades reset.")
        for ln in self.wrap(lines, self.f_small, view.w - 30):
            self.text(scr, ln, self.f_small, TEXT, (view.x + 10, y))
            y += 17
        y += 8
        p = E.pearls_for(s)
        scr.blit(sprites.pearl_icon(4), (view.x + 10, y))
        self.text(scr, f"Pearls to spend: {s['pearls']}   (seasons: {s['spawns']})", self.f_big, TEXT,
                  (view.x + 44, y))
        y += 34
        self.text(scr, f"Earned this season: {E.fmt(s['earned_run'])} scales", self.f_norm, DIM, (view.x + 10, y))
        y += 24
        nxt = E.next_pearls_at(s)
        if p <= 0:
            self.text(scr, f"You can spawn once you've earned {E.fmt(nxt)} this season.", self.f_norm, (255, 160, 160),
                      (view.x + 10, y))
            y += 30
        else:
            self.text(scr, f"Spawning now collects +{p} pearls", self.f_norm, (200, 255, 200), (view.x + 10, y))
            y += 24
            self.text(scr, f"More pearls at {E.fmt(nxt)} earned", self.f_small, DIM, (view.x + 10, y))
            y += 24
            conf = self.confirm == ("spawn",)

            def cb():
                if conf:
                    self.confirm = None
                    g.spawn()
                else:
                    self.confirm = ("spawn",)
            self.button(scr, (view.x + 10, y, 260, 34), "Are you sure? Click again" if conf else "Begin Spawning Season",
                        cb, col=BAD if conf else (120, 100, 190))
            y += 44
        y += 6
        found = sum(1 for n in PEARL_TREE if E.tree_visible(s, n["id"]))
        self.button(scr, (view.x + 10, y, 300, 40), "Open the Ring Tree", self.open_rings, col=(120, 100, 190))
        self.text(scr, f"Rings found: {found} of {len(PEARL_TREE)}", self.f_small, DIM, (view.x + 324, y + 13))
        y += 50
        return y - y0

    def tab_dex(self, scr, view, y):
        g, s = self.g, self.g.state
        y0 = y
        n = len(s["dex"])
        self.text(scr, f"Discovered {n}/{len(SPECIES)}  -  +{3 * n}% scales   Shinies {len(s.get('shinies', []))}"
                       f"   Colours {len(s.get('morphs_seen', []))}/{len(MORPHS)}",
                  self.f_norm, TEXT, (view.x + 8, y))
        y += 26
        if self.dex_sel and self.dex_sel in s["dex"]:
            sp = SPECIES_BY_ID[self.dex_sel]
            rr = pygame.Rect(view.x + 4, y, view.w - 16, 100)
            self.box(scr, rr, BG2)
            ic = sprites.fish_icon(sp["id"], 4)
            scr.blit(ic, ic.get_rect(center=(rr.x + 60, rr.centery)))
            tx = rr.x + 130
            self.text(scr, sp["name"], self.f_big, ACC, (tx, rr.y + 6))
            hab = {"bottom": "Bottom dweller", "mid": "Mid-water cruiser", "glass": "Glass & rock grazer",
                   "inverted": "Swims upside down"}[sp["habitat"]]
            self.text(scr, f"{hab}  -  base {E.fmt(sp['rate'])}/s  -  owned {E.owned_count(s, sp['id'])}",
                      self.f_small, (170, 220, 250), (tx, rr.y + 38))
            yy = rr.y + 58
            for ln in self.wrap(sp["blurb"], self.f_small, rr.right - tx - 10)[:2]:
                self.text(scr, ln, self.f_small, TEXT, (tx, yy))
                yy += 17
            y += 108
        cols = max(1, (view.w - 10) // 185)
        cw = (view.w - 16) // cols
        for i, sp in enumerate(SPECIES):
            cx = view.x + 4 + (i % cols) * cw
            cy = y + (i // cols) * 106
            rr = pygame.Rect(cx, cy, cw - 6, 100)
            have = sp["id"] in s["dex"]
            sel = self.dex_sel == sp["id"]
            col = BG3 if sel else BG2
            if have and self.hovered(rr):
                col = _lighten(col, 0.1)
            self.box(scr, rr, col)
            ic = sprites.fish_icon(sp["id"], 3, silhouette=not have)
            if ic.get_width() > rr.w - 10:
                ic = pygame.transform.scale(ic, (rr.w - 10, int(ic.get_height() * (rr.w - 10) / ic.get_width())))
            scr.blit(ic, ic.get_rect(center=(rr.centerx, rr.y + 32)))
            nm = self.wrap(sp["name"], self.f_small, rr.w - 12) if have else [f"#{i + 1}  ???"]
            ny = rr.bottom - 8 - 17 * len(nm[:2])
            for ln in nm[:2]:
                self.text(scr, ln, self.f_small, TEXT if have else DIM, (rr.centerx, ny), "midtop")
                ny += 17
            if sp["id"] in s.get("shinies", []):
                self.text(scr, "*", self.f_big, (255, 150, 230), (rr.right - 8, rr.y + 2), "topright")
            if have:
                self.hits.append((rr, lambda i=sp["id"]: setattr(self, "dex_sel", i)))
        rows = (len(SPECIES) + cols - 1) // cols
        return y - y0 + rows * 106

    def close_promo(self):
        self.promo_closed = True
        try:
            os.makedirs(os.path.dirname(cc_promo.DISMISSED), exist_ok=True)
            open(cc_promo.DISMISSED, "w").close()
        except OSError:
            pass

    def tab_settings(self, scr, view, y):
        g = self.g
        st = g.state["settings"]
        y0 = y
        import pygame as _pg

        def label(t):
            self.text(scr, t, self.f_norm, TEXT, (view.x + 12, y + 6))

        def sb(x, w, lab, cb, on=False):
            self.button(scr, (x, y, w, 28), lab, cb, col=GOOD if on else NAV)

        X = view.x + 170
        if not g.web:                     # window-only settings
            label("Tank width")
            sb(X, 34, "-", lambda: g.change_setting("width", max(0.2, round(st["width"] - 0.05, 2))))
            self.text(scr, f"{int(st['width'] * 100)}%", self.f_norm, ACC, (X + 70, y + 14), "center")
            sb(X + 106, 34, "+", lambda: g.change_setting("width", min(1.0, round(st["width"] + 0.05, 2))))
            y += 36
            label("Position")
            for i, a in enumerate(("left", "center", "right")):
                sb(X + i * 86, 80, a.title(), lambda a=a: g.change_setting("align", a), st["align"] == a and not g.tank_pos())
            self.text(scr, "or drag the tank anywhere", self.f_small, DIM, (X + 3 * 86 + 6, y + 8))
            y += 36
            label("Pixel size")
            for i, (lab, v) in enumerate((("Small", 2), ("Medium", 3), ("Large", 4))):
                sb(X + i * 86, 80, lab, lambda v=v: g.change_setting("scale", v), st["scale"] == v)
            y += 36
            label("Opacity")
            sb(X, 34, "-", lambda: g.change_setting("opacity", max(120, st["opacity"] - 15)))
            self.text(scr, f"{int(st['opacity'] / 2.55)}%", self.f_norm, ACC, (X + 70, y + 14), "center")
            sb(X + 106, 34, "+", lambda: g.change_setting("opacity", min(255, st["opacity"] + 15)))
            y += 36
            from . import winutil
            mons = winutil.monitors()
            cur = st.get("monitor", -1)
            cur = 0 if cur < 0 or cur >= len(mons) else cur
            label("Monitor")
            sb(X, 34, "<", lambda: g.change_setting("monitor", (cur - 1) % len(mons)))
            self.text(scr, f"{cur + 1} / {len(mons)}" + ("  (main)" if mons[cur]["primary"] else ""), self.f_norm, ACC,
                      (X + 100, y + 14), "center")
            sb(X + 166, 34, ">", lambda: g.change_setting("monitor", (cur + 1) % len(mons)))
            y += 36
            label("Always on top")
            sb(X, 80, "On", lambda: g.change_setting("topmost", True), st["topmost"])
            sb(X + 86, 80, "Off", lambda: g.change_setting("topmost", False), not st["topmost"])
            y += 36
        label("Sound")
        sb(X, 80, "On", lambda: g.change_setting("sound", True), st["sound"])
        sb(X + 86, 80, "Off", lambda: g.change_setting("sound", False), not st["sound"])
        sb(X + 182, 34, "-", lambda: g.change_setting("volume", max(0.0, round(st["volume"] - 0.1, 1))))
        self.text(scr, f"{int(st['volume'] * 100)}%", self.f_norm, ACC, (X + 250, y + 14), "center")
        sb(X + 282, 34, "+", lambda: g.change_setting("volume", min(1.0, round(st["volume"] + 0.1, 1))))
        y += 36
        label("Calm sounds")
        amb = st.get("ambience", "off")
        sb(X, 80, "Off", lambda: g.change_setting("ambience", "off"), amb == "off")
        sb(X + 86, 80, "Water", lambda: g.change_setting("ambience", "water"), amb == "water")
        sb(X + 172, 150, "Water + music", lambda: g.change_setting("ambience", "music"), amb == "music")
        self.text(scr, "(soft background sounds)", self.f_small, DIM, (X + 332, y + 6))
        y += 36
        if not g.web:
            label("Updates")
            sb(X, 80, "On", lambda: g.change_setting("autoupdate", True), st.get("autoupdate", True))
            sb(X + 86, 80, "Off", lambda: g.change_setting("autoupdate", False), not st.get("autoupdate", True))
            self.button(scr, (X + 172, y, 210, 28), "Check for updates", g.check_updates, col=GOOD,
                        tip=["Check for updates", "Looks on GitHub for a newer version right now"])
            ustate = {"checking": "checking...", "none": "up to date", "available": "update ready!",
                      "downloading": "downloading...", "error": "failed",
                      "offline": "offline"}.get(g.updater.state, "")
            if not g.updater.enabled:
                ustate = "no update source set"
            self.text(scr, f"v{VERSION}  {ustate}", self.f_small, DIM, (X + 392, y + 6))
            y += 36
            if cc_promo.wanted() and not getattr(self, "promo_closed", False):   # only without the launcher
                label("More games")
                self.button(scr, (X, y, 210, 28), "Get CC Game Launcher", lambda: cc_promo.webbrowser.open(cc_promo.PAGE),
                            col=NAV, tip=["CC Game Launcher (optional)", "All the CC games in one place, without",
                                          "finding and downloading each one yourself"])
                self.button(scr, (X + 220, y, 90, 28), "Not now", self.close_promo, col=NAV)
                y += 36
        if g.web:                         # the save lives in this browser: a code to keep it safe
            label("Backup")
            self.button(scr, (X, y, 200, 28), "Copy backup code", g.copy_backup, col=GOOD,
                        tip=["Copy backup code", "Keep it somewhere safe in case", "this browser's data is cleared"])
            self.button(scr, (X + 210, y, 200, 28), "Restore from code", g.restore_backup, col=NAV,
                        tip=["Restore from code", "Paste a backup code to get", "that tank back"])
            y += 36
        if not g.web:                     # the web version already sizes everything to the screen
            label("UI size")
            cur_k = float(st.get("uiscale", 1.0))
            for i, kk in enumerate(UI_SCALES):
                sb(X + i * 86, 80, f"{int(kk * 100)}%", lambda kk=kk: g.change_setting("uiscale", kk), cur_k == kk)
            self.text(scr, "(bigger text and buttons)", self.f_small, DIM, (X + 268, y + 6))
            y += 36
        label("Brightness")
        bnow = int(st.get("brightness", 0))
        sb(X, 34, "-", lambda: g.change_setting("brightness", max(-5, bnow - 1)))
        self.text(scr, ("+" if bnow > 0 else "") + str(bnow), self.f_norm, ACC, (X + 70, y + 14), "center")
        sb(X + 106, 34, "+", lambda: g.change_setting("brightness", min(5, bnow + 1)))
        sb(X + 150, 80, "Reset", lambda: g.change_setting("brightness", 0), False)
        self.text(scr, "(darker / brighter tank)", self.f_small, DIM, (X + 240, y + 6))
        y += 36
        label("Name tags")
        sb(X, 80, "On", lambda: g.change_setting("nametags", True), st.get("nametags", True))
        sb(X + 86, 80, "Off", lambda: g.change_setting("nametags", False), not st.get("nametags", True))
        self.text(scr, "(names you give show above your fish)", self.f_small, DIM, (X + 182, y + 6))
        y += 36
        label("Money numbers")
        sb(X, 80, "On", lambda: g.change_setting("money_numbers", True), st.get("money_numbers", True))
        sb(X + 86, 80, "Off", lambda: g.change_setting("money_numbers", False), not st.get("money_numbers", True))
        self.text(scr, "(the +numbers that pop up in the tank)", self.f_small, DIM, (X + 182, y + 6))
        y += 36
        label("Bugs & Support")
        self.button(scr, (X, y, 150, 28), "Report a bug", lambda: g.report("bug"), col=BAD,
                    tip=["Report a bug", "Opens GitHub in your browser with", "your game version filled in"])
        self.button(scr, (X + 156, y, 130, 28), "Get help", lambda: g.report("help"), col=NAV,
                    tip=["Get help", "Ask a question on GitHub"])
        self.text(scr, "(needs a free GitHub account)", self.f_small, DIM, (X + 296, y + 6))
        y += 36
        label("Performance")
        pw = st.get("power", "normal")
        sb(X, 80, "Normal", lambda: g.change_setting("power", "normal"), pw != "saver")
        sb(X + 86, 130, "Battery saver", lambda: g.change_setting("power", "saver"), pw == "saver")
        self.text(scr, "(try this if your computer is lagging)", self.f_small, DIM, (X + 226, y + 6))
        y += 36
        label("Day & night")
        sb(X, 80, "Clock", lambda: g.change_setting("daynight", True), st.get("daynight", True))
        sb(X + 86, 110, "Always day", lambda: g.change_setting("daynight", False), not st.get("daynight", True))
        self.text(scr, "(follows your computer's clock)", self.f_small, DIM, (X + 206, y + 6))
        y += 44
        conf = self.confirm == ("reset",)

        def reset():
            if conf:
                self.confirm = None
                g.reset_save()
            else:
                self.confirm = ("reset",)
        if not g.web:                     # a browser tab has nothing to quit, and its menus don't move
            self.button(scr, (view.x + 12, y, 140, 30), "Save & Quit", g.quit, col=GOOD)
            self.button(scr, (view.x + 370, y, 200, 30), "Reset panel spot", self.reset_panel_pos, col=NAV)
        self.button(scr, (view.x + (12 if g.web else 160), y, 200, 30), "Really erase everything?" if conf else "Reset save",
                    reset, col=BAD)
        y += 44
        st_ = g.state["stats"]
        help_ = ["HOW TO PLAY",
                 "Click a catfish to pet it: scales, happiness & XP.",
                 "Pop the floating bubbles for scales. Golden ones are worth 10x!",
                 "Feed with the food buttons. Hungry fish show a thought bubble and slow down.",
                 "Happy, well-fed, high-level fish shed more scales. Toys keep them happy.",
                 "Drag toys to rearrange the tank. Hover a fish to see its needs.",
                 f"Stats: {st_['pets']} pets, {st_['pops']} pops, {st_['fed']} snacks, "
                 f"played {E.fmt_time(st_['playtime'])}."]
        for i, ln in enumerate(help_):
            self.text(scr, ln, self.f_norm if i == 0 else self.f_small, ACC if i == 0 else DIM, (view.x + 12, y))
            y += 18
        return y - y0 + 8
