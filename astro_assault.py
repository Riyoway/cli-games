#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ASTRO ASSAULT  —  a high-quality terminal space shooter.

A vertical shoot-'em-up that runs entirely in your terminal using curses.

Features
  * Parallax starfield background (3 layers)
  * Smooth, frame-rate independent movement (8 directions)
  * Multiple enemy types: Grunt, Zig, Diver, Tank — each with its own AI
  * Epic multi-phase BOSS battles every 5 waves
  * Weapon upgrades, rapid fire, shields, smart bombs, extra lives
  * Particle explosions, screen shake, combo multiplier
  * Persistent high score

Controls
  Move ....... Arrow keys  or  W A S D
  Fire ....... Space        (auto-fire is ON by default; toggle with F)
  Bomb ....... B            (clears the screen of bullets + damages all)
  Pause ...... P            Quit ... Q            Restart (game over) ... R

Just run:  python3 astro_assault.py
Recommended terminal size: 60x20 or larger.
"""

import curses
import time
import random
import math
import os

HS_FILE = os.path.expanduser("~/.astro_assault_highscore")

# ----------------------------------------------------------------------------
# Tunables
# ----------------------------------------------------------------------------
TARGET_FPS      = 60
PLAY_TOP        = 1          # first usable play row (row 0 = HUD)
KEY_WINDOW      = 0.20       # how long a key-press "stays alive" (smooths repeat)
PLAYER_SPD_X    = 30.0       # cells / second
PLAYER_SPD_Y    = 20.0
BULLET_SPD      = 48.0
EBULLET_SPD0    = 14.0
FIRE_CD         = 0.16
RAPID_CD        = 0.07
MIN_W, MIN_H    = 30, 16

random.seed()


# ----------------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------------
def safe_add(scr, y, x, s, attr=0):
    """Draw a string, clipped to the screen, swallowing the bottom-right error."""
    H, W = scr.getmaxyx()
    y = int(y); x = int(x)
    if y < 0 or y >= H:
        return
    if x < 0:
        s = s[-x:]
        x = 0
    if x >= W:
        return
    if x + len(s) > W:
        s = s[:W - x]
    if not s:
        return
    try:
        scr.addstr(y, x, s, attr)
    except curses.error:
        pass


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def load_highscore():
    try:
        with open(HS_FILE) as f:
            return int(f.read().strip() or 0)
    except Exception:
        return 0


def save_highscore(score):
    try:
        with open(HS_FILE, "w") as f:
            f.write(str(int(score)))
    except Exception:
        pass


# ----------------------------------------------------------------------------
# Colors
# ----------------------------------------------------------------------------
def init_colors():
    curses.start_color()
    bg = -1
    try:
        curses.use_default_colors()
    except curses.error:
        bg = curses.COLOR_BLACK
    has256 = curses.COLORS >= 256
    defs = {
        "white":  15 if has256 else curses.COLOR_WHITE,
        "cyan":   51 if has256 else curses.COLOR_CYAN,
        "red":    196 if has256 else curses.COLOR_RED,
        "yellow": 226 if has256 else curses.COLOR_YELLOW,
        "green":  46 if has256 else curses.COLOR_GREEN,
        "magenta":201 if has256 else curses.COLOR_MAGENTA,
        "blue":   45 if has256 else curses.COLOR_BLUE,
        "orange": 208 if has256 else curses.COLOR_YELLOW,
        "grey":   244 if has256 else curses.COLOR_WHITE,
        "dgrey":  238 if has256 else curses.COLOR_WHITE,
        "pink":   213 if has256 else curses.COLOR_MAGENTA,
        "gold":   220 if has256 else curses.COLOR_YELLOW,
        "steel":  75 if has256 else curses.COLOR_CYAN,
        "lime":   118 if has256 else curses.COLOR_GREEN,
    }
    C = {}
    for i, (name, col) in enumerate(defs.items(), start=1):
        try:
            curses.init_pair(i, col, bg)
        except curses.error:
            curses.init_pair(i, curses.COLOR_WHITE, bg)
        C[name] = curses.color_pair(i)
    return C


# ----------------------------------------------------------------------------
# Entities
# ----------------------------------------------------------------------------
class Bullet:
    __slots__ = ("x", "y", "vx", "vy", "ch", "color", "w", "h", "power", "dead")

    def __init__(self, x, y, vx, vy, ch, color, power=1):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.ch = ch
        self.color = color
        self.w = self.h = 1
        self.power = power
        self.dead = False


class Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "maxlife", "kind")

    def __init__(self, x, y, vx, vy, life, kind="spark"):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.life = self.maxlife = life
        self.kind = kind


class Enemy:
    """Generic enemy with per-type behaviour."""
    __slots__ = ("kind", "x", "y", "vx", "vy", "hp", "maxhp", "w", "h",
                 "phase", "fire_t", "fire_cd", "score", "t", "target_x",
                 "flash", "dead", "color", "ch")

    def __init__(self, kind, x, y, wave):
        self.kind = kind
        self.x, self.y = x, y
        self.t = 0.0
        self.flash = 0.0
        self.dead = False
        self.w = self.h = 1
        self.target_x = x
        diff = 1.0 + wave * 0.08
        if kind == "grunt":
            self.hp = 1; self.vy = 5.0 * diff; self.vx = 0.0
            self.fire_cd = random.uniform(1.4, 2.6) / diff
            self.score = 100; self.ch = "▼"; self.color = "red"
        elif kind == "zig":
            self.hp = 1; self.vy = 4.5 * diff; self.vx = 0.0
            self.fire_cd = random.uniform(1.6, 2.8) / diff
            self.score = 150; self.ch = "●"; self.color = "magenta"
        elif kind == "diver":
            self.hp = 1; self.vy = 3.0; self.vx = 0.0
            self.fire_cd = 99.0
            self.score = 200; self.ch = "▽"; self.color = "yellow"
        elif kind == "tank":
            self.hp = 4; self.vy = 2.6 * diff; self.vx = 0.0
            self.fire_cd = random.uniform(1.2, 2.0) / diff
            self.score = 350; self.ch = "▣"; self.color = "lime"
        else:
            self.hp = 1; self.vy = 5.0; self.vx = 0.0
            self.fire_cd = 2.0; self.score = 100; self.ch = "?"; self.color = "white"
        self.maxhp = self.hp
        self.fire_t = self.fire_cd * random.uniform(0.3, 1.0)
        self.phase = random.uniform(0, math.tau)


class Boss:
    __slots__ = ("x", "y", "vx", "hp", "maxhp", "w", "h", "t", "fire_t",
                 "pattern", "pattern_t", "flash", "dead", "entering",
                 "wave", "spread_dir")

    SPRITE = [
        r"  ╔═════╗  ",
        r"╔═╝▓▓▓▓▓╚═╗",
        r"╚╗▓◢███◣▓╔╝",
        r" ╚═╝ ▼ ╚═╝ ",
    ]

    def __init__(self, x, y, wave):
        self.x, self.y = x, y
        self.vx = 7.0
        self.wave = wave
        self.maxhp = self.hp = 60 + wave * 16
        self.w = len(Boss.SPRITE[0])
        self.h = len(Boss.SPRITE)
        self.t = 0.0
        self.fire_t = 1.5
        self.pattern = 0
        self.pattern_t = 0.0
        self.flash = 0.0
        self.dead = False
        self.entering = True
        self.spread_dir = 0.0


class Player:
    __slots__ = ("x", "y", "lives", "weapon", "rapid_t", "shield_t",
                 "bombs", "invuln_t", "fire_t", "alive", "flame")

    def __init__(self, x, y):
        self.x, self.y = x, y
        self.lives = 3
        self.weapon = 1
        self.rapid_t = 0.0
        self.shield_t = 0.0
        self.bombs = 2
        self.invuln_t = 1.5
        self.fire_t = 0.0
        self.alive = True
        self.flame = 0


# ----------------------------------------------------------------------------
# The game
# ----------------------------------------------------------------------------
class Game:
    STATE_MENU = 0
    STATE_PLAY = 1
    STATE_OVER = 2
    STATE_TOOSMALL = 3
    STATE_PAUSE = 4

    POWER_TYPES = ["S", "R", "H", "B", "+"]
    POWER_INFO = {
        "S": ("WEAPON UP", "green"),
        "R": ("RAPID FIRE", "cyan"),
        "H": ("SHIELD", "steel"),
        "B": ("BOMB +1", "white"),
        "+": ("EXTRA LIFE", "red"),
    }

    def __init__(self, scr):
        self.scr = scr
        self.C = init_colors()
        self.H, self.W = scr.getmaxyx()
        self.highscore = load_highscore()
        self.state = self.STATE_MENU
        self.autofire = True
        self.intent = {}        # direction -> expiry time
        self.fire_intent = 0.0
        self.stars = []
        self.now = 0.0
        self.flash_msg_text = ""
        self.flash_msg_t = 0.0
        self.shake = 0.0
        self._init_stars()
        self.reset_run()

    # -- setup ---------------------------------------------------------------
    def _init_stars(self):
        self.stars = []
        n = max(20, (self.W * self.H) // 18)
        for _ in range(n):
            layer = random.choice([0, 0, 1, 1, 1, 2])
            self.stars.append([
                random.uniform(0, self.W),
                random.uniform(PLAY_TOP, self.H - 1),
                layer,
            ])

    def reset_run(self):
        self.player = Player(self.W / 2, self.H - 3)
        self.bullets = []
        self.ebullets = []
        self.enemies = []
        self.particles = []
        self.powerups = []
        self.boss = None
        self.score = 0
        self.combo = 1
        self.combo_t = 0.0
        self.wave = 1
        self.kills_in_wave = 0
        self.kills_needed = 8
        self.spawn_t = 1.0
        self.shake = 0.0
        self.flash("WAVE 1")

    def flash(self, text, dur=1.4):
        self.flash_msg_text = text
        self.flash_msg_t = dur

    # -- input ---------------------------------------------------------------
    def poll_keys(self):
        keys = []
        while True:
            k = self.scr.getch()
            if k == -1:
                break
            keys.append(k)
        return keys

    def handle_dir(self, k):
        n = self.now
        if k in (curses.KEY_LEFT, ord("a"), ord("A")):
            self.intent["L"] = n + KEY_WINDOW
        elif k in (curses.KEY_RIGHT, ord("d"), ord("D")):
            self.intent["R"] = n + KEY_WINDOW
        elif k in (curses.KEY_UP, ord("w"), ord("W")):
            self.intent["U"] = n + KEY_WINDOW
        elif k in (curses.KEY_DOWN, ord("s"), ord("S")):
            self.intent["D"] = n + KEY_WINDOW

    def active(self, d):
        return self.intent.get(d, 0) > self.now

    # -- spawning ------------------------------------------------------------
    def spawn_enemy(self):
        weights = [("grunt", 5)]
        if self.wave >= 2: weights.append(("zig", 4))
        if self.wave >= 3: weights.append(("diver", 3))
        if self.wave >= 4: weights.append(("tank", 2))
        pool = []
        for name, wgt in weights:
            pool += [name] * wgt
        kind = random.choice(pool)
        x = random.uniform(3, self.W - 4)
        e = Enemy(kind, x, PLAY_TOP, self.wave)
        if kind == "diver":
            e.target_x = self.player.x
        self.enemies.append(e)

    def start_boss(self):
        self.boss = Boss(self.W / 2, PLAY_TOP - 4, self.wave)
        self.flash("!! WARNING — BOSS !!", 2.0)

    def advance_wave(self):
        self.wave += 1
        self.kills_in_wave = 0
        self.kills_needed = 6 + self.wave * 2
        if self.wave % 5 == 0:
            self.start_boss()
        else:
            self.flash("WAVE %d" % self.wave)

    # -- firing --------------------------------------------------------------
    def player_fire(self):
        p = self.player
        cd = RAPID_CD if p.rapid_t > 0 else FIRE_CD
        if p.fire_t > 0:
            return
        p.fire_t = cd
        col = "cyan"
        wl = p.weapon
        shots = []
        if wl <= 1:
            shots = [(0.0, "│")]
        elif wl == 2:
            shots = [(-1.0, "│"), (1.0, "│")]
        elif wl == 3:
            shots = [(0.0, "│"), (-9.0, "╲"), (9.0, "╱")]
        elif wl == 4:
            shots = [(-1.0, "│"), (1.0, "│"), (-12.0, "╲"), (12.0, "╱")]
        else:
            shots = [(0.0, "│"), (-8.0, "╲"), (8.0, "╱"),
                     (-16.0, "╲"), (16.0, "╱")]
        for vx, ch in shots:
            self.bullets.append(
                Bullet(p.x, p.y - 1, vx, -BULLET_SPD, ch, col, power=1))

    def enemy_fire(self, e):
        spd = EBULLET_SPD0 + self.wave * 0.6
        if e.kind == "tank":
            for vx in (-6, 0, 6):
                self.ebullets.append(
                    Bullet(e.x, e.y + 1, vx, spd, "•", "orange"))
        else:
            # aimed at player
            dx = self.player.x - e.x
            dy = self.player.y - e.y
            d = math.hypot(dx, dy) or 1
            self.ebullets.append(
                Bullet(e.x, e.y + 1, dx / d * spd, dy / d * spd, "•", "orange"))

    def boss_fire(self, b):
        cx, cy = b.x + b.w / 2, b.y + b.h
        pat = b.pattern
        spd = 13 + self.wave * 0.5
        if pat == 0:
            # radial ring
            n = 12
            for i in range(n):
                a = b.spread_dir + i * (math.tau / n)
                self.ebullets.append(
                    Bullet(cx, cy, math.cos(a) * spd, abs(math.sin(a)) * spd * 0.6 + 4,
                           "○", "pink"))
            b.spread_dir += 0.3
        elif pat == 1:
            # aimed triple
            dx = self.player.x - cx
            dy = self.player.y - cy
            d = math.hypot(dx, dy) or 1
            for off in (-0.25, 0, 0.25):
                a = math.atan2(dy, dx) + off
                self.ebullets.append(
                    Bullet(cx, cy, math.cos(a) * spd, math.sin(a) * spd, "•", "red"))
        else:
            # falling rain
            for _ in range(3):
                rx = random.uniform(b.x, b.x + b.w)
                self.ebullets.append(
                    Bullet(rx, cy, random.uniform(-2, 2), spd, "•", "orange"))

    # -- explosions ----------------------------------------------------------
    def explode(self, x, y, n=10, power=1.0):
        for _ in range(n):
            a = random.uniform(0, math.tau)
            s = random.uniform(4, 16) * power
            self.particles.append(
                Particle(x, y, math.cos(a) * s, math.sin(a) * s,
                         random.uniform(0.25, 0.6), "spark"))

    def drop_power(self, x, y, force=None):
        t = force or random.choice(self.POWER_TYPES)
        self.powerups.append([x, y, t, 0.0])

    # -- update --------------------------------------------------------------
    def update(self, dt):
        self.now += dt
        p = self.player

        # timers
        for k in list(self.intent):
            if self.intent[k] <= self.now:
                del self.intent[k]
        p.fire_t = max(0, p.fire_t - dt)
        p.rapid_t = max(0, p.rapid_t - dt)
        p.shield_t = max(0, p.shield_t - dt)
        p.invuln_t = max(0, p.invuln_t - dt)
        self.combo_t = max(0, self.combo_t - dt)
        if self.combo_t <= 0:
            self.combo = 1
        self.flash_msg_t = max(0, self.flash_msg_t - dt)
        self.shake = max(0, self.shake - dt)

        # stars
        for st in self.stars:
            spd = (6, 12, 22)[st[2]]
            st[1] += spd * dt
            if st[1] >= self.H - 1:
                st[1] = PLAY_TOP
                st[0] = random.uniform(0, self.W)

        # player movement
        vx = (1 if self.active("R") else 0) - (1 if self.active("L") else 0)
        vy = (1 if self.active("D") else 0) - (1 if self.active("U") else 0)
        p.x += vx * PLAYER_SPD_X * dt
        p.y += vy * PLAYER_SPD_Y * dt
        p.x = clamp(p.x, 2, self.W - 3)
        p.y = clamp(p.y, PLAY_TOP + 1, self.H - 2)
        p.flame = (p.flame + 1) % 4

        # firing
        if self.autofire or self.fire_intent > self.now:
            self.player_fire()

        # player bullets
        for b in self.bullets:
            b.x += b.vx * dt
            b.y += b.vy * dt
            if b.y < PLAY_TOP - 1 or b.x < 0 or b.x > self.W:
                b.dead = True
        self.bullets = [b for b in self.bullets if not b.dead]

        # enemy bullets
        for b in self.ebullets:
            b.x += b.vx * dt
            b.y += b.vy * dt
            if b.y > self.H or b.y < 0 or b.x < -1 or b.x > self.W + 1:
                b.dead = True
        self.ebullets = [b for b in self.ebullets if not b.dead]

        # spawning
        if self.boss is None:
            self.spawn_t -= dt
            if self.spawn_t <= 0:
                self.spawn_enemy()
                self.spawn_t = max(0.35, 1.15 - self.wave * 0.05) * random.uniform(0.7, 1.3)

        # enemies AI
        for e in self.enemies:
            e.t += dt
            e.flash = max(0, e.flash - dt)
            if e.kind == "grunt":
                e.y += e.vy * dt
            elif e.kind == "zig":
                e.y += e.vy * dt
                e.x += math.sin(e.t * 3 + e.phase) * 14 * dt
            elif e.kind == "diver":
                # accelerate downward, drift toward locked target
                e.vy = min(e.vy + 18 * dt, 26)
                e.y += e.vy * dt
                e.x += clamp(e.target_x - e.x, -1, 1) * 12 * dt
            elif e.kind == "tank":
                e.y += e.vy * dt
                e.x += math.sin(e.t * 1.2 + e.phase) * 6 * dt
            e.x = clamp(e.x, 1, self.W - 2)
            # firing
            e.fire_t -= dt
            if e.fire_t <= 0 and e.y < self.H - 4 and e.kind != "diver":
                self.enemy_fire(e)
                e.fire_t = e.fire_cd * random.uniform(0.8, 1.4)
            if e.y > self.H - 1:
                e.dead = True

        # boss AI
        if self.boss:
            self.update_boss(dt)

        # powerups
        for pu in self.powerups:
            pu[1] += 8 * dt
            pu[3] += dt
            if pu[1] > self.H - 1:
                pu_dead = True
        self.powerups = [pu for pu in self.powerups if pu[1] <= self.H - 1]

        # particles
        for pa in self.particles:
            pa.x += pa.vx * dt
            pa.y += pa.vy * dt
            pa.vy += 8 * dt
            pa.life -= dt
        self.particles = [pa for pa in self.particles if pa.life > 0]

        # collisions
        self.collisions()

        # wave progression
        self.enemies = [e for e in self.enemies if not e.dead]
        if self.boss is None and self.kills_in_wave >= self.kills_needed:
            self.advance_wave()

        # death / game over
        if not p.alive:
            self.state = self.STATE_OVER
            if self.score > self.highscore:
                self.highscore = self.score
                save_highscore(self.highscore)

    def update_boss(self, dt):
        b = self.boss
        b.t += dt
        b.flash = max(0, b.flash - dt)
        if b.entering:
            b.y += 6 * dt
            if b.y >= PLAY_TOP + 1:
                b.y = PLAY_TOP + 1
                b.entering = False
            return
        b.x += b.vx * dt
        if b.x < 1:
            b.x = 1; b.vx = abs(b.vx)
        if b.x + b.w > self.W - 1:
            b.x = self.W - 1 - b.w; b.vx = -abs(b.vx)
        # enrage when low
        hp_frac = b.hp / b.maxhp
        b.fire_t -= dt
        if b.fire_t <= 0:
            self.boss_fire(b)
            base = 1.1 if hp_frac > 0.5 else 0.7
            b.fire_t = base * random.uniform(0.7, 1.2)
            b.pattern_t += 1
            if b.pattern_t % 3 == 0:
                b.pattern = (b.pattern + 1) % 3
        # occasional minion
        if random.random() < dt * (0.3 + (1 - hp_frac) * 0.6):
            e = Enemy("grunt", clamp(b.x + b.w / 2, 3, self.W - 4),
                      b.y + b.h, self.wave)
            self.enemies.append(e)

    # -- collisions ----------------------------------------------------------
    @staticmethod
    def hit(ax, ay, aw, ah, bx, by, bw, bh):
        return (abs(ax - bx) * 2 < (aw + bw) and
                abs(ay - by) * 2 < (ah + bh))

    def collisions(self):
        p = self.player

        # player bullets vs enemies
        for b in self.bullets:
            if b.dead:
                continue
            for e in self.enemies:
                if e.dead:
                    continue
                if self.hit(b.x, b.y, 1, 1, e.x, e.y, e.w, e.h):
                    b.dead = True
                    e.hp -= b.power
                    e.flash = 0.08
                    self.explode(b.x, b.y, 3, 0.4)
                    if e.hp <= 0:
                        self.kill_enemy(e)
                    break
            # vs boss
            if not b.dead and self.boss and not self.boss.entering:
                bo = self.boss
                if self.hit(b.x, b.y, 1, 1, bo.x + bo.w / 2, bo.y + bo.h / 2,
                            bo.w, bo.h):
                    b.dead = True
                    bo.hp -= b.power
                    bo.flash = 0.06
                    self.explode(b.x, b.y, 2, 0.4)
                    self.shake = max(self.shake, 0.05)
                    if bo.hp <= 0:
                        self.kill_boss()
        self.bullets = [b for b in self.bullets if not b.dead]

        invuln = p.invuln_t > 0 or p.shield_t > 0

        # enemy bullets vs player
        for b in self.ebullets:
            if b.dead:
                continue
            if self.hit(b.x, b.y, 1, 1, p.x, p.y, 3, 1):
                b.dead = True
                if not invuln:
                    self.hurt_player()
                elif p.shield_t > 0:
                    self.explode(b.x, b.y, 4, 0.5)
        self.ebullets = [b for b in self.ebullets if not b.dead]

        # enemies vs player (ramming)
        for e in self.enemies:
            if e.dead:
                continue
            if self.hit(e.x, e.y, e.w, e.h, p.x, p.y, 3, 1):
                self.kill_enemy(e, give_score=False)
                if not invuln:
                    self.hurt_player()

        # boss vs player
        if self.boss and not self.boss.entering:
            bo = self.boss
            if self.hit(bo.x + bo.w / 2, bo.y + bo.h / 2, bo.w, bo.h,
                        p.x, p.y, 3, 1) and not invuln:
                self.hurt_player()

        # powerups vs player
        for pu in self.powerups:
            if self.hit(pu[0], pu[1], 1, 1, p.x, p.y, 3, 1):
                self.grab_power(pu[2])
                pu[1] = self.H + 99
        self.powerups = [pu for pu in self.powerups if pu[1] <= self.H - 1]

    def kill_enemy(self, e, give_score=True):
        if e.dead:
            return
        e.dead = True
        self.explode(e.x, e.y, 12, 0.8)
        self.shake = max(self.shake, 0.04)
        if give_score:
            self.score += int(e.score * self.combo)
            self.combo = min(self.combo + 1, 16)
            self.combo_t = 2.2
            self.kills_in_wave += 1
            if random.random() < 0.14:
                self.drop_power(e.x, e.y)

    def kill_boss(self):
        b = self.boss
        cx, cy = b.x + b.w / 2, b.y + b.h / 2
        for _ in range(6):
            self.explode(cx + random.uniform(-b.w / 2, b.w / 2),
                         cy + random.uniform(-b.h / 2, b.h / 2), 14, 1.4)
        self.shake = 0.6
        self.score += 3000 + self.wave * 200
        self.flash("BOSS DESTROYED!", 2.0)
        for t in ("S", "H", "+", "B"):
            self.drop_power(cx + random.uniform(-3, 3), cy, t)
        self.boss = None
        self.advance_wave()

    def hurt_player(self):
        p = self.player
        self.combo = 1
        self.explode(p.x, p.y, 18, 1.2)
        self.shake = 0.35
        p.lives -= 1
        p.weapon = max(1, p.weapon - 1)
        if p.lives < 0:
            p.alive = False
        else:
            p.invuln_t = 2.0
            p.x = self.W / 2
            p.y = self.H - 3

    def grab_power(self, t):
        p = self.player
        name = self.POWER_INFO[t][0]
        if t == "S":
            p.weapon = min(5, p.weapon + 1)
        elif t == "R":
            p.rapid_t = min(12, p.rapid_t + 7)
        elif t == "H":
            p.shield_t = min(14, p.shield_t + 8)
        elif t == "B":
            p.bombs = min(9, p.bombs + 1)
        elif t == "+":
            p.lives = min(9, p.lives + 1)
        self.flash(name, 1.0)
        self.explode(p.x, p.y, 6, 0.5)

    def use_bomb(self):
        p = self.player
        if p.bombs <= 0:
            return
        p.bombs -= 1
        self.shake = 0.4
        self.flash("BOMB!", 0.9)
        # clear enemy bullets
        for b in self.ebullets:
            self.explode(b.x, b.y, 2, 0.3)
        self.ebullets = []
        # damage all enemies
        for e in list(self.enemies):
            e.hp -= 3
            e.flash = 0.1
            if e.hp <= 0:
                self.kill_enemy(e)
        if self.boss and not self.boss.entering:
            self.boss.hp -= 30
            self.boss.flash = 0.2
            if self.boss.hp <= 0:
                self.kill_boss()
        # big visual
        for _ in range(40):
            self.explode(random.uniform(0, self.W),
                         random.uniform(PLAY_TOP, self.H - 1), 3, 0.6)

    # -- drawing -------------------------------------------------------------
    def draw(self):
        scr = self.scr
        scr.erase()
        C = self.C
        ox = oy = 0
        if self.shake > 0:
            ox = random.randint(-1, 1)
            oy = random.randint(-1, 1)

        # starfield
        star_chars = ((".", "dgrey"), ("·", "grey"), ("*", "white"))
        for sx, sy, layer in self.stars:
            ch, col = star_chars[layer]
            safe_add(scr, sy + oy, sx + ox, ch, C[col] | (curses.A_BOLD if layer == 2 else 0))

        # powerups
        for px, py, t, age in self.powerups:
            _, col = self.POWER_INFO[t]
            blink = curses.A_BOLD if int(age * 8) % 2 else curses.A_REVERSE
            safe_add(scr, py + oy, px + ox, t, C[col] | blink)

        # enemy bullets
        for b in self.ebullets:
            safe_add(scr, b.y + oy, b.x + ox, b.ch, C[b.color] | curses.A_BOLD)

        # enemies
        for e in self.enemies:
            attr = C[e.color] | curses.A_BOLD
            if e.flash > 0:
                attr = C["white"] | curses.A_REVERSE | curses.A_BOLD
            safe_add(scr, e.y + oy, e.x + ox, e.ch, attr)
            if e.kind == "tank" and e.hp < e.maxhp:
                safe_add(scr, e.y + oy - 1, e.x + ox, "·" * 1, C["grey"])

        # boss
        if self.boss:
            self.draw_boss(ox, oy)

        # player bullets
        for b in self.bullets:
            safe_add(scr, b.y + oy, b.x + ox, b.ch, C["cyan"] | curses.A_BOLD)

        # player
        self.draw_player(ox, oy)

        # particles
        for pa in self.particles:
            frac = pa.life / pa.maxlife
            if frac > 0.66:
                ch, col = "@", "white"
            elif frac > 0.4:
                ch, col = "#", "yellow"
            elif frac > 0.2:
                ch, col = "*", "orange"
            else:
                ch, col = ".", "red"
            safe_add(scr, pa.y + oy, pa.x + ox, ch, C[col] | curses.A_BOLD)

        # HUD + status + overlays
        self.draw_hud()
        if self.flash_msg_t > 0:
            self.draw_flash()

    def draw_player(self, ox, oy):
        p = self.player
        if not p.alive:
            return
        C = self.C
        blink = p.invuln_t > 0 and int(self.now * 12) % 2 == 0
        if not blink:
            col = C["steel"] | curses.A_BOLD
            safe_add(self.scr, p.y + oy, p.x - 1 + ox, "/", col)
            safe_add(self.scr, p.y + oy, p.x + ox, "▲", C["white"] | curses.A_BOLD)
            safe_add(self.scr, p.y + oy, p.x + 1 + ox, "\\", col)
            # engine flame
            flame = ("^", "*", "'", " ")[p.flame]
            safe_add(self.scr, p.y + 1 + oy, p.x + ox, flame, C["orange"] | curses.A_BOLD)
        if p.shield_t > 0:
            sc = C["cyan"] | curses.A_BOLD
            if int(self.now * 8) % 2 or p.shield_t > 3:
                safe_add(self.scr, p.y + oy, p.x - 2 + ox, "(", sc)
                safe_add(self.scr, p.y + oy, p.x + 2 + ox, ")", sc)

    def draw_boss(self, ox, oy):
        b = self.boss
        C = self.C
        attr = C["pink"] | curses.A_BOLD
        if b.flash > 0:
            attr = C["white"] | curses.A_REVERSE | curses.A_BOLD
        for i, line in enumerate(Boss.SPRITE):
            safe_add(self.scr, b.y + i + oy, b.x + ox, line, attr)
        # hp bar
        if not b.entering:
            barw = min(self.W - 4, 40)
            bx = (self.W - barw) // 2
            frac = max(0, b.hp / b.maxhp)
            filled = int(barw * frac)
            col = "green" if frac > 0.5 else "yellow" if frac > 0.25 else "red"
            safe_add(self.scr, PLAY_TOP, bx - 1, "[", C["grey"])
            safe_add(self.scr, PLAY_TOP, bx, "█" * filled, C[col] | curses.A_BOLD)
            safe_add(self.scr, PLAY_TOP, bx + filled, "░" * (barw - filled), C["dgrey"])
            safe_add(self.scr, PLAY_TOP, bx + barw, "]", C["grey"])

    def draw_hud(self):
        C = self.C
        p = self.player
        # top line
        hud = " HP " + ("♥" * max(0, p.lives + 1))
        safe_add(self.scr, 0, 0, " " * self.W, C["white"])
        safe_add(self.scr, 0, 1, "HP", C["grey"])
        safe_add(self.scr, 0, 4, "♥" * max(0, p.lives + 1), C["red"] | curses.A_BOLD)
        score_s = "SCORE %d" % self.score
        safe_add(self.scr, 0, (self.W - len(score_s)) // 2, score_s, C["white"] | curses.A_BOLD)
        hi_s = "HI %d" % max(self.highscore, self.score)
        safe_add(self.scr, 0, self.W - len(hi_s) - 1, hi_s, C["gold"] | curses.A_BOLD)

        # bottom status line
        y = self.H - 1
        safe_add(self.scr, y, 0, " " * (self.W - 1), 0)
        seg = []
        wl = "WPN" + "★" * p.weapon
        safe_add(self.scr, y, 1, wl, C["lime"])
        x = 1 + len(wl) + 2
        bs = "BOMB×%d" % p.bombs
        safe_add(self.scr, y, x, bs, C["white"]); x += len(bs) + 2
        if p.rapid_t > 0:
            s = "RAPID%2d" % int(p.rapid_t)
            safe_add(self.scr, y, x, s, C["cyan"] | curses.A_BOLD); x += len(s) + 2
        if p.shield_t > 0:
            s = "SHLD%2d" % int(p.shield_t)
            safe_add(self.scr, y, x, s, C["steel"] | curses.A_BOLD); x += len(s) + 2
        if self.combo > 1:
            s = "COMBO×%d" % self.combo
            safe_add(self.scr, y, x, s, C["yellow"] | curses.A_BOLD); x += len(s) + 2
        wv = "WAVE %d" % self.wave
        safe_add(self.scr, y, self.W - len(wv) - 1, wv, C["magenta"] | curses.A_BOLD)
        if self.boss is None:
            prog = "%d/%d" % (self.kills_in_wave, self.kills_needed)
            safe_add(self.scr, y, self.W - len(wv) - len(prog) - 3, prog, C["grey"])

    def draw_flash(self):
        C = self.C
        t = self.flash_msg_text
        y = self.H // 2 - 2
        x = (self.W - len(t)) // 2
        col = C["yellow"] | curses.A_BOLD
        if "BOSS" in t or "WARNING" in t:
            col = (C["red"] | curses.A_BOLD) if int(self.now * 8) % 2 else (C["white"] | curses.A_BOLD)
        safe_add(self.scr, y, x, t, col)

    # -- screens -------------------------------------------------------------
    def draw_menu(self):
        scr = self.scr
        scr.erase()
        C = self.C
        for sx, sy, layer in self.stars:
            ch = (".", "·", "*")[layer]
            safe_add(scr, sy, sx, ch, C[("dgrey", "grey", "white")[layer]])
        title = [
            r"  ___   _____ _____ ____   ___  ",
            r" / _ \ / ____|_   _|  _ \ / _ \ ",
            r"| |_| | (___   | | | |_) | | | |",
            r"|  _  |\___ \  | | |  _ <| | | |",
            r"| | | |____) |_| |_| |_) | |_| |",
            r"|_| |_|_____/|_____|____/ \___/ ",
        ]
        sub = "A S S A U L T"
        cy = max(1, self.H // 2 - 7)
        for i, line in enumerate(title):
            safe_add(scr, cy + i, (self.W - len(title[0])) // 2, line,
                     C["cyan"] | curses.A_BOLD)
        safe_add(scr, cy + len(title), (self.W - len(sub)) // 2, sub,
                 C["pink"] | curses.A_BOLD)
        info = [
            "",
            "Move: Arrows / WASD     Fire: Space (auto-fire ON)",
            "Bomb: B    Pause: P    Toggle auto-fire: F    Quit: Q",
            "",
            "Destroy waves of enemies — survive the BOSS every 5 waves!",
            "",
            "HIGH SCORE: %d" % self.highscore,
            "",
            ">>> press SPACE or ENTER to launch <<<",
        ]
        for i, line in enumerate(info):
            attr = C["white"]
            if line.startswith(">>>"):
                attr = (C["yellow"] | curses.A_BOLD) if int(self.now * 3) % 2 else (C["grey"])
            if "HIGH" in line:
                attr = C["gold"] | curses.A_BOLD
            safe_add(scr, cy + len(title) + 2 + i, (self.W - len(line)) // 2, line, attr)

    def draw_over(self):
        scr = self.scr
        # keep field visible underneath; just overlay
        self.draw()
        C = self.C
        box = [
            "+----------------------------+",
            "|        G A M E   O V E R   |",
            "|                            |",
            "|     SCORE: %10d      |",
            "|     HIGH : %10d      |",
            "|                            |",
            "|   R = restart   Q = quit   |",
            "+----------------------------+",
        ]
        bw = len(box[0])
        bx = (self.W - bw) // 2
        by = max(1, self.H // 2 - len(box) // 2)
        for i, line in enumerate(box):
            if "SCORE:" in line:
                line = line % self.score
            elif "HIGH :" in line:
                line = line % self.highscore
            attr = C["red"] | curses.A_BOLD
            if "SCORE" in line or "HIGH" in line:
                attr = C["white"] | curses.A_BOLD
            safe_add(scr, by + i, bx, line, attr)
        if self.score >= self.highscore and self.score > 0:
            ns = "★ NEW HIGH SCORE ★"
            safe_add(scr, by - 1, (self.W - len(ns)) // 2, ns,
                     (C["gold"] | curses.A_BOLD) if int(self.now * 4) % 2 else C["yellow"])

    def draw_pause(self):
        self.draw()
        C = self.C
        t = "|| PAUSED ||"
        safe_add(self.scr, self.H // 2, (self.W - len(t)) // 2, t,
                 C["yellow"] | curses.A_BOLD | curses.A_REVERSE)
        h = "P to resume  •  Q to quit"
        safe_add(self.scr, self.H // 2 + 1, (self.W - len(h)) // 2, h, C["grey"])

    def draw_toosmall(self):
        scr = self.scr
        scr.erase()
        msgs = ["Terminal too small!",
                "Need at least %dx%d." % (MIN_W, MIN_H),
                "Now: %dx%d" % (self.W, self.H),
                "Resize, or press Q to quit."]
        for i, m in enumerate(msgs):
            safe_add(scr, self.H // 2 - 2 + i, max(0, (self.W - len(m)) // 2),
                     m, self.C["red"] | curses.A_BOLD)

    # -- resize --------------------------------------------------------------
    def on_resize(self):
        self.H, self.W = self.scr.getmaxyx()
        curses.resize_term(self.H, self.W)
        self._init_stars()
        if self.W < MIN_W or self.H < MIN_H:
            if self.state != self.STATE_TOOSMALL:
                self._prev_state = self.state
                self.state = self.STATE_TOOSMALL
        else:
            if self.state == self.STATE_TOOSMALL:
                self.state = getattr(self, "_prev_state", self.STATE_MENU)
            self.player.x = clamp(self.player.x, 2, self.W - 3)
            self.player.y = clamp(self.player.y, PLAY_TOP + 1, self.H - 2)

    # -- main loop -----------------------------------------------------------
    def run(self):
        scr = self.scr
        scr.nodelay(True)
        scr.keypad(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self.now = time.monotonic()
        last = self.now
        if self.W < MIN_W or self.H < MIN_H:
            self.state = self.STATE_TOOSMALL
            self._prev_state = self.STATE_MENU

        frame = 1.0 / TARGET_FPS
        while True:
            t0 = time.monotonic()
            dt = min(t0 - last, 0.05)
            last = t0
            self.now = t0

            keys = self.poll_keys()
            if curses.KEY_RESIZE in keys:
                self.on_resize()

            if self.state == self.STATE_TOOSMALL:
                for k in keys:
                    if k in (ord("q"), ord("Q")):
                        return
                self.draw_toosmall()

            elif self.state == self.STATE_MENU:
                for k in keys:
                    if k in (ord("q"), ord("Q")):
                        return
                    if k in (ord(" "), 10, 13, curses.KEY_ENTER):
                        self.reset_run()
                        self.state = self.STATE_PLAY
                self.draw_menu()

            elif self.state == self.STATE_PLAY:
                for k in keys:
                    if k in (ord("q"), ord("Q")):
                        return
                    elif k in (ord("p"), ord("P")):
                        self.state = self.STATE_PAUSE
                    elif k in (ord("f"), ord("F")):
                        self.autofire = not self.autofire
                        self.flash("AUTO-FIRE " + ("ON" if self.autofire else "OFF"), 0.8)
                    elif k in (ord("b"), ord("B")):
                        self.use_bomb()
                    elif k == ord(" "):
                        self.fire_intent = self.now + KEY_WINDOW
                    else:
                        self.handle_dir(k)
                self.update(dt)
                self.draw()

            elif self.state == self.STATE_PAUSE:
                for k in keys:
                    if k in (ord("q"), ord("Q")):
                        return
                    if k in (ord("p"), ord("P")):
                        self.state = self.STATE_PLAY
                        last = time.monotonic()
                self.draw_pause()

            elif self.state == self.STATE_OVER:
                for k in keys:
                    if k in (ord("q"), ord("Q")):
                        return
                    if k in (ord("r"), ord("R"), ord(" ")):
                        self.reset_run()
                        self.state = self.STATE_PLAY
                self.draw_over()

            scr.refresh()
            # frame pacing
            elapsed = time.monotonic() - t0
            if elapsed < frame:
                time.sleep(frame - elapsed)


def main(scr):
    Game(scr).run()


if __name__ == "__main__":
    try:
        curses.wrapper(main)
    except KeyboardInterrupt:
        pass
    print("Thanks for playing ASTRO ASSAULT!  o7")
