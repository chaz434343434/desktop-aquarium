"""Procedural pixel art. Everything is drawn at low resolution and scaled up."""
import colorsys
import math
import random
import time

import pygame

from .data import SPECIES_BY_ID
from .data import MORPHS


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def dark(c, k=0.55):
    return tuple(int(v * k) for v in c[:3])


def light(c, k=0.35):
    return tuple(int(v + (255 - v) * k) for v in c[:3])


# (t, up, down): half-heights along the body, t=0 tail .. t=1 nose
PROFILES = {
    "cory": [(0, .35, .35), (.3, .8, .8), (.55, 1, 1), (.8, .9, .9), (.95, .6, .7), (1, .3, .45)],
    "pleco": [(0, .3, .3), (.35, .75, .6), (.6, .95, .7), (.85, .9, .7), (1, .45, .6)],
    "long": [(0, .3, .3), (.3, .65, .6), (.6, .95, .9), (.85, .85, .8), (1, .3, .45)],
    "syno": [(0, .3, .3), (.35, .8, .7), (.6, 1, .9), (.85, .8, .8), (1, .35, .45)],
    "banjo": [(0, .18, .18), (.45, .3, .3), (.6, .7, .55), (.82, 1, .8), (1, .5, .5)],
}
# (t start, t end, height as fraction of body height)
DORSAL = {"cory": (.45, .68, 1.0), "pleco": (.3, .72, .7), "long": (.55, .68, .9),
          "syno": (.45, .7, 1.0), "banjo": (.6, .72, .4)}


def _profile(shape, t):
    pts = PROFILES[shape]
    for (t0, u0, d0), (t1, u1, d1) in zip(pts, pts[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0) if t1 > t0 else 0
            return u0 + (u1 - u0) * k, d0 + (d1 - d0) * k
    return pts[-1][1], pts[-1][2]


def spectrum_colour(t, whiten=0.0):
    """t = 0 at the tail (violet) ... 1 at the head (red): one smooth, fully bright rainbow"""
    r, g, b = colorsys.hsv_to_rgb((0.8 * (1 - t)) % 1.0, 0.85, 1.0)
    return lerp((int(r * 255), int(g * 255), int(b * 255)), (255, 255, 255), whiten)


def build_fish(sp, frame):
    L, H = sp["size"]
    shape = sp["shape"]
    rng = random.Random(sp.get("seed", sp["id"]))
    tw = max(3, L // 3)
    bl = sp.get("barbel", 0)
    dsh = DORSAL[shape]
    dh = int(round(H * dsh[2] * (0.38 if shape == "long" else 0.5))) + 1
    W = tw + L + bl + 3
    SH = H + dh + 6
    ox = tw + 1
    hh = H / 2
    cy = dh + 2 + hh
    body, fins = {}, {}
    vmap, tmap = {}, {}
    pat = sp["pat"]
    pattern = sp["pattern"]
    alpha = 255
    if pattern == "glass":
        alpha = 95

    # ---- body
    for i in range(L):
        t = i / (L - 1)
        up, dn = _profile(shape, t)
        top, bot = cy - up * hh, cy + dn * hh
        for y in range(int(top) - 1, int(bot) + 2):
            yc = y + 0.5
            if top <= yc <= bot:
                v = (yc - top) / max(0.01, bot - top)
                if v < 0.28:
                    c = dark(sp["body"], 0.82)
                elif v < 0.66:
                    c = sp["body"]
                else:
                    c = sp["belly"]
                body[(ox + i, y)] = c
                vmap[(ox + i, y)] = v
                tmap[(ox + i, y)] = t

    # ---- patterns
    keys = list(body)
    if pattern in ("sunflower", "golden"):
        for p in keys:
            if tmap[p] > 0.72:
                body[p] = lerp(body[p], (240, 140, 40), 0.35)
            if vmap[p] < 0.7 and rng.random() < 0.16:
                body[p] = pat
    elif pattern == "sheen":
        for p in keys:
            if 0.3 < vmap[p] < 0.6:
                body[p] = lerp(body[p], pat, 0.45)
    elif pattern == "stripe_h":
        for p in keys:
            if 0.4 < vmap[p] < 0.62 and tmap[p] < 0.92:
                body[p] = pat
    elif pattern in ("spots", "dots", "leopard"):
        dens = {"spots": 0.12, "dots": 0.18, "leopard": 0.2}[pattern]
        for p in keys:
            if vmap[p] < 0.72 and rng.random() < dens:
                body[p] = pat
        if pattern == "leopard":
            for p in keys:
                if 0.45 < vmap[p] < 0.6 and p[0] % 2 == 0:
                    body[p] = pat
    elif pattern == "dots_big":
        for p in keys:
            if (p[0] // 2 + p[1] // 2 * 3 + rng.randint(0, 1)) % 3 == 0 and (p[0] + p[1]) % 2 == 0:
                body[p] = pat
    elif pattern == "blotch":
        blobs = [(ox + rng.uniform(0.15, 0.85) * L, cy + rng.uniform(-0.6, 0.4) * hh) for _ in range(4)]
        for p in keys:
            if any((p[0] - bx) ** 2 + (p[1] - by) ** 2 < 2.6 for bx, by in blobs):
                body[p] = pat
    elif pattern == "bands":
        for p in keys:
            if (p[0] + (p[1] // 2)) % 4 == 0:
                body[p] = pat
    elif pattern == "zebra":
        for p in keys:
            if ((p[0] * 2 + p[1]) // 3) % 2 == 0:
                body[p] = pat
    elif pattern == "raphael":
        for p in keys:
            if 0.28 < vmap[p] < 0.42 or 0.66 < vmap[p] < 0.78:
                body[p] = pat
    elif pattern == "royal":
        for p in keys:
            if p[1] % 2 == 0:
                body[p] = pat
    elif pattern == "redtail":
        for p in keys:
            body[p] = dark(sp["body"], 0.9) if vmap[p] < 0.55 else sp["belly"]
    elif pattern == "panda":
        pass  # handled after eye position is known
    elif pattern in ("moon", "galaxy"):
        for p in keys:
            if rng.random() < (0.07 if pattern == "moon" else 0.1):
                body[p] = pat
        if pattern == "galaxy":         # a faint purple-pink nebula swirl
            for p in keys:
                if body[p] != pat and (p[0] + p[1] * 2) % 7 < 2:
                    body[p] = lerp(body[p], (190, 90, 200), 0.45)
    elif pattern == "turkey":
        # dark feather stripes on the back, a pale chest and a red wattle by the head
        for p in keys:
            if vmap[p] < 0.6 and (p[0] + p[1]) % 3 == 0:
                body[p] = pat
            if tmap[p] > 0.86 and vmap[p] > 0.55:
                body[p] = (214, 44, 44)
            elif tmap[p] > 0.86 and vmap[p] < 0.3:
                body[p] = (70, 110, 150)                  # blue-grey head, like a real turkey
    elif pattern == "pumpkin":
        # pumpkin ribs, and a carved grin that glows from inside
        for p in keys:
            if p[0] % 3 == 0 and vmap[p] < 0.85:
                body[p] = dark(sp["body"], 0.82)
            if 0.55 < tmap[p] < 0.9 and 0.56 < vmap[p] < 0.72 and (p[0] % 2 == 0 or vmap[p] > 0.64):
                body[p] = (255, 214, 70)
    elif pattern == "candycane":         # peppermint stripes, wrapping round at a slant
        for p in keys:
            if ((p[0] + p[1]) // 2) % 3 == 0:
                body[p] = pat
    elif pattern == "twinkle":
        # a string of Christmas lights zigzagging along its side from tail to eye, with a bulb at every
        # corner (evenly spaced, alternating high and low), in a fixed colour order that swaps as it swims
        bulbs = ((255, 40, 40), (255, 255, 255), (255, 240, 30), (60, 170, 255), (255, 80, 235), (255, 150, 30))
        cols = {}
        for p in keys:
            cols.setdefault(p[0], []).append(p)
        eye_x = ox + int(L * 0.82)
        xs = [x for x in sorted(cols) if 0.04 <= tmap[cols[x][0]] and x <= eye_x - 2]

        def at(x, v):
            return min(cols[x], key=lambda q: abs(vmap[q] - v))

        corners = []
        for k, x in enumerate(xs[::2]):
            corners.append(at(x, 0.3 if k % 2 == 0 else 0.6))
        for a_, b_ in zip(corners, corners[1:]):           # the wire between corners
            for x in range(a_[0] + 1, b_[0]):
                f = (x - a_[0]) / (b_[0] - a_[0])
                y = round(a_[1] + (b_[1] - a_[1]) * f)
                if (x, y) in body:
                    body[(x, y)] = pat
        for k, q in enumerate(corners):                    # each bulb hangs off the wire: 2 pixels, lit tip
            col = bulbs[(k + frame * 3) % len(bulbs)]
            body[q] = col
            tip = (q[0], q[1] - 1 if k % 2 == 0 else q[1] + 1)
            if tip in body:
                body[tip] = light(col, 0.25)
    elif pattern == "firework":
        # three bursts spaced evenly from tail to head: a white middle and rays, which open up as it swims
        cols = ((255, 235, 50), (255, 70, 190), (60, 240, 255))
        for k, (tx, v) in enumerate(((0.14, 0.5), (0.4, 0.42), (0.66, 0.55))):
            c = min(keys, key=lambda q: abs(tmap[q] - tx) * L + abs(vmap[q] - v) * H)
            col = cols[k]
            far = (k + frame) % 2 == 0
            rays = ((1, 0), (-1, 0), (0, 1), (0, -1), (2, 0), (-2, 0), (0, 2), (0, -2)) if far else (
                (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1))
            for dx, dy in rays:
                q = (c[0] + dx, c[1] + dy)
                if q in body:
                    body[q] = light(col, 0.3) if abs(dx) + abs(dy) == 1 else col
            body[c] = pat
    elif pattern == "disco":             # mirror tiles, 2 pixels each, in every colour; they flash as it swims
        for p in keys:
            i, j = (p[0] - ox) // 2, p[1] // 2
            if (i * 2 + j + frame) % 5 == 0:
                body[p] = pat
            else:
                r, g_, b = colorsys.hsv_to_rgb(((i * 3 + j * 4 + frame * 2) % 12) / 12, 0.62, 1.0)
                body[p] = (int(r * 255), int(g_ * 255), int(b * 255))
    elif pattern == "rainbow":
        for p in keys:
            r, g_, b = colorsys.hsv_to_rgb((tmap[p] * 0.9 + vmap[p] * 0.15) % 1.0, 0.45 + 0.2 * (vmap[p] < 0.6), 1.0)
            body[p] = (int(r * 255), int(g_ * 255), int(b * 255))
    elif pattern == "sunset":            # one colour on top fading to another underneath, and a little sun
        sun = (ox + int(L * 0.35), int(cy - hh * 0.25))
        top, bottom = sp.get("grad", ((255, 190, 60), (255, 70, 150)))
        for p in keys:
            body[p] = lerp(top, bottom, min(1.0, vmap[p] * 1.15))
            if (p[0] - sun[0]) ** 2 + (p[1] - sun[1]) ** 2 < 2.2:
                body[p] = pat
    elif pattern == "opal":              # pearly, with flecks of every colour
        for p in keys:
            if rng.random() < 0.38:
                r, g_, b = colorsys.hsv_to_rgb(rng.random(), 0.45, 1.0)
                body[p] = lerp(body[p], (int(r * 255), int(g_ * 255), int(b * 255)), 0.7)
    elif pattern == "spectrum":          # the whole rainbow, melting smoothly from the tail to the head
        for p in keys:
            body[p] = spectrum_colour(tmap[p], 0.18 * (vmap[p] > 0.7))
    elif pattern == "prism":             # bold diagonal bands of every colour
        for p in keys:
            r, g_, b = colorsys.hsv_to_rgb(((p[0] + p[1]) // 2 % 12) / 12, 0.75, 1.0)
            body[p] = (int(r * 255), int(g_ * 255), int(b * 255))

    # ---- eye
    ex = ox + int(L * 0.82)
    ey = int(cy - hh * 0.25)
    if pattern == "panda":
        for p in keys:
            if (p[0] - ex) ** 2 + (p[1] - ey) ** 2 < 3.2 or (tmap[p] < 0.12 and vmap[p] < 0.6):
                body[p] = pat

    # ---- tail
    fin_col = pat if pattern == "redtail" else sp["fin"]
    up0, dn0 = _profile(shape, 0)
    stalk = max(1.0, up0 * hh)
    sgn = 1 if frame == 0 else -1
    for j in range(1, tw + 1):
        tt = j / tw
        x = ox - j
        if sp["tail"] == "round":
            spread = stalk + hh * 0.9 * math.sin(min(1, tt) * math.pi * 0.75)
        else:
            spread = stalk + tt * hh * 1.15
        shift = sgn * tt * 1.2
        for y in range(int(cy - spread - 2), int(cy + spread + 3)):
            yc = y + 0.5 - shift
            d = abs(yc - cy)
            if d > spread:
                continue
            if sp["tail"] == "fork" and tt > 0.45 and d < spread * (tt - 0.3) * 0.95:
                continue
            c = fin_col
            if pattern == "spectrum":
                c = spectrum_colour(-0.08 * tt, 0.1)
            if pattern == "raphael" and abs(d - spread * 0.5) < 0.6:
                c = pat
            fins[(x, y)] = c

    # ---- dorsal fin
    t0, t1, _ = dsh
    dcol = pat if pattern == "panda" else sp["fin"]
    for i in range(L):
        t = i / (L - 1)
        if t0 <= t <= t1:
            h = dh * (t - t0) / max(0.01, t1 - t0)
            if shape == "pleco":
                h = dh * (0.6 + 0.4 * (t - t0) / (t1 - t0))
            up, _ = _profile(shape, t)
            top = cy - up * hh
            for y in range(int(top - h), int(top) + 1):
                if (ox + i, y) not in body:
                    fins[(ox + i, y)] = spectrum_colour(t, 0.12) if pattern == "spectrum" else dcol
    # ---- pectoral / pelvic fin
    px = ox + int(L * 0.62)
    _, dn = _profile(shape, 0.62)
    py = int(cy + dn * hh)
    for k in range(2):
        q = (px - k - (frame if k else 0), py + (1 if k else 0))
        if q not in body:
            fins[q] = sp["fin"]

    # ---- assemble
    surf = pygame.Surface((W, SH), pygame.SRCALPHA)
    outline_c = {"moon": (210, 225, 255), "galaxy": (150, 120, 230), "rainbow": (120, 90, 170),
                 "prism": (90, 60, 140), "opal": (150, 150, 190), "sunset": (150, 50, 90),
                 "spectrum": (70, 40, 120), "candycane": (150, 30, 44), "twinkle": (20, 96, 48),
                 "firework": (34, 22, 120), "disco": (110, 70, 160)}.get(
        pattern, dark(sp["body"], 0.42))
    fin_out = dark(sp["fin"], 0.5)
    allpx = set(body) | set(fins)
    for (x, y) in allpx:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q = (x + dx, y + dy)
            if q not in allpx and 0 <= q[0] < W and 0 <= q[1] < SH:
                col = outline_c if (x, y) in body else fin_out
                a = 140 if pattern == "glass" else 255
                if pattern == "glass" or surf.get_at(q).a == 0:
                    surf.set_at(q, (*col, a))
    for p, c in fins.items():
        surf.set_at(p, (*c, int(alpha * 0.85) if pattern == "glass" else 230))
    for p, c in body.items():
        surf.set_at(p, (*c, alpha))
    if pattern == "glass":
        for i in range(int(L * 0.1), int(L * 0.8)):
            surf.set_at((ox + i, int(cy)), (*pat, 200))
        for p, t in tmap.items():
            if t > 0.8:
                surf.set_at(p, (210, 220, 230, 190))

    # eye
    eye = sp.get("eye", (16, 16, 22))
    surf.set_at((ex, ey), (*eye, 255))
    if L >= 15:
        surf.set_at((ex - 1, ey), (*eye, 255))
        surf.set_at((ex, ey - 1), (255, 255, 255, 255))
    elif H >= 6:
        surf.set_at((ex, ey - 1), (*light(body.get((ex, ey - 1), sp["body"]), 0.6), 255))

    # barbels
    bc = (*light(dark(sp["body"], 0.6), 0.25), 255)
    nx, ny = ox + L - 1, int(cy + hh * 0.3)
    wig = 0.5 if frame else 0
    for k in range(1, bl + 1):
        surf.set_at((nx + k, int(ny + k * 0.45 + wig * (k > bl // 2))), bc)
    for k in range(1, max(1, bl // 2) + 1):
        surf.set_at((nx + int(k * 0.5), ny + k), bc)
    if sp.get("bristles"):
        for k in range(3):
            surf.set_at((nx - k, int(cy - hh * 0.55) - (k % 2)), (*light(sp["body"], 0.5), 255))

    if pattern in ("golden", "moon", "galaxy", "rainbow", "prism", "opal", "spectrum"):
        sp_rng = random.Random(sp["id"] + str(frame))
        for _ in range(5 if pattern in ("prism", "spectrum") else 3):
            p = sp_rng.choice(keys)
            surf.set_at(p, (255, 255, 240, 255))
    return surf, (ox + L / 2, cy)


_cache = {}


def _rot(c):
    return (c[2], c[0], c[1])


SHINY_TINTS = [(255, 90, 200), (60, 220, 255), (150, 255, 90), (180, 110, 255), (255, 200, 40)]


def shiny_species(sp):
    """same fish, colours rotated round the colour wheel and washed with a bold tint
    (so even white or grey fish look clearly different)"""
    s = dict(sp)
    tint = SHINY_TINTS[sp["tier"] % len(SHINY_TINTS)]
    for k in ("body", "belly", "fin", "pat"):
        if k in s:
            s[k] = lerp(_rot(s[k]), tint, 0.45 if k != "pat" else 0.25)
    return s


def _nudge(col, tone, hue):
    """small per-fish colour shift: tone = lighter/darker steps, hue = tiny turn of the colour wheel"""
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in col))
    h = (h + 0.02 * hue) % 1.0
    v = max(0.0, min(1.0, v * (1 + 0.08 * tone)))
    s = max(0.0, min(1.0, s * (1 + 0.05 * tone)))
    return tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h, s, v))


def _vivid(col, sat=1.45, val=1.12):
    h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in col))
    s = min(1.0, max(s * sat, 0.35 if s > 0.05 else s))
    return tuple(int(x * 255) for x in colorsys.hsv_to_rgb(h, s, min(1.0, v * val)))


def morph_species(s, idx):
    """a rare colour morph (data.MORPHS, numbered from 1)"""
    if not idx or idx > len(MORPHS):
        return s
    m = MORPHS[idx - 1]
    s = dict(s)
    if m["kind"] == "vivid":              # its own colours, turned up, with a golden glow
        for k in ("body", "belly", "fin", "pat"):
            s[k] = _vivid(lerp(s[k], m["col"], 0.3), 1.6, 1.15)
    elif m["kind"] == "tint":
        for k in ("body", "belly", "fin"):
            s[k] = _vivid(lerp(s[k], m["col"], 0.55), 1.2, 1.05)
        s["pat"] = lerp(s["pat"], m["col"], 0.3)
    else:
        for k in ("body", "belly", "fin", "pat", "pattern"):
            if k in m:
                s[k] = m[k]
    return s


def look_species(sp, look):
    """apply a fish's personal look: (tone -2..2, hue -1..1, pattern seed 0..3, length -1..1, whiskers 0..3,
    colour morph 0..)"""
    tone, hue, pseed, dlen, whisk = look[:5]
    s = dict(sp)
    for k in ("body", "belly", "fin"):
        s[k] = _nudge(s[k], tone, hue)
    s = morph_species(s, look[5] if len(look) > 5 else 0)
    s["seed"] = f"{sp['id']}-{pseed}"
    L, H = s["size"]
    s["size"] = (max(6, L + dlen), H)
    s["barbel"] = s.get("barbel", 0) + whisk
    return s


ART = {}            # species id -> (palette, frames, anchor): hand-drawn pixel art


def _load_art():
    from .art_blue_channel import BLUE_CHANNEL_PALETTE, BLUE_CHANNEL_FRAMES
    # frames as drawn: 0 tail up, 1 tail down, 2 in between -> swim cycle up, middle, down, middle
    order = [BLUE_CHANNEL_FRAMES[i] for i in (0, 2, 1, 2)]
    ART["bluechannel"] = (BLUE_CHANNEL_PALETTE, order, (17, 10))


_load_art()


def _art_colour(sp_id, col, shiny, look):
    """recolour hand-drawn pixels the same way generated fish get their look / shiny colours"""
    if col == (0, 0, 0):
        return col
    if look:
        col = _nudge(col, look[0], look[1])
        if len(look) > 5 and 0 < look[5] <= len(MORPHS):
            m = MORPHS[look[5] - 1]
            col = _vivid(lerp(col, m["col"], 0.3 if m["kind"] == "vivid" else 0.55), 1.6 if m["kind"] == "vivid" else 1.2,
                         1.15 if m["kind"] == "vivid" else 1.05)
    if shiny:
        sp = SPECIES_BY_ID[sp_id]
        col = lerp(_rot(col), SHINY_TINTS[sp["tier"] % len(SHINY_TINTS)], 0.45)
    return col


def art_fish(sp_id, shiny, look):
    pal, frames, anchor = ART[sp_id]
    cols = {k: _art_colour(sp_id, c, shiny, look) for k, c in pal.items()}
    out = []
    for rows in frames:
        s = pygame.Surface((len(rows[0]), len(rows)), pygame.SRCALPHA)
        for y, row in enumerate(rows):
            for x, ch in enumerate(row):
                if ch != ".":
                    s.set_at((x, y), (*cols[ch], 255))
        out.append(s)
    return out, anchor


def fish_frames(sp_id, shiny=False, look=None):
    """dict: frames[(facing_right, inverted)] -> [surf0, surf1, ...] (2 for generated fish, 4 for drawn ones)"""
    key = (sp_id, bool(shiny), tuple(look) if look else None)
    if key not in _cache:
        if sp_id in ART:
            bs, (ax, ay) = art_fish(sp_id, shiny, look)
        else:
            sp = SPECIES_BY_ID[sp_id]
            if look:
                sp = look_species(sp, look)
            if shiny:
                sp = shiny_species(sp)
            (b0, (ax, ay)), (b1, _) = build_fish(sp, 0), build_fish(sp, 1)
            bs = (b0, b1)
        W, H = bs[0].get_size()
        out = {}
        for right in (True, False):
            for inv in (False, True):
                fr = [b if right else pygame.transform.flip(b, True, False) for b in bs]
                if inv:
                    fr = [pygame.transform.flip(b, False, True) for b in fr]
                out[(right, inv)] = fr
                _anchors[(key, right, inv)] = (ax if right else W - ax, H - ay if inv else ay)
        _cache[key] = out
    return _cache[key]


_anchors = {}


def fish_anchor(sp_id, right, inv, shiny=False, look=None):
    """pixel inside the sprite that sits at the fish's position (body center)"""
    fish_frames(sp_id, shiny, look)
    return _anchors[((sp_id, bool(shiny), tuple(look) if look else None), right, inv)]


def fish_icon(sp_id, scale=3, silhouette=False, shiny=False, look=None):
    key = ("icon", sp_id, scale, silhouette, shiny, tuple(look) if look else None)
    if key not in _cache:
        s = fish_frames(sp_id, shiny, look)[(True, False)][0]
        if silhouette:
            s = s.copy()
            s.fill((20, 22, 34, 255), special_flags=pygame.BLEND_RGBA_MIN)
            s.fill((30, 34, 50, 0), special_flags=pygame.BLEND_RGBA_MAX)
        _cache[key] = pygame.transform.scale(s, (s.get_width() * scale, s.get_height() * scale))
    return _cache[key]


_tag_font = None


def name_tag(text):
    """tiny pixel-font name with a dark outline, at tank resolution"""
    global _tag_font
    key = ("tag", text)
    if key not in _cache:
        if _tag_font is None:
            from .pixfont import PixelFont
            _tag_font = PixelFont(1)
        fg = _tag_font.render(text, False, (255, 250, 230))
        bg = _tag_font.render(text, False, (20, 24, 40))
        w, h = fg.get_width() + 2, fg.get_height() + 2
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        for dx, dy in ((0, 1), (2, 1), (1, 0), (1, 2)):
            s.blit(bg, (dx, dy))
        s.blit(fg, (1, 1))
        _cache[key] = s
    return _cache[key]


# ---------------------------------------------------------------- toys
WOOD = (120, 86, 52)
WOOD_D = (70, 48, 30)
STONE = (130, 132, 140)


def draw_toy(surf, tid, cx, by, t=0.0, extra=0.0):
    """draw toy `tid` centered on cx with its base on row `by` (low-res coords)."""
    cx, by = int(cx), int(by)
    D = pygame.draw
    if tid == "ball":
        D.circle(surf, (240, 140, 50), (cx, by - 3), 3)
        D.circle(surf, (255, 200, 140), (cx - 1, by - 4), 1)
    elif tid == "airstone":
        D.rect(surf, (90, 92, 100), (cx - 3, by - 3, 7, 3))
        D.rect(surf, STONE, (cx - 2, by - 3, 5, 1))
    elif tid == "cave":
        old = surf.get_clip()
        surf.set_clip(pygame.Rect(0, 0, surf.get_width(), by + 1).clip(old))
        D.ellipse(surf, WOOD, (cx - 10, by - 12, 20, 26))
        D.ellipse(surf, (34, 26, 22), (cx - 5, by - 7, 10, 16))
        surf.set_clip(old)
        D.line(surf, WOOD_D, (cx - 8, by - 6), (cx - 6, by - 10))
        D.line(surf, light(WOOD, .3), (cx + 6, by - 9), (cx + 8, by - 5))
    elif tid == "sunflower":
        sway = math.sin(t * 1.3) * 1.2
        top = (cx + int(sway), by - 18)
        D.line(surf, (60, 140, 60), (cx, by), top)
        D.ellipse(surf, (70, 160, 70), (cx - 5, by - 9, 5, 3))
        D.ellipse(surf, (70, 160, 70), (cx + 1, by - 12, 5, 3))
        for k in range(8):
            a = k * math.pi / 4 + t * 0.2
            D.circle(surf, (250, 205, 50), (int(top[0] + math.cos(a) * 3.5), int(top[1] + math.sin(a) * 3.5)), 2)
        D.circle(surf, (110, 70, 30), top, 3)
        surf.set_at((top[0] - 1, top[1] - 1), (70, 40, 20))
        surf.set_at((top[0] + 1, top[1]), (70, 40, 20))
    elif tid == "marimo":
        D.circle(surf, (50, 120, 50), (cx, by - 4), 4)
        r = random.Random(int(extra * 3))
        for _ in range(6):
            surf.set_at((cx + r.randint(-3, 3), by - 4 + r.randint(-3, 2)), (90, 170, 80))
    elif tid == "chest":
        D.rect(surf, WOOD, (cx - 6, by - 6, 12, 6))
        D.rect(surf, (220, 180, 60), (cx - 6, by - 6, 12, 1))
        D.rect(surf, (220, 180, 60), (cx - 1, by - 5, 2, 2))
        if extra > 0:  # open
            D.rect(surf, (255, 240, 150), (cx - 5, by - 8, 10, 2))
            D.rect(surf, WOOD_D, (cx - 6, by - 12, 12, 4))
        else:
            D.rect(surf, WOOD_D, (cx - 6, by - 9, 12, 3))
    elif tid == "hammock":
        D.line(surf, WOOD_D, (cx - 7, by), (cx - 7, by - 16))
        D.line(surf, WOOD_D, (cx + 7, by), (cx + 7, by - 16))
        sag = int(math.sin(t * 0.8) * 1)
        D.ellipse(surf, (80, 170, 80), (cx - 7, by - 15 + sag, 14, 4))
        D.line(surf, (50, 120, 50), (cx - 6, by - 13 + sag), (cx + 6, by - 13 + sag))
    elif tid == "castle":
        g, gd = (150, 150, 160), (110, 110, 122)
        D.rect(surf, g, (cx - 7, by - 10, 14, 10))
        D.rect(surf, gd, (cx - 10, by - 16, 5, 16))
        D.rect(surf, gd, (cx + 5, by - 16, 5, 16))
        for k in (-10, -8, 5, 7, 9):
            if k in (-10, -8, 5, 7):
                D.rect(surf, gd, (cx + k, by - 18, 1, 2))
        D.ellipse(surf, (40, 34, 44), (cx - 2, by - 6, 5, 8))
        D.line(surf, (60, 60, 60), (cx + 7, by - 16), (cx + 7, by - 22))
        D.rect(surf, (220, 60, 60), (cx + 8, by - 22, 3 + int(math.sin(t * 3) > 0), 2))
    elif tid == "clam":
        D.ellipse(surf, (225, 190, 200), (cx - 6, by - 4, 12, 5))
        open_ = 3 + int(extra * 2)
        D.ellipse(surf, (240, 205, 215), (cx - 6, by - 4 - open_, 12, 4))
        D.circle(surf, (250, 250, 255), (cx, by - 4), 2)
    elif tid == "ship":
        pts = [(cx - 14, by - 6), (cx + 12, by - 9), (cx + 10, by), (cx - 12, by)]
        D.polygon(surf, WOOD_D, pts)
        D.line(surf, WOOD, (cx - 13, by - 6), (cx + 11, by - 9))
        D.line(surf, WOOD_D, (cx - 2, by - 7), (cx, by - 24))
        D.polygon(surf, (200, 195, 175), [(cx - 1, by - 22), (cx + 7, by - 19), (cx, by - 13)])
        for k in range(3):
            surf.set_at((cx - 8 + k * 6, by - 4), (30, 24, 20))
    elif tid == "coral":
        glow = 0.5 + 0.5 * math.sin(t * 1.5)
        c = lerp((230, 90, 140), (255, 170, 210), glow)
        for dx, h, lean in ((-4, 12, -2), (0, 16, 1), (4, 10, 2), (2, 8, -1)):
            D.line(surf, c, (cx + dx, by), (cx + dx + lean, by - h))
            D.line(surf, c, (cx + dx + lean // 2, by - h // 2), (cx + dx + lean * 2, by - h // 2 - 4))
    elif tid == "diver":
        D.line(surf, (60, 60, 60), (cx - 1, by - 13), (cx - 5, by - 24))
        D.rect(surf, (230, 190, 40), (cx - 3, by - 8, 6, 7))
        D.rect(surf, (200, 160, 30), (cx - 3, by - 2, 2, 2))
        D.rect(surf, (200, 160, 30), (cx + 1, by - 2, 2, 2))
        D.circle(surf, (170, 140, 80), (cx, by - 11), 4)
        D.circle(surf, (120, 200, 230), (cx + 1, by - 11), 2)

    elif tid == "apple":
        D.circle(surf, (200, 30, 40), (cx, by - 4), 4)
        D.circle(surf, (230, 60, 60), (cx - 1, by - 5), 2)
        surf.set_at((cx - 2, by - 6), (255, 200, 200))
        D.line(surf, (90, 60, 30), (cx, by - 8), (cx + 1, by - 10))
        D.ellipse(surf, (70, 160, 60), (cx + 1, by - 11, 4, 2))
    elif tid == "lilypad":
        for k, dx in enumerate((-6, 3)):
            D.ellipse(surf, (60, 150, 60), (cx + dx - 4, by - 2, 9, 3))
            surf.set_at((cx + dx, by - 1), (40, 110, 40))
        D.circle(surf, (255, 190, 220), (cx - 5, by - 3), 1)
        surf.set_at((cx - 5, by - 3), (255, 240, 120))
    elif tid == "waterfall":
        D.polygon(surf, (110, 110, 120), [(cx - 7, by), (cx - 4, by - 9), (cx + 3, by - 11), (cx + 7, by)])
        D.line(surf, (150, 150, 160), (cx - 4, by - 9), (cx + 3, by - 11))
        top = max(4, by - 49)
        for y in range(top, by - 10):
            k = (y - int(t * 20)) % 4
            surf.set_at((cx - 1, y), (200, 235, 250) if k == 0 else (150, 205, 235))
            surf.set_at((cx, y), (230, 248, 255) if k == 2 else (170, 215, 240))
            surf.set_at((cx + 1, y), (150, 205, 235))
        for k in range(3):
            a = t * 6 + k * 2.1
            surf.set_at((cx + int(math.cos(a) * 3), by - 11 - int(abs(math.sin(a)) * 2)), (230, 248, 255))
    elif tid == "volcano":
        D.polygon(surf, (90, 70, 60), [(cx - 9, by), (cx - 2, by - 10), (cx + 2, by - 10), (cx + 9, by)])
        D.line(surf, (130, 100, 80), (cx - 2, by - 10), (cx - 7, by - 1))
        glow = int(120 + 100 * max(0, math.sin(t * 2)))
        D.line(surf, (glow, 80, 40), (cx - 1, by - 10), (cx + 1, by - 10))
    elif tid == "log":
        D.rect(surf, (110, 80, 50), (cx - 12, by - 7, 24, 7))
        D.line(surf, (80, 120, 50), (cx - 12, by - 7), (cx + 11, by - 7))
        D.line(surf, (140, 105, 70), (cx - 10, by - 4), (cx + 8, by - 4))
        D.ellipse(surf, (150, 115, 75), (cx + 9, by - 7, 5, 7))
        D.ellipse(surf, (40, 30, 24), (cx + 10, by - 6, 3, 5))
        for k in range(4):
            surf.set_at((cx - 9 + k * 5, by - 8), (90, 150, 60))
    elif tid == "statue":
        D.rect(surf, (120, 120, 130), (cx - 6, by - 5, 12, 5))
        D.rect(surf, (150, 150, 160), (cx - 6, by - 5, 12, 1))
        gold = (220, 180, 70)
        D.ellipse(surf, gold, (cx - 6, by - 11, 11, 5))
        D.polygon(surf, gold, [(cx - 6, by - 9), (cx - 9, by - 12), (cx - 9, by - 6)])
        D.line(surf, gold, (cx - 1, by - 11), (cx + 1, by - 14))
        surf.set_at((cx + 3, by - 10), (40, 30, 20))
        D.line(surf, gold, (cx + 5, by - 8), (cx + 8, by - 7))
    elif tid == "geyser":
        D.ellipse(surf, (100, 96, 90), (cx - 8, by - 5, 16, 8))
        D.ellipse(surf, (60, 56, 52), (cx - 2, by - 5, 4, 2))
        for k in range(4):
            yy = by - 6 - ((t * 25 + k * 5) % 20)
            surf.set_at((cx + int(math.sin(t * 3 + k) * 1.5), int(yy)), (220, 240, 255))
    elif tid == "duck":
        bob = int(math.sin(t * 2) > 0.3)
        D.ellipse(surf, (250, 210, 40), (cx - 5, by - 4 + bob, 10, 5))
        D.circle(surf, (250, 210, 40), (cx + 3, by - 6 + bob), 3)
        surf.set_at((cx + 4, by - 7 + bob), (20, 20, 20))
        D.line(surf, (240, 120, 30), (cx + 6, by - 6 + bob), (cx + 7, by - 6 + bob))
        D.line(surf, (220, 180, 30), (cx - 3, by - 3 + bob), (cx, by - 3 + bob))
    elif tid == "shells":
        for dx, col in ((-5, (250, 200, 210)), (0, (250, 240, 225)), (5, (240, 170, 140))):
            D.ellipse(surf, col, (cx + dx - 3, by - 4, 6, 4))
            D.line(surf, dark(col, 0.75), (cx + dx, by - 4), (cx + dx, by - 1))
            surf.set_at((cx + dx - 2, by - 2), dark(col, 0.75))
            surf.set_at((cx + dx + 2, by - 2), dark(col, 0.75))
    elif tid == "bamboo":
        for dx, h in ((-3, 20), (1, 26), (4, 16)):
            sway = int(math.sin(t * 0.8 + dx) * (1 if h > 18 else 0))
            D.line(surf, (110, 170, 70), (cx + dx, by), (cx + dx + sway, by - h))
            for yy in range(by - 5, by - h, -5):
                surf.set_at((cx + dx, yy), (70, 120, 50))
            D.line(surf, (90, 160, 60), (cx + dx + sway, by - h + 2), (cx + dx + sway + 3, by - h))
    elif tid == "bottle":
        D.polygon(surf, (150, 210, 180), [(cx - 7, by - 1), (cx + 3, by - 5), (cx + 5, by - 1), (cx - 5, by + 1)])
        D.line(surf, (130, 190, 160), (cx + 3, by - 4), (cx + 7, by - 6))
        surf.set_at((cx + 8, by - 6), (150, 100, 60))
        D.line(surf, (240, 230, 200), (cx - 4, by - 1), (cx + 1, by - 3))
        surf.set_at((cx - 5, by - 2), (220, 240, 235))
    elif tid == "desk":
        wood, dk = (170, 120, 70), (110, 75, 45)
        D.rect(surf, wood, (cx - 7, by - 9, 12, 2))
        D.line(surf, dk, (cx - 6, by - 7), (cx - 6, by))
        D.line(surf, dk, (cx + 3, by - 7), (cx + 3, by))
        D.rect(surf, dk, (cx - 6, by - 7, 10, 2))
        D.circle(surf, (200, 30, 40), (cx + 1, by - 11), 1)
        surf.set_at((cx + 1, by - 13), (70, 160, 60))
        surf.set_at((cx - 4, by - 10), (250, 250, 240))
        surf.set_at((cx - 3, by - 10), (250, 250, 240))
        D.rect(surf, (90, 110, 160), (cx + 6, by - 6, 4, 2))
        D.line(surf, (60, 70, 110), (cx + 9, by - 10), (cx + 9, by))
        D.line(surf, (60, 70, 110), (cx + 6, by - 4), (cx + 6, by))
    elif tid == "snail":
        D.circle(surf, (210, 150, 100), (cx, by - 7), 7)
        D.circle(surf, (180, 120, 80), (cx, by - 7), 4)
        D.circle(surf, (210, 150, 100), (cx + 1, by - 7), 2)
        D.rect(surf, (90, 60, 40), (cx - 6, by - 4, 3, 4))
        surf.set_at((cx + 4, by - 10), (255, 240, 150))
        surf.set_at((cx + 5, by - 10), (255, 240, 150))
    elif tid == "crystal":
        hue = t * 0.6
        for k, (dx, h) in enumerate(((-3, 8), (0, 13), (3, 9), (5, 5))):
            a = hue + k * 0.8
            col = (int(170 + 80 * math.sin(a)), int(170 + 80 * math.sin(a + 2.1)), int(170 + 80 * math.sin(a + 4.2)))
            D.polygon(surf, col, [(cx + dx - 1, by), (cx + dx, by - h), (cx + dx + 2, by - h + 2), (cx + dx + 2, by)])
            surf.set_at((cx + dx, by - h + 2), (255, 255, 255))
    elif tid == "lighthouse":
        for k in range(5):
            D.rect(surf, (220, 50, 50) if k % 2 == 0 else (245, 245, 245), (cx - 3 + k // 3, by - 4 - k * 4, 6 - (k // 3) * 2, 4))
        D.rect(surf, (60, 60, 70), (cx - 2, by - 24, 4, 3))
        on = int(t * 1.5) % 2
        D.rect(surf, (255, 240, 140) if on else (180, 160, 90), (cx - 1, by - 23, 2, 1))
        if on:
            for k in range(2, 8):
                surf.set_at((cx + 1 + k, by - 23 - k // 3), (255, 245, 180))
        D.polygon(surf, (180, 40, 40), [(cx - 3, by - 24), (cx, by - 27), (cx + 3, by - 24)])
    elif tid == "fossil":
        bone = (235, 230, 210)
        D.line(surf, bone, (cx - 9, by - 2), (cx + 6, by - 2))
        for k in range(-7, 6, 3):
            D.line(surf, bone, (cx + k, by - 5), (cx + k, by))
        D.circle(surf, bone, (cx + 8, by - 3), 3)
        surf.set_at((cx + 9, by - 4), (60, 50, 40))
        D.polygon(surf, bone, [(cx - 9, by - 2), (cx - 13, by - 6), (cx - 13, by + 1)])
    elif tid == "conch":
        D.polygon(surf, (250, 190, 170), [(cx - 9, by), (cx + 6, by - 9), (cx + 9, by - 3), (cx + 2, by)])
        D.line(surf, (220, 140, 120), (cx - 6, by - 1), (cx + 6, by - 7))
        D.line(surf, (255, 225, 210), (cx + 3, by - 6), (cx + 8, by - 3))
        surf.set_at((cx + 7, by - 8), (200, 120, 110))
    elif tid == "piano":
        D.rect(surf, (36, 26, 26), (cx - 9, by - 12, 18, 9))
        D.rect(surf, (240, 240, 235), (cx - 9, by - 5, 18, 3))
        for x in range(cx - 8, cx + 9, 3):
            surf.set_at((x, by - 5), (30, 30, 30))
        D.line(surf, (36, 26, 26), (cx - 8, by - 2), (cx - 8, by))
        D.line(surf, (36, 26, 26), (cx + 8, by - 2), (cx + 8, by))
        if int(t * 2) % 2:
            surf.set_at((cx + 4, by - 15), (255, 240, 150))
    elif tid == "carousel":
        ang = t * 1.5
        D.polygon(surf, (220, 70, 90), [(cx - 9, by - 15), (cx, by - 20), (cx + 9, by - 15)])
        D.line(surf, (230, 200, 90), (cx, by - 15), (cx, by - 1))
        D.rect(surf, (230, 200, 90), (cx - 8, by - 2, 16, 2))
        for k in range(3):
            a = ang + k * 2.09
            hx = int(cx + math.cos(a) * 6)
            D.line(surf, (200, 200, 210), (hx, by - 15), (hx, by - 4))
            D.rect(surf, (130, 210, 220), (hx - 1, by - 7 + int(math.sin(a * 2)), 3, 3))
    elif tid == "rocket":
        D.rect(surf, (225, 225, 235), (cx - 3, by - 18, 7, 14))
        D.polygon(surf, (220, 60, 60), [(cx - 3, by - 18), (cx, by - 23), (cx + 3, by - 18)])
        D.polygon(surf, (220, 60, 60), [(cx - 3, by - 8), (cx - 6, by - 2), (cx - 3, by - 4)])
        D.polygon(surf, (220, 60, 60), [(cx + 3, by - 8), (cx + 6, by - 2), (cx + 3, by - 4)])
        D.circle(surf, (110, 190, 230), (cx, by - 13), 1)
        surf.set_at((cx, by - 2), (255, 190, 60) if int(t * 6) % 2 else (255, 120, 40))
    elif tid == "balloon":
        bob = int(math.sin(t * 1.2) * 1.5)
        D.circle(surf, (230, 90, 70), (cx, by - 19 + bob), 6)
        D.line(surf, (250, 210, 90), (cx - 5, by - 19 + bob), (cx + 5, by - 19 + bob))
        D.rect(surf, (140, 90, 50), (cx - 2, by - 9 + bob, 4, 3))
        D.line(surf, (200, 200, 200), (cx, by - 6 + bob), (cx, by))
    elif tid == "robot":
        step = int(t * 3) % 2
        D.rect(surf, (150, 160, 175), (cx - 4, by - 11, 9, 7))
        D.rect(surf, (180, 190, 205), (cx - 3, by - 15, 7, 4))
        surf.set_at((cx - 1, by - 14), (255, 80, 60))
        surf.set_at((cx + 1, by - 14), (255, 80, 60))
        D.line(surf, (120, 130, 145), (cx - 2, by - 4), (cx - 2, by - step))
        D.line(surf, (120, 130, 145), (cx + 2, by - 4), (cx + 2, by - 1 + step))
        surf.set_at((cx, by - 16), (250, 210, 90))
    elif tid == "saucer":
        bob = int(math.sin(t * 2) * 1.5)
        D.ellipse(surf, (150, 165, 180), (cx - 10, by - 7 + bob, 20, 5))
        D.circle(surf, (150, 230, 200), (cx, by - 8 + bob), 3)
        for k in range(4):
            surf.set_at((cx - 7 + k * 5, by - 4 + bob), (255, 230, 90) if (int(t * 4) + k) % 2 else (255, 110, 90))
    elif tid == "dino":
        g1 = (90, 170, 90)
        D.ellipse(surf, g1, (cx - 7, by - 8, 13, 7))
        D.rect(surf, g1, (cx + 3, by - 12, 3, 6))
        D.rect(surf, g1, (cx + 3, by - 13, 6, 3))
        surf.set_at((cx + 7, by - 12), (30, 30, 30))
        D.polygon(surf, g1, [(cx - 7, by - 5), (cx - 12, by - 2), (cx - 6, by - 3)])
        D.line(surf, g1, (cx - 4, by - 2), (cx - 4, by))
        D.line(surf, g1, (cx + 2, by - 2), (cx + 2, by))
        for k in range(3):
            surf.set_at((cx - 5 + k * 3, by - 9), (230, 120, 60))
    elif tid == "skycastle":
        D.ellipse(surf, (240, 245, 250), (cx - 9, by - 7, 18, 7))
        D.rect(surf, (200, 190, 230), (cx - 5, by - 16, 11, 10))
        D.rect(surf, (200, 190, 230), (cx - 8, by - 19, 3, 13))
        D.rect(surf, (200, 190, 230), (cx + 6, by - 19, 3, 13))
        D.polygon(surf, (130, 110, 220), [(cx - 9, by - 19), (cx - 7, by - 23), (cx - 5, by - 19)])
        D.polygon(surf, (130, 110, 220), [(cx + 5, by - 19), (cx + 7, by - 23), (cx + 9, by - 19)])
        D.rect(surf, (90, 80, 130), (cx - 1, by - 11, 3, 4))
    elif tid == "comet":
        D.rect(surf, (90, 100, 120), (cx - 6, by - 2, 13, 2))
        D.rect(surf, (170, 215, 240), (cx - 6, by - 14, 13, 12), 1)
        cxx = int(cx + math.sin(t * 2) * 3)
        D.circle(surf, (255, 240, 180), (cxx, by - 8), 2)
        for k in range(1, 4):
            surf.set_at((cxx - k * 2 if math.cos(t * 2) > 0 else cxx + k * 2, by - 8), (255, 170, 80))
    elif tid == "minisun":
        r = 5 + int(math.sin(t * 3) * 0.6 + 0.5)
        D.circle(surf, (255, 170, 50), (cx, by - 8), r + 1)
        D.circle(surf, (255, 225, 110), (cx, by - 8), r - 1)
        for k in range(8):
            a = t * 0.8 + k * 0.785
            surf.set_at((int(cx + math.cos(a) * (r + 3)), int(by - 8 + math.sin(a) * (r + 3))), (255, 200, 80))
    elif tid == "pocketvoid":
        for k in range(10):
            a = t * 1.8 + k * 0.63
            rr = 4 + (k % 3) * 2
            surf.set_at((int(cx + math.cos(a) * rr), int(by - 8 + math.sin(a) * rr * 0.6)), (200, 130, 255))
        D.circle(surf, (8, 6, 14), (cx, by - 8), 3)
    elif tid == "infinitefount":
        D.rect(surf, (210, 200, 180), (cx - 7, by - 3, 15, 3))
        D.rect(surf, (210, 200, 180), (cx - 1, by - 14, 3, 11))
        for k in range(6):
            ph = (t * 1.2 + k / 6) % 1
            a = (-1 if k % 2 else 1) * ph * 7
            surf.set_at((int(cx + a), int(by - 14 - math.sin(ph * 3.14) * 6 + ph * 10)),
                        tuple(int(127 + 120 * math.sin(k + i * 2.1)) for i in range(3)))
    elif tid == "cornucopia":
        D.polygon(surf, (190, 140, 70), [(cx - 9, by - 1), (cx + 2, by - 9), (cx + 3, by)])
        D.line(surf, (150, 105, 50), (cx - 5, by - 2), (cx + 1, by - 7))
        D.circle(surf, (220, 60, 50), (cx + 5, by - 3), 2)
        D.circle(surf, (240, 150, 50), (cx + 7, by - 6), 2)
        D.rect(surf, (240, 210, 70), (cx + 3, by - 8, 2, 3))
        surf.set_at((cx + 9, by - 2), (110, 60, 150))
        surf.set_at((cx + 8, by - 1), (110, 60, 150))
    elif tid == "haybale":
        D.rect(surf, (214, 180, 90), (cx - 6, by - 7, 13, 7))
        D.line(surf, (160, 125, 60), (cx - 3, by - 7), (cx - 3, by - 1))
        D.line(surf, (160, 125, 60), (cx + 3, by - 7), (cx + 3, by - 1))
        D.line(surf, (240, 212, 136), (cx - 6, by - 7), (cx + 6, by - 7))
        surf.set_at((cx + 7, by - 8), (214, 180, 90))
    elif tid == "windupturkey":
        nod = int(t * 4) % 2
        for k, col in enumerate(((200, 70, 40), (235, 150, 40), (240, 200, 70))):
            D.circle(surf, col, (cx - 3, by - 7), 6 - k * 2)
        D.ellipse(surf, (120, 76, 40), (cx - 4, by - 7, 9, 7))
        D.rect(surf, (120, 76, 40), (cx + 3, by - 10 + nod, 2, 5))
        surf.set_at((cx + 5, by - 10 + nod), (240, 180, 60))
        surf.set_at((cx + 4, by - 8 + nod), (214, 44, 44))
        D.line(surf, (230, 170, 60), (cx - 1, by - 1), (cx - 1, by))
        D.line(surf, (230, 170, 60), (cx + 2, by - 1), (cx + 2, by))
    elif tid == "leafpile":
        pygame_rng = random.Random(5)
        for k in range(26):
            dx = pygame_rng.randint(-8, 8)
            h = pygame_rng.randint(0, max(0, 4 - abs(dx) // 2))
            surf.set_at((cx + dx, by - h), pygame_rng.choice(((214, 110, 40), (190, 70, 40), (230, 170, 60), (150, 80, 40))))
    elif tid == "jackolantern":
        D.ellipse(surf, (226, 116, 24), (cx - 7, by - 10, 14, 10))
        D.line(surf, (196, 96, 20), (cx - 2, by - 9), (cx - 2, by - 2))
        D.line(surf, (196, 96, 20), (cx + 2, by - 9), (cx + 2, by - 2))
        D.rect(surf, (70, 120, 40), (cx - 1, by - 13, 2, 3))
        glow = lerp((255, 180, 40), (255, 245, 150), 0.5 + 0.5 * math.sin(t * 7))
        for p in ((cx - 4, by - 7), (cx - 3, by - 7), (cx + 3, by - 7), (cx + 4, by - 7), (cx - 4, by - 6), (cx + 3, by - 6)):
            surf.set_at(p, glow)
        for x in range(cx - 4, cx + 5):
            surf.set_at((x, by - 4 + (1 if x % 2 else 0)), glow)
    elif tid == "cauldron":
        D.ellipse(surf, (40, 40, 48), (cx - 8, by - 9, 16, 9))
        D.rect(surf, (40, 40, 48), (cx - 7, by - 10, 14, 3))
        D.line(surf, (70, 70, 80), (cx - 8, by - 10), (cx + 7, by - 10))
        brew = lerp((90, 210, 80), (150, 250, 110), 0.5 + 0.5 * math.sin(t * 5))
        D.line(surf, brew, (cx - 6, by - 9), (cx + 5, by - 9))
        surf.set_at((cx - 3 + int(t * 3) % 7, by - 10), (180, 255, 150))
        surf.set_at((cx - 6, by), (30, 30, 36))
        surf.set_at((cx + 5, by), (30, 30, 36))
    elif tid == "skeleton":
        bone, dk = (232, 228, 214), (170, 165, 150)
        D.line(surf, bone, (cx - 8, by - 4), (cx + 4, by - 4))
        for k in range(4):
            x = cx - 6 + k * 3
            D.line(surf, bone, (x, by - 7), (x, by - 1))
        D.polygon(surf, bone, [(cx + 4, by - 7), (cx + 9, by - 5), (cx + 4, by - 3)])
        surf.set_at((cx + 6, by - 5), (40, 30, 30))
        jaw = 1 if extra > 0 else 0
        D.line(surf, dk, (cx + 5, by - 2 + jaw), (cx + 9, by - 3 + jaw))
        D.polygon(surf, dk, [(cx - 8, by - 4), (cx - 11, by - 7), (cx - 11, by - 1)])
    elif tid == "candycorn":
        for i, (dx, h) in enumerate(((-6, 0), (-1, 1), (4, 0), (-3, 3), (2, 3))):
            x, y = cx + dx, by - h
            surf.set_at((x, y - 3), (255, 250, 235))
            D.line(surf, (255, 170, 30), (x - 1, y - 2), (x + 1, y - 2))
            D.line(surf, (255, 215, 60), (x - 1, y - 1), (x + 1, y - 1))
            D.line(surf, (255, 215, 60), (x - 1, y), (x + 1, y))
    elif tid == "xmastree":
        green, dk = (40, 140, 70), (26, 100, 52)
        D.rect(surf, (110, 70, 40), (cx - 1, by - 3, 3, 3))
        for k in range(16):
            half = 1 + (k * 7) // 16
            D.line(surf, green if k % 4 else dk, (cx - half, by - 19 + k), (cx + half, by - 19 + k))
        cols = ((255, 60, 60), (80, 160, 255), (255, 220, 60), (255, 120, 225), (90, 240, 110))
        for i, (dx, dy) in enumerate(((-1, -15), (2, -13), (-3, -11), (1, -9), (4, -7), (-4, -6), (-1, -5), (3, -4),
                                      (-6, -4), (6, -4))):
            col = cols[(i + int(t * 2)) % len(cols)]
            surf.set_at((cx + dx, by + dy), col if (i + int(t * 4)) % 3 else light(col, 0.5))
        star = lerp((255, 220, 60), (255, 255, 200), 0.5 + 0.5 * math.sin(t * 5))
        for dx, dy in ((0, -21), (-1, -20), (0, -20), (1, -20), (0, -19)):
            surf.set_at((cx + dx, by + dy), star)
        for px, col in ((-6, (220, 40, 60)), (5, (60, 120, 230))):              # presents underneath
            D.rect(surf, col, (cx + px - 2, by - 3, 4, 3))
            D.line(surf, (255, 230, 120), (cx + px, by - 3), (cx + px, by - 1))
    elif tid == "gingerhouse":
        ginger, icing = (170, 104, 52), (250, 250, 255)
        D.rect(surf, ginger, (cx - 7, by - 8, 14, 8))
        D.polygon(surf, (150, 88, 44), [(cx - 9, by - 8), (cx, by - 15), (cx + 9, by - 8)])
        D.line(surf, icing, (cx - 9, by - 8), (cx, by - 15))
        D.line(surf, icing, (cx, by - 15), (cx + 9, by - 8))
        for x in range(cx - 6, cx + 7, 2):
            surf.set_at((x, by - 7), icing)
        D.rect(surf, (110, 60, 30), (cx - 1, by - 4, 3, 4))
        D.rect(surf, (255, 220, 120), (cx - 5, by - 5, 2, 2))
        D.rect(surf, (255, 220, 120), (cx + 4, by - 5, 2, 2))
        for i, x in enumerate((cx - 6, cx - 3, cx + 3, cx + 6)):
            surf.set_at((x, by - 1), ((230, 50, 70), (80, 200, 90), (255, 210, 60), (120, 140, 255))[i])
    elif tid == "snowman":
        snow = (248, 250, 255)
        D.circle(surf, snow, (cx, by - 4), 4)
        D.circle(surf, snow, (cx, by - 10), 3)
        D.circle(surf, (210, 222, 240), (cx, by - 4), 4, 1)
        surf.set_at((cx - 1, by - 11), (20, 20, 30))
        surf.set_at((cx + 1, by - 11), (20, 20, 30))
        surf.set_at((cx + 1, by - 10), (250, 140, 40))
        surf.set_at((cx + 2, by - 10), (250, 140, 40))
        D.line(surf, (220, 40, 50), (cx - 3, by - 8), (cx + 3, by - 8))
        surf.set_at((cx - 2, by - 7), (220, 40, 50))
        D.rect(surf, (30, 30, 40), (cx - 2, by - 15, 5, 2))
        D.line(surf, (30, 30, 40), (cx - 3, by - 13), (cx + 3, by - 13))
        for y in (by - 5, by - 3):
            surf.set_at((cx, y), (40, 40, 50))
        wave = -2 if extra > 0 and int(t * 6) % 2 else 0                     # waves at passing fish
        D.line(surf, (120, 80, 50), (cx + 3, by - 7), (cx + 6, by - 9 + wave))
        D.line(surf, (120, 80, 50), (cx - 3, by - 7), (cx - 6, by - 9))
    elif tid == "partyclock":
        gold, dk = (255, 206, 70), (190, 136, 30)
        D.rect(surf, dk, (cx - 5, by - 2, 11, 2))
        D.rect(surf, gold, (cx - 3, by - 4, 7, 2))
        D.circle(surf, dk, (cx, by - 11), 8)
        D.circle(surf, gold, (cx, by - 11), 7)
        D.circle(surf, (255, 252, 240), (cx, by - 11), 6)
        for dx, dy in ((0, -5), (5, 0), (0, 5), (-5, 0)):
            surf.set_at((cx + dx, by - 11 + dy), (120, 90, 160))
        now = time.localtime()
        for turn, length, col in (((now.tm_hour % 12 + now.tm_min / 60) / 12, 3, (40, 30, 80)),
                                  (now.tm_min / 60, 5, (230, 50, 90))):
            a = turn * 2 * math.pi
            D.line(surf, col, (cx, by - 11), (cx + round(math.sin(a) * length), by - 11 - round(math.cos(a) * length)))
        surf.set_at((cx, by - 20), gold)
    elif tid == "discoball":
        D.line(surf, (150, 150, 170), (cx, by - 6), (cx, by - 1))
        D.rect(surf, (110, 110, 130), (cx - 4, by - 1, 9, 1))
        for dy in range(-6, 7):
            for dx in range(-6, 7):
                if dx * dx + dy * dy <= 40:
                    i, j = (dx + 12 + int(t * 3)) // 2, (dy + 12) // 2
                    if (i * 2 + j) % 5 == 0:
                        c = (255, 255, 255)
                    else:
                        r, g_, b = colorsys.hsv_to_rgb(((i * 3 + j * 4) % 12) / 12, 0.55, 1.0 if dx + dy < 4 else 0.75)
                        c = (int(r * 255), int(g_ * 255), int(b * 255))
                    surf.set_at((cx + dx, by - 12 + dy), c)
        for k in range(6):                                  # spots of light drifting around it
            a = t * 0.7 + k * 1.047
            r, g_, b = colorsys.hsv_to_rgb(k / 6, 0.7, 1.0)
            surf.set_at((cx + int(math.cos(a) * 11), by - 12 + int(math.sin(a) * 10)),
                        (int(r * 255), int(g_ * 255), int(b * 255)))
    elif tid == "sign2027":
        digits = {"2": ("###", "..#", "###", "#..", "###"), "0": ("###", "#.#", "#.#", "#.#", "###"),
                  "7": ("###", "..#", ".#.", ".#.", ".#.")}
        D.rect(surf, (60, 50, 90), (cx - 13, by - 14, 27, 11))
        D.rect(surf, (255, 206, 70), (cx - 13, by - 14, 27, 11), 1)
        D.line(surf, (110, 90, 60), (cx - 9, by - 3), (cx - 9, by - 1))
        D.line(surf, (110, 90, 60), (cx + 9, by - 3), (cx + 9, by - 1))
        cols = ((255, 90, 110), (255, 220, 60), (90, 240, 140), (100, 200, 255))
        for i, ch in enumerate("2027"):
            col = cols[(i + int(t * 1.5)) % 4]
            for ry, row in enumerate(digits[ch]):
                for rx, bit in enumerate(row):
                    if bit == "#":
                        surf.set_at((cx - 9 + i * 5 + rx, by - 11 + ry), col)
    elif tid == "popper":
        D.polygon(surf, (150, 70, 220), [(cx - 6, by - 1), (cx, by - 9), (cx + 5, by - 5)])
        D.line(surf, (255, 214, 70), (cx - 3, by - 5), (cx - 1, by - 2))
        D.line(surf, (255, 214, 70), (cx, by - 9), (cx + 5, by - 5))
        if extra > 0:
            D.circle(surf, (255, 255, 220), (cx + 4, by - 9), 2)
        for i, (dx, dy) in enumerate(((3, -9), (6, -8), (5, -11), (2, -11), (7, -11))):
            surf.set_at((cx + dx, by + dy), ((255, 80, 100), (90, 230, 255), (255, 220, 60), (110, 255, 140),
                                             (255, 130, 240))[i])
    elif tid == "toytrain":
        d = 1 if extra >= 0 else -1
        red, blk = (220, 50, 50), (40, 40, 50)
        D.rect(surf, red, (cx - 6, by - 6, 9, 4))
        D.rect(surf, (60, 120, 220), (cx - 6 if d > 0 else cx, by - 9, 4, 3))
        D.rect(surf, blk, (cx + 2 if d > 0 else cx - 5, by - 9, 2, 3))
        D.rect(surf, (90, 190, 90), (cx - 11 if d > 0 else cx + 4, by - 5, 5, 3))
        roll = int(t * 6) % 2
        for wx in (cx - 5, cx - 1, cx + 2, cx - 9 if d > 0 else cx + 6):
            surf.set_at((wx, by - 1), blk)
            surf.set_at((wx + roll, by - 2), (150, 150, 160))
        surf.set_at((cx + 4 if d > 0 else cx - 7, by - 4), (255, 230, 120))
    elif tid == "anchor":
        iron, dk = (110, 110, 120), (70, 70, 80)
        D.line(surf, iron, (cx, by - 14), (cx, by - 2))
        D.line(surf, iron, (cx - 3, by - 12), (cx + 3, by - 12))
        D.circle(surf, iron, (cx, by - 15), 2, 1)
        D.arc(surf, iron, (cx - 6, by - 7, 12, 8), 3.3, 6.1)
        D.line(surf, dk, (cx - 6, by - 4), (cx - 7, by - 6))
        D.line(surf, dk, (cx + 6, by - 4), (cx + 7, by - 6))
        for k in range(5):
            surf.set_at((cx + 2 + k * 2, by - 16 - k), (90, 80, 70) if k % 2 else (130, 110, 90))
        surf.set_at((cx - 1, by - 9), (160, 90, 60))
    elif tid == "sub":
        y_ = by - 6 + int(math.sin(t * 1.5) > 0.5)
        D.ellipse(surf, (240, 200, 40), (cx - 9, y_ - 3, 18, 7))
        D.rect(surf, (230, 180, 30), (cx - 2, y_ - 6, 5, 4))
        D.line(surf, (90, 90, 100), (cx + 1, y_ - 9), (cx + 1, y_ - 6))
        for k in (-4, 0, 4):
            surf.set_at((cx + k, y_), (120, 200, 240))
        D.line(surf, (200, 150, 30), (cx - 10, y_ - 2), (cx - 10, y_ + 2))
        if int(t * 2) % 2:
            surf.set_at((cx + 9, y_), (255, 250, 200))
    elif tid == "wheel":
        wood, dk = (150, 110, 70), (100, 70, 45)
        D.line(surf, dk, (cx - 7, by), (cx - 4, by - 8))
        D.line(surf, dk, (cx + 7, by), (cx + 4, by - 8))
        D.circle(surf, wood, (cx, by - 9), 7, 1)
        for k in range(6):
            a = t * 0.8 + k * math.pi / 3
            D.line(surf, wood, (cx, by - 9), (cx + int(math.cos(a) * 7), by - 9 + int(math.sin(a) * 7)))
        D.circle(surf, dk, (cx, by - 9), 1)
    elif tid == "mushrooms":
        glow = 0.5 + 0.5 * math.sin(t * 1.8)
        for dx, h, col in ((-5, 6, (120, 220, 255)), (1, 9, (180, 140, 255)), (6, 5, (120, 255, 190))):
            D.line(surf, (230, 230, 220), (cx + dx, by), (cx + dx, by - h))
            D.ellipse(surf, lerp(dark(col, 0.7), col, glow), (cx + dx - 3, by - h - 2, 7, 4))
            surf.set_at((cx + dx - 1, by - h - 1), (255, 255, 255))
    elif tid == "lavalamp":
        D.rect(surf, (150, 150, 160), (cx - 3, by - 3, 7, 3))
        D.polygon(surf, (90, 40, 110), [(cx - 2, by - 3), (cx - 3, by - 15), (cx + 3, by - 15), (cx + 2, by - 3)])
        D.rect(surf, (150, 150, 160), (cx - 2, by - 17, 5, 2))
        for k in range(3):
            yy = by - 5 - int((t * 3 + k * 4) % 10)
            D.circle(surf, (255, 120, 80), (cx + (k % 2) - (k == 2), yy), 1)
    elif tid == "pagoda":
        red, roof = (200, 60, 50), (60, 120, 90)
        D.rect(surf, red, (cx - 4, by - 7, 8, 7))
        D.rect(surf, (40, 30, 30), (cx - 1, by - 5, 3, 5))
        D.polygon(surf, roof, [(cx - 8, by - 7), (cx, by - 11), (cx + 8, by - 7)])
        D.rect(surf, red, (cx - 3, by - 14, 6, 3))
        D.polygon(surf, roof, [(cx - 6, by - 14), (cx, by - 18), (cx + 6, by - 14)])
        D.line(surf, (230, 190, 60), (cx, by - 18), (cx, by - 21))
    elif tid == "organ":
        for i, h in enumerate((8, 12, 16, 12, 8)):
            x = cx - 7 + i * 3
            D.rect(surf, (200, 180, 120), (x, by - h, 2, h))
            surf.set_at((x, by - h), (250, 240, 200))
            if int(t * 3 + i) % 4 == 0:
                surf.set_at((x, by - h - 2 - int(t * 5) % 3), (210, 240, 255))
        D.rect(surf, (120, 80, 50), (cx - 8, by - 3, 16, 3))
    elif tid == "icecave":
        D.polygon(surf, (170, 220, 245), [(cx - 12, by), (cx - 8, by - 11), (cx + 1, by - 14), (cx + 9, by - 10), (cx + 12, by)])
        D.ellipse(surf, (40, 70, 110), (cx - 5, by - 8, 10, 10))
        D.line(surf, (240, 250, 255), (cx - 8, by - 11), (cx + 1, by - 14))
        for k in (-7, -3, 4, 8):
            surf.set_at((cx + k, by - 10 + abs(k) // 3), (255, 255, 255))
    elif tid == "jellies":
        for dx, ph in ((-5, 0), (5, 2)):
            D.line(surf, (110, 90, 70), (cx + dx, by), (cx + dx, by - 14))
            glow = 0.5 + 0.5 * math.sin(t * 2 + ph)
            col = lerp((200, 120, 220), (255, 200, 250), glow)
            D.ellipse(surf, col, (cx + dx - 3, by - 19, 7, 5))
            for k in (-2, 0, 2):
                surf.set_at((cx + dx + k, by - 13 + int(math.sin(t * 3 + k) > 0)), col)
    elif tid == "throne":
        pearl, gold = (240, 235, 245), (230, 190, 70)
        D.rect(surf, gold, (cx - 6, by - 6, 12, 6))
        D.rect(surf, (170, 60, 90), (cx - 5, by - 5, 10, 2))
        D.rect(surf, gold, (cx - 6, by - 16, 12, 10))
        D.rect(surf, (170, 60, 90), (cx - 4, by - 14, 8, 7))
        for k in range(-6, 7, 3):
            D.circle(surf, pearl, (cx + k, by - 17), 1)
        surf.set_at((cx, by - 19), (255, 255, 255))
    elif tid == "crystalcave":
        D.polygon(surf, (90, 80, 110), [(cx - 12, by), (cx - 8, by - 12), (cx + 6, by - 14), (cx + 12, by)])
        D.ellipse(surf, (30, 24, 44), (cx - 5, by - 8, 10, 10))
        glow = 0.5 + 0.5 * math.sin(t * 2)
        for dx, h in ((-9, 6), (-6, 9), (7, 8), (10, 5)):
            col = lerp((170, 110, 240), (230, 190, 255), glow)
            D.polygon(surf, col, [(cx + dx - 1, by), (cx + dx, by - h), (cx + dx + 2, by)])
    elif tid == "hoard":
        gold, dk = (250, 200, 60), (200, 150, 30)
        D.ellipse(surf, dk, (cx - 11, by - 7, 22, 9))
        D.ellipse(surf, gold, (cx - 9, by - 9, 18, 7))
        for k in range(7):
            x = cx - 8 + (k * 5) % 16
            surf.set_at((x, by - 8 + k % 3), (255, 245, 170))
        if int(t * 3) % 2:
            surf.set_at((cx + 3, by - 10), (255, 255, 255))
        D.rect(surf, (230, 60, 80), (cx + 5, by - 6, 2, 2))
    elif tid == "trophy":
        gold, dk = (250, 205, 70), (190, 140, 30)
        D.rect(surf, (90, 70, 50), (cx - 5, by - 3, 10, 3))
        D.rect(surf, dk, (cx - 1, by - 7, 3, 4))
        D.polygon(surf, gold, [(cx - 5, by - 15), (cx + 5, by - 15), (cx + 3, by - 8), (cx - 3, by - 8)])
        D.line(surf, gold, (cx - 7, by - 14), (cx - 5, by - 11))
        D.line(surf, gold, (cx + 7, by - 14), (cx + 5, by - 11))
        D.line(surf, (110, 70, 20), (cx - 2, by - 12), (cx + 2, by - 12))
        surf.set_at((cx - 3, by - 14), (255, 250, 210))
    elif tid == "tower":
        stone, dk = (150, 170, 190), (110, 130, 150)
        D.rect(surf, dk, (cx - 4, by - 24, 8, 24))
        D.rect(surf, stone, (cx - 3, by - 24, 3, 24))
        for k in range(4):
            D.rect(surf, (40, 60, 80), (cx - 1, by - 20 + k * 5, 2, 2))
        D.polygon(surf, (90, 160, 200), [(cx - 6, by - 24), (cx, by - 30), (cx + 6, by - 24)])
    elif tid == "temple":
        stone, dk = (190, 180, 150), (140, 130, 105)
        D.rect(surf, dk, (cx - 12, by - 3, 24, 3))
        for dx in (-9, -4, 1, 6):
            D.rect(surf, stone, (cx + dx, by - 14, 3, 11))
        D.rect(surf, dk, (cx - 12, by - 16, 24, 2))
        D.polygon(surf, stone, [(cx - 12, by - 16), (cx, by - 22), (cx + 12, by - 16)])
        D.line(surf, (80, 140, 70), (cx - 9, by - 14), (cx - 8, by - 8))
    elif tid == "kraken":
        purple, light_ = (170, 80, 160), (220, 140, 210)
        for k in range(14):
            sway = math.sin(t * 1.5 + k * 0.35) * (k * 0.4)
            x = int(cx + sway)
            D.circle(surf, purple, (x, by - k * 2), max(1, 3 - k // 5))
            if k % 3 == 1:
                surf.set_at((x + 2, by - k * 2), light_)
    elif tid == "rainbowfall":
        D.polygon(surf, (120, 120, 130), [(cx - 8, by), (cx - 5, by - 9), (cx + 4, by - 10), (cx + 8, by)])
        top = max(4, by - 49)
        for y in range(top, by - 10):
            k = (y - int(t * 20)) % 6
            for i, dx in enumerate((-2, -1, 0, 1, 2)):
                r, g_, b = colorsys.hsv_to_rgb(((dx + 2) / 6 + k * 0.02) % 1, 0.55, 1.0)
                surf.set_at((cx + dx, y), (int(r * 255), int(g_ * 255), int(b * 255)))
    elif tid == "moonpool":
        glow = 0.5 + 0.5 * math.sin(t * 1.2)
        D.ellipse(surf, (110, 110, 130), (cx - 11, by - 4, 22, 6))
        D.ellipse(surf, lerp((90, 120, 200), (190, 210, 255), glow), (cx - 8, by - 3, 16, 3))
        D.circle(surf, (240, 240, 210), (cx + 2, by - 2), 1)
        for k in range(3):
            a = t * 2 + k * 2.1
            surf.set_at((cx + int(math.cos(a) * 9), by - 6 - int(abs(math.sin(a)) * 5)), (220, 230, 255))
    elif tid == "starcoral":
        for dx, h, lean in ((-4, 12, -2), (0, 17, 1), (4, 11, 2)):
            D.line(surf, (60, 50, 110), (cx + dx, by), (cx + dx + lean, by - h))
            tw = int(t * 4 + dx) % 3
            col = (255, 250, 200) if tw == 0 else (200, 190, 255)
            surf.set_at((cx + dx + lean, by - h), col)
            surf.set_at((cx + dx + lean - 1, by - h), col)
            surf.set_at((cx + dx + lean // 2, by - h // 2), (230, 220, 255))
    elif tid == "galaxyorb":
        D.rect(surf, (120, 100, 80), (cx - 4, by - 2, 8, 2))
        D.circle(surf, (40, 30, 80), (cx, by - 8), 6)
        for k in range(6):
            a = t * 1.5 + k * 1.05
            r = 1 + k % 4
            surf.set_at((cx + int(math.cos(a) * r), by - 8 + int(math.sin(a) * r * 0.7)),
                        (255, 240, 200) if k % 2 else (200, 120, 230))
        D.circle(surf, (180, 200, 255), (cx, by - 8), 6, 1)
        surf.set_at((cx - 3, by - 12), (255, 255, 255))
    elif tid == "fountain":
        stone, dk = (200, 200, 210), (150, 150, 165)
        D.rect(surf, dk, (cx - 9, by - 4, 18, 4))
        D.rect(surf, stone, (cx - 9, by - 4, 18, 1))
        D.rect(surf, dk, (cx - 1, by - 14, 3, 10))
        D.rect(surf, stone, (cx - 5, by - 15, 11, 2))
        D.rect(surf, dk, (cx, by - 19, 1, 4))
        for k in range(6):
            a = (t * 2 + k / 6) % 1
            for side in (-1, 1):
                x = cx + side * int(a * 7)
                y = by - 19 + int(a * a * 14) - int(math.sin(a * 3.14) * 3)
                surf.set_at((x, y), (200, 235, 255))


TOY_SIZE = {"piano": (20, 14), "carousel": (18, 20), "rocket": (12, 24), "balloon": (14, 26), "robot": (12, 16),
            "saucer": (22, 12), "dino": (20, 14), "skycastle": (20, 26), "comet": (14, 16), "minisun": (16, 16),
            "pocketvoid": (16, 16), "infinitefount": (18, 22), "cornucopia": (20, 12), "haybale": (14, 9),
            "windupturkey": (14, 14), "leafpile": (18, 7),
            "partyclock": (18, 22), "discoball": (24, 24), "sign2027": (28, 15), "popper": (16, 13),
            "xmastree": (16, 22), "gingerhouse": (20, 16), "snowman": (14, 16), "toytrain": (24, 10),
            "jackolantern": (16, 14), "cauldron": (18, 12), "skeleton": (24, 9), "candycorn": (14, 6),
            "ball": (8, 8), "airstone": (8, 5), "cave": (22, 14), "sunflower": (12, 24),
            "marimo": (10, 10), "chest": (14, 14), "hammock": (16, 18), "castle": (22, 24),
            "clam": (14, 10), "ship": (30, 26), "coral": (16, 20), "diver": (12, 26),
            "apple": (10, 12), "lilypad": (16, 6), "waterfall": (16, 50), "volcano": (20, 12),
            "log": (26, 10), "statue": (18, 16), "geyser": (18, 10), "fountain": (20, 22),
            "duck": (14, 10), "shells": (18, 6), "bamboo": (12, 28), "bottle": (18, 8), "desk": (20, 14),
            "snail": (16, 16), "crystal": (14, 15), "lighthouse": (16, 28), "fossil": (24, 8), "conch": (20, 12),
            "crystalcave": (26, 16), "hoard": (24, 12), "trophy": (16, 18), "tower": (14, 32), "temple": (26, 24),
            "kraken": (12, 30), "rainbowfall": (18, 50), "moonpool": (24, 12), "starcoral": (14, 20),
            "galaxyorb": (16, 16),
            "anchor": (18, 22), "sub": (22, 14), "wheel": (18, 18), "mushrooms": (16, 14), "lavalamp": (10, 20),
            "pagoda": (18, 24), "organ": (18, 20), "icecave": (26, 16), "jellies": (16, 22), "throne": (16, 22)}


def toy_icon(tid, scale=2):
    key = ("toy", tid, scale)
    if key not in _cache:
        w, h = TOY_SIZE[tid]
        s = pygame.Surface((w + 4, h + 4), pygame.SRCALPHA)
        draw_toy(s, tid, (w + 4) // 2, h + 2, 0.5)
        _cache[key] = pygame.transform.scale(s, ((w + 4) * scale, (h + 4) * scale))
    return _cache[key]


def food_icon(color, scale=3):
    key = ("food", color, scale)
    if key not in _cache:
        s = pygame.Surface((8, 8), pygame.SRCALPHA)
        pygame.draw.rect(s, dark(color, 0.6), (1, 2, 6, 5))
        pygame.draw.rect(s, color, (2, 2, 4, 4))
        s.set_at((3, 3), light(color, 0.6))
        s.set_at((1, 1), color)
        s.set_at((6, 1), color)
        _cache[key] = pygame.transform.scale(s, (8 * scale, 8 * scale))
    return _cache[key]


UPGRADE_GLYPH = {
    "tank": [" XXXXXX ", "X......X", "X..o...X", "X....o.X", "X......X", "X~~~~~~X", " XXXXXX "],
    "filter": [" XXXX ", "XoooX ", "XoooXX", "XoooX.", "XoooX ", " XXXX "],
    "hands": ["  X X ", " XXXXX", "XXXXXX", "XXXXXX", " XXXX ", "  XX  "],
    "magnet": ["XX  XX", "XX  XX", "XX  XX", "XX  XX", " XXXX ", "  XX  "],
    "bubbler": ["  o  o", " o  o ", "  oo  ", " o    ", "XXXXXX", "XXXXXX"],
    "heater": [" XX ", " XX ", " XX ", " XX ", "XXXX", "XooX", " XX "],
    "light": [" XXXX ", "XooooX", "XooooX", " XXXX ", " o  o ", "o    o"],
    "feeder": ["XXXXXX", "X.oo.X", "XXXXXX", "  XX  ", "  o   ", "   o  "],
    "care": [" XXXX ", "X o  X", "X o  X", "X ooox", "X    X", " XXXX "],
    "conditioner": ["  X   ", " XoX  ", " XoX  ", "XoooX ", "XoooX ", " XXX  "],
    "plants": ["  X  X", " XX XX", "X X X ", "  XX  ", "  X   ", " XXX  "],
    "pump": [" XXXX ", "XooooX", "Xo..oX", "Xo..oX", "XooooX", " X  X "],
    "jar": [" XXXX ", "X....X", "X....X", "XooooX", "XooooX", " XXXX "],
    "hatchery": ["      ", " oo o ", "oXXoXX", "oXXoXX", " oo o ", "XXXXXX"],
    "lucky": [" X X  ", "XoXoX ", " XXX  ", "XoXoX ", " X X X", "    X "],
    "autonest": [" o  o ", "oXX oX", "oXX oX", " o  o ", "XXXXXX", " X  X "],
    "abyss": ["XXXXXX", "X....X", "XoooXX", "X....X", "XoooXX", "XXXXXX"],
    "school": ["      ", " XX   ", "XoX XX", " XXXoX", "   XX ", "      "],
    "polish": ["  X   ", " XoX  ", "XoooX ", " XoX  ", "  X  X", "    XX"],
    "current": ["      ", "XX  XX", " XXXX ", "      ", "XX  XX", " XXXX "],
    "timecrystal": [" XXXX ", "  XX  ", " XooX ", " XooX ", "  XX  ", " XXXX "],
    "bait": ["   X  ", "   X  ", "   X  ", "X  X  ", "XooX  ", " XX   "],
    "infinity": ["      ", " X  X ", "XoXXoX", "XoXXoX", " X  X ", "      "],
    "rub": [" X X X", " X X X", "XXXXXX", "XXXXXX", "o XXX ", " o  o "],
    "ghostglow": [" XXXX ", "XXXXXX", "X.XX.X", "XXXXXX", "XXXXXX", "X X X "],
    "spooky": [" XXX  ", "XXXXX ", "X.X.X ", "XXXXX ", " X X o", "    oo"],
    "treats": ["  X   ", " XXX  ", "XoXoX ", "XXXXX ", "XoXoX ", " XXX  "],
    "harvestmoon": [" XXXX ", "XXooXX", "XooXXX", "XoXXXX", "XXXXXX", " XXXX "],
    "seconds": ["XXXXXX", "XooooX", " XooX ", " XXXX ", "  XX  ", " XXXX "],
    "gravy": ["   XX ", "XXXXoX", "XoooXX", "XoooX ", " XXX  ", "XXXXX "],
    "treelights": ["  X   ", " XoX  ", " XXX  ", "XoXXX ", "XXXoX ", "  X   "],
    "cocoa": [" o o  ", "  o   ", "XXXXX ", "XoooXX", "XoooX ", " XXX  "],
    "sparklers": ["o o o ", " oXo  ", "oXXXo ", " oXo  ", "o X o ", "  X   "],
    "confetti": [" XXXX ", "Xo  oX", "X oo X", "Xo o X", "X  o X", " XXXX "],
    "stockings": ["  XXX ", "  XoX ", "  XXX ", "  XXX ", "XXXXX ", "XXXX  "],
    "reefguard": ["  X   ", "X X X ", "XXXXX ", "XoXoX ", " XXX  ", "  X   "],
    "moonbubble": [" XXXX ", "Xo   X", "X o  X", "X    X", "X   oX", " XXXX "],
    "deepfeed": ["  oo  ", " o  o ", "  XX  ", " XooX ", " XooX ", "XXXXXX"],
    "starfilter": ["  X   ", "  X   ", "XXoXX ", " XXX  ", " X X  ", "X   X "],
    "voidpump": [" XXXX ", "X....X", "X.oo.X", "X.oo.X", "X....X", " XXXX "],
    "eternaltide": ["      ", " XX XX", "XoXXoX", "      ", " XX XX", "XoXXoX"],
}
UPGRADE_COL = {"tank": (120, 200, 255), "filter": (150, 160, 180), "hands": (250, 200, 170),
               "magnet": (230, 80, 80), "bubbler": (130, 210, 240), "heater": (240, 120, 60),
               "light": (250, 230, 120), "feeder": (180, 140, 90), "care": (190, 160, 240),
               "conditioner": (110, 200, 250), "plants": (90, 190, 90), "pump": (140, 170, 200),
               "jar": (255, 210, 80), "hatchery": (250, 230, 200), "lucky": (110, 210, 110),
               "abyss": (60, 90, 170), "school": (120, 200, 230), "polish": (240, 240, 255),
               "current": (90, 170, 230), "timecrystal": (200, 140, 255), "bait": (230, 120, 90),
               "infinity": (255, 180, 230), "autonest": (200, 170, 250),
               "rub": (255, 170, 210), "ghostglow": (170, 250, 190), "spooky": (235, 232, 240),
               "treats": (255, 160, 50), "harvestmoon": (246, 176, 86), "seconds": (226, 200, 150),
               "gravy": (170, 110, 60), "treelights": (90, 210, 110), "cocoa": (170, 110, 70),
               "sparklers": (255, 210, 70), "confetti": (255, 110, 210),
               "stockings": (230, 60, 70), "reefguard": (240, 130, 150), "moonbubble": (200, 215, 255),
               "deepfeed": (90, 190, 170), "starfilter": (255, 235, 130), "voidpump": (140, 90, 220),
               "eternaltide": (90, 210, 250)}


def upgrade_icon(uid, scale=4):
    key = ("up", uid, scale)
    if key not in _cache:
        g = UPGRADE_GLYPH[uid]
        w = max(len(r) for r in g)
        s = pygame.Surface((w, len(g)), pygame.SRCALPHA)
        c = UPGRADE_COL[uid]
        for y, row in enumerate(g):
            for x, ch in enumerate(row):
                if ch in "Xx":
                    s.set_at((x, y), (*c, 255))
                elif ch == "o":
                    s.set_at((x, y), (*light(c, 0.6), 255))
                elif ch in ".~":
                    s.set_at((x, y), (*dark(c, 0.5), 255))
        _cache[key] = pygame.transform.scale(s, (w * scale, len(g) * scale))
    return _cache[key]


def pearl_icon(scale=3):
    key = ("pearl", scale)
    if key not in _cache:
        s = pygame.Surface((7, 7), pygame.SRCALPHA)
        pygame.draw.circle(s, (230, 225, 240), (3, 3), 3)
        s.set_at((2, 2), (255, 255, 255))
        s.set_at((4, 5), (190, 180, 210))
        _cache[key] = pygame.transform.scale(s, (7 * scale, 7 * scale))
    return _cache[key]


SCALE_GLYPH = [
    "..XXXXX..",
    ".XooooOX.",
    "XohhoooOX",
    "XohoooooX",
    "XoooooooX",
    "XO.ooo.OX",
    ".XOo.oOX.",
    "..XOoOX..",
    "...XOX...",
    "....X....",
]


def scale_icon(scale=3):
    """the currency: a golden fish scale"""
    key = ("scale", scale)
    if key not in _cache:
        pal = {"X": (150, 90, 20), "o": (250, 200, 60), "O": (215, 150, 35), "h": (255, 248, 200),
               ".": (235, 175, 45)}
        w, h = len(SCALE_GLYPH[0]), len(SCALE_GLYPH)
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        for y, row in enumerate(SCALE_GLYPH):
            inside = [i for i, ch in enumerate(row) if ch == "X"]
            for x, ch in enumerate(row):
                if ch == "." and not (inside and inside[0] < x < inside[-1]):
                    continue
                s.set_at((x, y), (*pal[ch], 255))
        k = max(1, scale * 2 // 3)
        _cache[key] = pygame.transform.scale(s, (w * k, h * k))
    return _cache[key]


def bubble_icon(scale=3):
    key = ("bub", scale)
    if key not in _cache:
        s = pygame.Surface((7, 7), pygame.SRCALPHA)
        pygame.draw.circle(s, (170, 225, 255), (3, 3), 3, 1)
        s.set_at((2, 2), (255, 255, 255))
        _cache[key] = pygame.transform.scale(s, (7 * scale, 7 * scale))
    return _cache[key]


def draw_jar(surf, cx, by, frac, t):
    """glass jar on the sand; frac = how full (0..1)"""
    cx, by = int(cx), int(by)
    glass, rim = (190, 225, 240), (230, 245, 255)
    h = 12
    fill = int(round((h - 3) * frac))
    if fill:
        gold = (255, 205, 60) if frac < 1 or int(t * 4) % 2 else (255, 240, 150)
        pygame.draw.rect(surf, gold, (cx - 3, by - 1 - fill, 7, fill))
        for k in range(0, fill, 3):
            surf.set_at((cx - 2 + k % 5, by - 2 - k), (255, 240, 170))
    pygame.draw.line(surf, glass, (cx - 4, by - h + 2), (cx - 4, by - 1))
    pygame.draw.line(surf, glass, (cx + 4, by - h + 2), (cx + 4, by - 1))
    pygame.draw.line(surf, glass, (cx - 3, by), (cx + 3, by))
    pygame.draw.line(surf, rim, (cx - 3, by - h + 1), (cx + 3, by - h + 1))
    pygame.draw.rect(surf, (150, 100, 60), (cx - 2, by - h - 1, 5, 2))
    surf.set_at((cx - 3, by - h + 4), (255, 255, 255))
    if frac >= 1:
        for k in range(3):
            a = t * 3 + k * 2.1
            surf.set_at((cx + int(math.cos(a) * 6), by - 6 + int(math.sin(a) * 6)), (255, 240, 140))


def draw_nest(surf, cx, by, eggs, t):
    """eggs: list of (rgb colour, ready)"""
    cx, by = int(cx), int(by)
    pygame.draw.ellipse(surf, (150, 120, 80), (cx - 9, by - 3, 18, 5))
    pygame.draw.ellipse(surf, (120, 95, 60), (cx - 7, by - 2, 14, 3))
    for i, (col, ready) in enumerate(eggs):
        x = cx - 5 + i * 4
        wob = int(math.sin(t * 12 + i) * 1) if ready else 0
        pygame.draw.ellipse(surf, col, (x - 1 + wob, by - 6, 4, 5))
        surf.set_at((x + wob, by - 5), (255, 255, 255))
        if ready and int(t * 3 + i) % 2:
            surf.set_at((x + 1 + wob, by - 8), (255, 240, 140))
    if not eggs:
        surf.set_at((cx, by - 2), (170, 140, 100))


def draw_visitor(surf, vid, x, y, right, t):
    """little guests that wander through the tank"""
    x, y = int(x), int(y)
    d = 1 if right else -1
    step = int(t * 8) % 2
    if vid == "crab":
        shell, body = (200, 140, 90), (220, 90, 60)
        pygame.draw.circle(surf, shell, (x - 2 * d, y - 3), 3)
        surf.set_at((x - 2 * d, y - 3), (150, 100, 60))
        pygame.draw.rect(surf, body, (x - 1 if d > 0 else x - 2, y - 2, 4, 2))
        surf.set_at((x + 3 * d, y - 3), (240, 110, 70))
        surf.set_at((x + 3 * d, y - 4), (20, 20, 20))
        for k in range(3):
            surf.set_at((x - 1 + k + step * d, y), body)
    elif vid == "shrimp":
        red = (230, 60, 50)
        for k in range(5):
            surf.set_at((x - k * d, y - 2 + (1 if k in (0, 4) else 0)), red if k % 2 else (250, 110, 90))
        surf.set_at((x + d, y - 2), (20, 20, 20))
        surf.set_at((x + 2 * d, y - 3), (250, 150, 130))
        surf.set_at((x + 3 * d, y - 4), (250, 150, 130))
        surf.set_at((x - 1 * d, y - 1 + step), red)
        surf.set_at((x - 3 * d, y - 1 + 1 - step), red)
    elif vid == "turtle":
        shell, skin = (90, 110, 60), (140, 150, 90)
        pygame.draw.ellipse(surf, shell, (x - 5, y - 3, 10, 5))
        pygame.draw.line(surf, (60, 80, 40), (x - 3, y - 2), (x + 3, y - 2))
        pygame.draw.circle(surf, skin, (x + 6 * d, y - 1), 2)
        surf.set_at((x + 7 * d, y - 2), (20, 20, 20))
        surf.set_at((x - 4, y + 2 + step), skin)
        surf.set_at((x + 3, y + 2 + 1 - step), skin)
        surf.set_at((x - 6 * d, y), skin)
    elif vid == "axolotl":
        pink, gill = (250, 170, 190), (230, 90, 130)
        pygame.draw.ellipse(surf, pink, (x - 5, y - 2, 10, 4))
        pygame.draw.circle(surf, pink, (x + 5 * d, y - 1), 2)
        for k in (-1, 0, 1):
            surf.set_at((x + 4 * d, y - 3 + k * 2 - (1 if k == 0 else 0)), gill)
        surf.set_at((x + 6 * d, y - 2), (30, 20, 30))
        pygame.draw.line(surf, pink, (x - 5 * d, y), (x - 8 * d, y - 1 + step))
        surf.set_at((x - 2, y + 2), pink)
        surf.set_at((x + 2, y + 2), pink)
    elif vid == "penguin":
        blk, wht, beak = (30, 34, 46), (245, 246, 250), (250, 160, 40)
        wob = (step * 2 - 1) if step else 0
        pygame.draw.ellipse(surf, blk, (x - 3, y - 9, 6, 9))
        pygame.draw.ellipse(surf, wht, (x - 2 + d, y - 7, 4, 6))
        surf.set_at((x + d, y - 8), (255, 255, 255))
        surf.set_at((x + d + (1 if d > 0 else 0), y - 8), (10, 10, 14))
        surf.set_at((x + 3 * d, y - 7), beak)
        surf.set_at((x + 4 * d, y - 7), beak)
        surf.set_at((x - 1, y), beak)
        surf.set_at((x + 1, y), beak)
        surf.set_at((x - 3 * d, y - 4 + wob), blk)                               # flapping flipper
        pygame.draw.line(surf, (220, 40, 50), (x - 2, y - 10), (x + 2, y - 10))   # a red woolly hat
        surf.set_at((x - 1, y - 11), (220, 40, 50))
        surf.set_at((x - 2 * d, y - 12), (250, 250, 250))
    elif vid == "diver":
        suit, helm, glass = (230, 150, 40), (200, 200, 210), (120, 200, 230)
        pygame.draw.rect(surf, suit, (x - 3, y - 3, 6, 5))                      # body
        pygame.draw.circle(surf, helm, (x + 3 * d, y - 4), 3)                   # brass-ish helmet
        surf.set_at((x + 4 * d, y - 4), glass)
        surf.set_at((x + 3 * d, y - 4), glass)
        pygame.draw.line(surf, suit, (x - 3 * d, y + 1), (x - 6 * d, y + 2 + step))   # kicking legs
        pygame.draw.line(surf, suit, (x - 3 * d, y), (x - 6 * d, y - 1 - step))
        surf.set_at((x - 7 * d, y + 2 + step), (60, 60, 70))
        surf.set_at((x - 7 * d, y - 1 - step), (60, 60, 70))
        pygame.draw.rect(surf, (140, 90, 40), (x + 4 * d - 2, y + 1, 5, 4))     # treasure chest
        pygame.draw.line(surf, (255, 215, 80), (x + 4 * d - 2, y + 2), (x + 4 * d + 2, y + 2))
        if step:
            surf.set_at((x + 3 * d, y - 8), (200, 235, 255))                    # air bubbles


def draw_present(surf, x, y, col):
    """a little wrapped present sitting with its bottom on row y"""
    pygame.draw.rect(surf, col, (x - 2, y - 4, 5, 4))
    rib = (255, 230, 120)
    pygame.draw.line(surf, rib, (x, y - 4), (x, y - 1))
    pygame.draw.line(surf, rib, (x - 2, y - 3), (x + 2, y - 3))
    surf.set_at((x - 1, y - 5), rib)
    surf.set_at((x + 1, y - 5), rib)


def draw_sleigh(surf, x, y, right, t):
    """Santa's sleigh and a reindeer, flying along the top of the tank"""
    x, y = int(x), int(y)
    d = 1 if right else -1
    red, gold = (210, 40, 50), (240, 200, 70)
    pygame.draw.rect(surf, red, (x - 4, y - 2, 8, 3))
    pygame.draw.line(surf, gold, (x - 5, y + 2), (x + 5, y + 2))
    surf.set_at((x + 5 * d, y + 1), gold)
    pygame.draw.rect(surf, (230, 40, 50), (x - 2 * d - 1, y - 5, 3, 3))           # Santa
    surf.set_at((x - 2 * d, y - 6), (250, 250, 250))
    surf.set_at((x - 2 * d + d, y - 4), (250, 220, 200))
    for k, col in enumerate(((60, 200, 90), (80, 140, 255), (255, 220, 60))):      # the sack of presents
        surf.set_at((x - 3 * d + k * d, y - 3), col)
    rx = x + 11 * d                                                                  # reindeer
    leg = int(t * 8) % 2
    pygame.draw.line(surf, (140, 90, 50), (rx - 2, y - 1), (rx + 2, y - 1))
    pygame.draw.line(surf, (140, 90, 50), (rx - 2, y), (rx + 2, y))
    surf.set_at((rx + 3 * d, y - 2), (140, 90, 50))
    surf.set_at((rx + 4 * d, y - 2), (255, 40, 40) if int(t * 4) % 2 else (255, 140, 140))   # a red nose
    surf.set_at((rx + 2 * d, y - 4), (200, 160, 110))
    surf.set_at((rx + 3 * d, y - 5), (200, 160, 110))
    surf.set_at((rx - 2, y + 1 + leg), (110, 70, 40))
    surf.set_at((rx + 2, y + 2 - leg), (110, 70, 40))
    pygame.draw.line(surf, (200, 180, 140), (x + 5 * d, y - 1), (rx - 2 * d, y - 1))
    if int(t * 10) % 2:
        surf.set_at((x - 6 * d, y + int(t * 7) % 3), (255, 250, 200))               # sparkle trail


def draw_feast(surf, fid, x, y, frac, t):
    """a limited-edition feast on the sand, getting smaller as it's eaten (frac = 1 full .. 0 gone)"""
    x, y = int(x), int(y)
    D = pygame.draw
    D.ellipse(surf, (232, 232, 236), (x - 20, y - 4, 40, 7))                      # the big plate
    D.ellipse(surf, (190, 195, 205), (x - 20, y - 4, 40, 7), 1)
    if fid == "roast":
        meat, shine, dark_ = (178, 108, 52), (214, 150, 84), (130, 74, 34)
        if frac > 0.25:
            w = 16 + int(frac * 14)
            h = 10 + int(frac * 10)
            top = y - 2 - h
            D.ellipse(surf, dark_, (x - w // 2 - 1, top - 1, w + 2, h + 2))
            D.ellipse(surf, meat, (x - w // 2, top, w, h))
            D.ellipse(surf, shine, (x - w // 3, top + 2, w // 2, h // 3))
            if frac > 0.5:                                                       # the drumsticks
                for d in (-1, 1):
                    D.line(surf, dark_, (x + d * (w // 2 - 2), y - 6), (x + d * (w // 2 + 4), y - 10), 5)
                    D.line(surf, meat, (x + d * (w // 2 - 2), y - 6), (x + d * (w // 2 + 4), y - 10), 3)
                    D.circle(surf, (245, 240, 225), (x + d * (w // 2 + 6), y - 11), 1)
            else:                                                                # ribs showing through
                for dx in range(-w // 3, w // 3 + 1, 3):
                    D.line(surf, (235, 228, 210), (x + dx, top + 1), (x + dx, top + h // 2))
        else:                                                                    # picked clean: just bones
            for dx in (-7, -3, 1, 5):
                D.line(surf, (235, 228, 210), (x + dx, y - 1), (x + dx + 1, y - 9))
            D.line(surf, (235, 228, 210), (x - 9, y - 4), (x + 9, y - 4))
    elif fid == "xmasroast":
        meat, shine, dark_ = (170, 96, 50), (214, 144, 84), (120, 66, 30)
        if frac > 0.2:
            w = 16 + int(frac * 14)
            h = 9 + int(frac * 9)
            top = y - 2 - h
            D.ellipse(surf, dark_, (x - w // 2 - 1, top - 1, w + 2, h + 2))
            D.ellipse(surf, meat, (x - w // 2, top, w, h))
            D.ellipse(surf, shine, (x - w // 3, top + 2, w // 2, h // 3))
            if frac > 0.5:                                                       # holly on top
                D.circle(surf, (40, 140, 60), (x - 2, top), 2)
                D.circle(surf, (40, 140, 60), (x + 2, top), 2)
                D.circle(surf, (220, 30, 40), (x, top - 1), 1)
            for dx, col in ((-w // 2 - 3, (90, 170, 70)), (w // 2 + 3, (250, 150, 50))):   # sprouts and carrots
                D.circle(surf, col, (x + dx, y - 3), 2)
        else:
            for dx in (-6, -2, 2, 6):
                D.line(surf, (235, 228, 210), (x + dx, y - 1), (x + dx, y - 6))
    elif fid == "cookies":
        icing = ((250, 250, 255), (255, 120, 140), (120, 220, 140), (255, 220, 90))
        spots = [(-12, -3), (-4, -3), (4, -3), (12, -3), (-8, -7), (0, -7), (8, -7), (-4, -11), (4, -11), (0, -14)]
        n = max(1, int(frac * len(spots) + 0.99))
        for i, (dx, dy) in enumerate(spots[:n]):
            D.circle(surf, (214, 150, 80), (x + dx, y + dy), 3)
            D.circle(surf, icing[i % 4], (x + dx, y + dy), 1)
    elif fid == "partysnacks":
        cols = ((255, 90, 110), (255, 214, 60), (90, 220, 130), (90, 180, 255), (220, 120, 255))
        spots = [(-13, -3), (-6, -3), (1, -3), (8, -3), (14, -3), (-10, -8), (-3, -8), (4, -8), (11, -8), (-6, -13), (1, -13),
                 (7, -13)]
        for i, (dx, dy) in enumerate(spots[:max(1, int(frac * len(spots) + 0.99))]):
            D.rect(surf, (226, 176, 104), (x + dx - 2, y + dy, 5, 2))
            D.rect(surf, cols[i % 5], (x + dx - 2, y + dy - 2, 5, 2))
            surf.set_at((x + dx, y + dy - 3), (255, 255, 255))
    elif fid == "countdowncake":
        layers = ((26, (255, 120, 170)), (18, (120, 200, 255)), (10, (255, 224, 90)))
        n = max(1, int(frac * 3 + 0.99))
        for i, (w, col) in enumerate(layers[:n]):
            if i == n - 1:                                  # the top layer goes first, a bite at a time
                w = max(4, int(w * (0.4 + 0.6 * (frac * 3 - (n - 1)))))
            ly = y - 8 - i * 6
            D.rect(surf, col, (x - w // 2, ly, w, 6))
            D.line(surf, (255, 255, 255), (x - w // 2, ly), (x + w // 2 - 1, ly))
            for k in range(x - w // 2 + 1, x + w // 2 - 1, 4):
                surf.set_at((k, ly + 1), (255, 255, 255))
                surf.set_at((k + 1, ly + 3), ((255, 80, 100), (90, 240, 140), (170, 110, 255))[i])
        if frac > 0.67:                                     # sparklers
            for i, dx in enumerate((-3, 0, 3)):
                D.line(surf, (200, 200, 210), (x + dx, y - 23), (x + dx, y - 21))
                surf.set_at((x + dx + (int(t * 10) + i) % 3 - 1, y - 25), (255, 240, 130))
                surf.set_at((x + dx, y - 24), (255, 255, 255))
    elif fid == "gingervillage":
        houses = [(-13, 0), (-4, 1), (5, 0), (13, 1), (-9, 2), (9, 2)]
        n = max(1, int(frac * len(houses) + 0.99))
        for i, (dx, k) in enumerate(houses[:n]):
            hx, hh = x + dx, 6 + k * 2
            D.rect(surf, (170, 104, 52), (hx - 3, y - 2 - hh, 7, hh))
            D.polygon(surf, (250, 250, 255), [(hx - 4, y - 2 - hh), (hx, y - 6 - hh), (hx + 4, y - 2 - hh)])
            surf.set_at((hx, y - 4), (110, 60, 30))
            surf.set_at((hx, y - 3), (110, 60, 30))
            surf.set_at((hx - 2, y - hh), ((230, 50, 70), (80, 200, 90), (255, 210, 60))[i % 3])
    elif fid == "pie":
        crust, fill, cream = (214, 164, 90), (226, 120, 40), (250, 245, 230)
        slices = max(1, int(frac * 8 + 0.99))
        cy = y - 5
        for k in range(slices):
            a0, a1 = k * 0.785, (k + 1) * 0.785
            p0 = (x + int(math.cos(a0) * 16), cy + int(math.sin(a0) * 7))
            p1 = (x + int(math.cos(a1) * 16), cy + int(math.sin(a1) * 7))
            D.polygon(surf, fill, [(x, cy), p0, p1])
            D.line(surf, crust, p0, p1, 2)
        if frac > 0.6:
            D.circle(surf, cream, (x, cy - 2), 3)
    else:
        items = max(1, int(frac * 12 + 0.99))
        spots = [(-14, -3, (240, 200, 60)), (-8, -5, (220, 80, 50)), (-2, -7, (240, 150, 50)), (5, -6, (120, 170, 70)),
                 (12, -4, (240, 200, 60)), (-11, -9, (170, 90, 170)), (-4, -12, (230, 180, 90)), (3, -12, (220, 80, 50)),
                 (9, -9, (120, 170, 70)), (-1, -3, (240, 150, 50)), (15, -2, (170, 90, 170)), (-16, -2, (120, 170, 70))]
        for dx, dy, col in spots[:items]:
            D.circle(surf, col, (x + dx, y + dy), 3)
            surf.set_at((x + dx - 1, y + dy - 1), (255, 245, 220))


def feast_icon(fid):
    key = ("feasticon", fid)
    if key not in _cache:
        s = pygame.Surface((46, 30), pygame.SRCALPHA)
        draw_feast(s, fid, 23, 25, 1.0, 0.0)
        _cache[key] = pygame.transform.scale(s, (74, 48))
    return _cache[key]


_scaled = {}


def scaled(img, k):
    """nearest-neighbour shrink for growing babies (cached per frame + size step)"""
    key = (id(img), k)
    if key not in _scaled:
        if len(_scaled) > 400:
            _scaled.clear()
        w, h = img.get_size()
        _scaled[key] = pygame.transform.scale(img, (max(1, int(w * k)), max(1, int(h * k))))
    return _scaled[key]
