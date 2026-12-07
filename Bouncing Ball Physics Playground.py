#!/usr/bin/env python3
"""
Bouncing Ball Physics Playground
================================
A PyQt6 desktop app with a live physics simulation, fading trails and a
real-time Height-vs-Time graph (custom QPainter canvas, no matplotlib needed).

Install:   pip install PyQt6
Run:       python bouncing_ball_playground.py

Physics (applied once per simulation tick, exactly as specified):
    speed_y = speed_y + gravity
    y = y + speed_y ;  x = x + speed_x
    floor/ceiling hit:  y = boundary -/+ radius ;  speed_y = -speed_y * restitution
    wall hit:           x = boundary -/+ radius ;  speed_x = -speed_x * restitution
One tick = 1/60 s of simulation time at 1x speed. The "Simulation Speed"
slider changes how many ticks run per real second (0.1x .. 4x).
"""

import math
import random
import sys
import time
from collections import deque

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QFont, QLinearGradient, QPainter,
                         QPainterPath, QPen, QPolygonF, QRadialGradient)
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDoubleSpinBox, QFrame,
                             QHBoxLayout, QLabel, QMainWindow, QPushButton,
                             QBoxLayout, QGridLayout, QScrollArea, QSizePolicy, QSlider,
                             QSplitter, QStackedWidget, QVBoxLayout, QWidget)

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
WORLD_W, WORLD_H = 1000.0, 560.0       # world size in "pixels"
BALL_RADIUS = 14.0
TICKS_PER_SECOND = 60.0               # 1 tick == 1/60 s at 1x speed
TRAIL_LENGTH = 45                     # points kept per ball
GRAPH_WINDOW_S = 8.0                  # seconds shown on the graph
GRAPH_STRIDE = 2                      # record a graph sample every N ticks
MIN_BOUNCE_HEIGHT = 25.0              # "energy floor": minimum rebound height
MAX_TICKS_PER_FRAME = 12
COMPACT_WIDTH = 820                   # below this window width -> phone-style layout

THEMES = {
    "dark": dict(bg="#12141c", panel="#1b1e2a", card="#232736", text="#e8eaf2",
                 muted="#8b91a7", accent="#6c8cff", border="#2e3347",
                 arena="#0f111a", grid="#1b1f2e", floor="#4a5278",
                 danger="#ff6b81", on_accent="#ffffff", plot="#171c2e"),
    "light": dict(bg="#eef1f7", panel="#ffffff", card="#f4f6fb", text="#1d2233",
                  muted="#6b7390", accent="#4f6cf5", border="#d9deec",
                  arena="#ffffff", grid="#e8ecf5", floor="#aab3d0",
                  danger="#e5484d", on_accent="#ffffff", plot="#eef3fb"),
}


def make_qss(t):
    return f"""
    QMainWindow, QWidget#root {{ background: {t['bg']}; }}
    QWidget {{ color: {t['text']}; font-family: 'Segoe UI', 'Inter', 'Helvetica Neue', Arial; font-size: 13px; }}
    QScrollArea {{ background: transparent; border: none; }}
    QWidget#vp {{ background: transparent; }}
    QScrollBar:vertical {{ width: 8px; background: transparent; }}
    QScrollBar::handle:vertical {{ background: {t['border']}; border-radius: 4px; min-height: 30px; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QFrame#card {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 14px; }}
    QLabel {{ background: transparent; }}
    QLabel#title {{ font-size: 20px; font-weight: 700; }}
    QLabel#subtitle, QLabel#muted {{ color: {t['muted']}; }}
    QLabel#section {{ color: {t['muted']}; font-size: 11px; font-weight: 700; letter-spacing: 1px; }}
    QLabel#stat {{ background: {t['card']}; border-radius: 8px; padding: 6px 10px; }}
    QDoubleSpinBox {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 8px;
                      padding: 4px 6px; min-width: 78px; selection-background-color: {t['accent']}; }}
    QDoubleSpinBox:focus {{ border: 1px solid {t['accent']}; }}
    QSlider::groove:horizontal {{ height: 6px; background: {t['border']}; border-radius: 3px; }}
    QSlider::sub-page:horizontal {{ background: {t['accent']}; border-radius: 3px; }}
    QSlider::handle:horizontal {{ background: #ffffff; border: 2px solid {t['accent']};
                                  width: 14px; height: 14px; margin: -7px 0; border-radius: 9px; }}
    QSlider::handle:horizontal:hover {{ background: {t['accent']}; }}
    QPushButton {{ background: {t['card']}; border: 1px solid {t['border']}; border-radius: 10px;
                   padding: 9px 14px; font-weight: 600; }}
    QPushButton:hover {{ border: 1px solid {t['accent']}; }}
    QPushButton:disabled {{ color: {t['muted']}; background: {t['panel']}; }}
    QPushButton#primary {{ background: {t['accent']}; color: {t['on_accent']}; border: none; }}
    QPushButton#primary:hover {{ background: {t['accent']}; border: 2px solid {t['text']}; }}
    QPushButton#primary:disabled {{ background: {t['border']}; color: {t['muted']}; }}
    QPushButton#danger {{ color: {t['danger']}; }}
    QFrame#hero {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 22px; }}
    QLabel#heroTitle {{ font-size: 34px; font-weight: 800; }}
    QLabel#heroSub {{ color: {t['muted']}; font-size: 17px; }}
    QPushButton#ghost {{ padding: 13px 26px; border-radius: 14px; font-size: 15px; font-weight: 600; }}
    QPushButton#ghost:hover {{ background: {t['plot']}; }}
    QPushButton#launch {{ background: {t['accent']}; color: {t['on_accent']}; border: none;
                          border-radius: 14px; padding: 15px 26px; font-size: 15px; font-weight: 700; }}
    QPushButton#launch:hover {{ border: 2px solid {t['text']}; }}
    QSplitter::handle {{ background: transparent; }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{ width: 18px; height: 18px; border-radius: 5px; border: 1px solid {t['border']}; background: {t['card']}; }}
    QCheckBox::indicator:checked {{ background: {t['accent']}; border: 1px solid {t['accent']}; }}
    """


# --------------------------------------------------------------------------
# Physics
# --------------------------------------------------------------------------
class Ball:
    __slots__ = ("x", "y", "vx", "vy", "r", "color", "trail")

    def __init__(self, x, y, vx, vy, r, color):
        self.x, self.y, self.vx, self.vy, self.r = x, y, vx, vy, r
        self.color = color
        self.trail = deque(maxlen=TRAIL_LENGTH)


class World:
    def __init__(self):
        self.W, self.H = WORLD_W, WORLD_H
        self.gravity = 0.5
        self.restitution = 0.85
        self.keep_alive = True
        self.exact = True
        self.balls = []
        self.history = []
        self.tick = 0
        self.bounces = 0
        self.drop_height = 400.0

    @property
    def time(self):
        return self.tick / TICKS_PER_SECOND

    def reset(self, n, drop_height):
        self.tick = 0
        self.bounces = 0
        r = BALL_RADIUS
        self.drop_height = min(drop_height, self.H - 2 * r)
        self.balls = []
        self.history = []
        rng = random.Random()
        margin = r + 20
        span = self.W - 2 * margin
        for i in range(n):
            hue = (i * 0.618033988749895) % 1.0          # golden-ratio hues
            color = QColor.fromHsvF(hue, 0.72, 1.0)
            x = margin + span * ((i + 0.5) / n)
            y = self.H - r - self.drop_height            # ball bottom starts at drop height
            vx = rng.uniform(-3.0, 3.0)
            b = Ball(x, y, vx, 0.0, r, color)
            b.trail.append((x, y))
            self.balls.append(b)
            hist = deque(maxlen=int(GRAPH_WINDOW_S * TICKS_PER_SECOND / GRAPH_STRIDE) + 2)
            hist.append((0.0, self.height_of(b)))
            self.history.append(hist)

    def height_of(self, b):
        """Height of the ball's lowest point above the floor."""
        return self.H - (b.y + b.r)

    def step(self):
        g, e, W, H = self.gravity, self.restitution, self.W, self.H
        min_v = max(math.sqrt(2.0 * g * MIN_BOUNCE_HEIGHT), 1.0)
        for b in self.balls:
            r = b.r
            # --- core update rules ---------------------------------------
            b.vy = b.vy + g
            b.y = b.y + b.vy
            b.x = b.x + b.vx

            # --- floor / ceiling: reposition FIRST, then reverse velocity -
            # Why "exact" mode exists: with  v += g ; y += v  the stored speed is
            # really the speed half a tick ahead (v + g/2) and the ball has already
            # sunk `pen` pixels into the wall when we detect the hit. Reversing the
            # raw speed throws that away, so a restitution of 1.0 still lost a little
            # height on EVERY bounce. Exact mode rebuilds the true impact speed `w`
            # (from the conserved shadow energy of this integrator), applies
            # restitution to it, and converts back, so e = 1.0 bounces forever.
            if b.y + r >= H:
                pen = b.y + r - H
                if self.exact:
                    w = math.sqrt(max(0.0, (b.vy + 0.5 * g) ** 2 - 2.0 * g * pen))
                    new_vy = -(e * w + 0.5 * g)
                else:
                    new_vy = -abs(b.vy) * e
                b.y = H - r                      # snap onto the floor line
                b.vy = new_vy
                self.bounces += 1
                if self.keep_alive:
                    # energy floor: never let a lossy ball die out on the floor
                    if e < 1.0 and -b.vy < min_v:
                        b.vy = -min_v
                    if abs(b.vx) < 0.3:
                        b.vx = random.uniform(-2.0, 2.0)
            elif b.y - r <= 0:
                pen = r - b.y
                if self.exact:
                    w = math.sqrt(max(0.0, (b.vy + 0.5 * g) ** 2 + 2.0 * g * pen))
                    new_vy = max(0.0, e * w - 0.5 * g)
                else:
                    new_vy = abs(b.vy) * e
                b.y = r                          # snap onto the ceiling line
                b.vy = new_vy

            # --- side walls ----------------------------------------------
            if b.x - r <= 0:
                b.x = r
                b.vx = abs(b.vx) * e
            elif b.x + r >= W:
                b.x = W - r
                b.vx = -abs(b.vx) * e

            b.trail.append((b.x, b.y))

        self.tick += 1
        if self.tick % GRAPH_STRIDE == 0:
            t = self.time
            for b, h in zip(self.balls, self.history):
                h.append((t, self.height_of(b)))


# --------------------------------------------------------------------------
# Simulation view
# --------------------------------------------------------------------------
class SimView(QWidget):
    def __init__(self, world, theme):
        super().__init__()
        self.world = world
        self.t = theme
        self.show_trails = True
        self.paused = True
        self.setMinimumSize(260, 200)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_theme(self, theme):
        self.t = theme
        self.update()

    def paintEvent(self, _):
        t, wd = self.t, self.world
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pad = 2
        s = min((self.width() - 2 * pad) / wd.W, (self.height() - 2 * pad) / wd.H)
        aw, ah = wd.W * s, wd.H * s
        ox, oy = (self.width() - aw) / 2, (self.height() - ah) / 2

        # arena background
        p.setPen(QPen(QColor(t["border"]), 1))
        p.setBrush(QColor(t["arena"]))
        p.drawRoundedRect(QRectF(ox, oy, aw, ah), 14, 14)

        p.save()
        p.translate(ox, oy)
        p.scale(s, s)
        from PyQt6.QtGui import QPainterPath
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, wd.W, wd.H), 14 / s, 14 / s)
        p.setClipPath(clip)

        # grid + height ruler
        grid_pen = QPen(QColor(t["grid"]), 1 / s)
        p.setPen(grid_pen)
        for gx in range(0, int(wd.W) + 1, 50):
            p.drawLine(QPointF(gx, 0), QPointF(gx, wd.H))
        for gy in range(0, int(wd.H) + 1, 50):
            p.drawLine(QPointF(0, wd.H - gy), QPointF(wd.W, wd.H - gy))
        p.setPen(QColor(t["muted"]))
        f = QFont(self.font())
        f.setPixelSize(max(8, int(11)))
        p.setFont(f)
        for h in range(100, int(wd.H), 100):
            p.drawText(QPointF(6, wd.H - h - 4), f"{h}")

        # floor
        p.setPen(QPen(QColor(t["floor"]), 3))
        p.drawLine(QPointF(0, wd.H - 1.5), QPointF(wd.W, wd.H - 1.5))

        p.setPen(Qt.PenStyle.NoPen)
        # shadows
        for b in wd.balls:
            hb = max(0.0, wd.height_of(b))
            k = max(0.0, 1.0 - hb / wd.H)
            c = QColor(b.color)
            c.setAlpha(int(25 + 70 * k))
            p.setBrush(c)
            wsh = b.r * (0.8 + 1.2 * k)
            p.drawEllipse(QPointF(b.x, wd.H - 3), wsh, 3 + 2 * k)

        # trails
        if self.show_trails:
            for b in wd.balls:
                pts = list(b.trail)
                n = len(pts)
                for i in range(1, n):
                    f_ = i / n
                    c = QColor(b.color)
                    c.setAlpha(int(20 + 170 * f_ * f_))
                    pen = QPen(c, max(1.0, b.r * 1.1 * f_))
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    p.setPen(pen)
                    p.drawLine(QPointF(*pts[i - 1]), QPointF(*pts[i]))
            p.setPen(Qt.PenStyle.NoPen)

        # balls
        for b in wd.balls:
            glow = QColor(b.color)
            glow.setAlpha(45)
            p.setBrush(glow)
            p.drawEllipse(QPointF(b.x, b.y), b.r * 1.6, b.r * 1.6)
            grad = QRadialGradient(QPointF(b.x - b.r * 0.35, b.y - b.r * 0.4), b.r * 1.5)
            grad.setColorAt(0.0, b.color.lighter(170))
            grad.setColorAt(0.45, b.color)
            grad.setColorAt(1.0, b.color.darker(165))
            p.setBrush(grad)
            p.drawEllipse(QPointF(b.x, b.y), b.r, b.r)
        p.restore()

        if self.paused:
            p.setPen(QColor(t["muted"]))
            f2 = QFont(self.font())
            f2.setPixelSize(12)
            f2.setBold(True)
            p.setFont(f2)
            p.drawText(QPointF(ox + 14, oy + 24), "PAUSED  -  press Start")
        p.end()


# --------------------------------------------------------------------------
# Live Height-vs-Time graph
# --------------------------------------------------------------------------
class PlotView(QWidget):
    def __init__(self, world, theme):
        super().__init__()
        self.world = world
        self.t = theme
        self.ymax = 400.0
        self.setMinimumHeight(180)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_theme(self, theme):
        self.t = theme
        self.update()

    def set_ymax(self, drop_height):
        self.ymax = max(drop_height, 40.0) * 1.1
        self.update()

    def paintEvent(self, _):
        t, wd = self.t, self.world
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QPen(QColor(t["border"]), 1))
        p.setBrush(QColor(t["panel"]))
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 14, 14)

        left, right, top, bottom = 56, 18, 38, 34
        pw, ph = w - left - right, h - top - bottom
        if pw < 20 or ph < 20:
            p.end()
            return

        f = QFont(self.font())
        f.setPixelSize(11)
        p.setFont(f)

        # title
        tf = QFont(f)
        tf.setPixelSize(13)
        tf.setBold(True)
        p.setFont(tf)
        p.setPen(QColor(t["text"]))
        p.drawText(QPointF(left, 24), "Height vs. Time")
        p.setFont(f)

        # legend (only for a manageable count)
        n = len(wd.balls)
        if 0 < n <= 10:
            x = w - right
            for i in range(n - 1, -1, -1):
                label = f"Ball {i + 1}"
                tw = p.fontMetrics().horizontalAdvance(label)
                x -= tw
                p.setPen(QColor(t["muted"]))
                p.drawText(QPointF(x, 24), label)
                x -= 12
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(wd.balls[i].color)
                p.drawEllipse(QPointF(x + 4, 20), 4, 4)
                x -= 10
        else:
            lbl = f"{n} balls"
            p.setPen(QColor(t["muted"]))
            p.drawText(QPointF(w - right - p.fontMetrics().horizontalAdvance(lbl), 24), lbl)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t["plot"]))
        p.drawRoundedRect(QRectF(left, top, pw, ph), 8, 8)

        tnow = wd.time
        tmax = max(GRAPH_WINDOW_S, tnow)
        tmin = tmax - GRAPH_WINDOW_S
        ymax = self.ymax

        def mx(tt):
            return left + (tt - tmin) / GRAPH_WINDOW_S * pw

        def my(hh):
            return top + ph - (hh / ymax) * ph

        # grid + labels
        for i in range(0, 5):
            yv = ymax * i / 4
            yy = my(yv)
            p.setPen(QPen(QColor(t["border"]), 1))
            p.drawLine(QPointF(left, yy), QPointF(left + pw, yy))
            p.setPen(QColor(t["muted"]))
            p.drawText(QRectF(0, yy - 8, left - 8, 16),
                       Qt.AlignmentFlag.AlignRight.value | Qt.AlignmentFlag.AlignVCenter.value,
                       f"{yv:.0f}")
        for i in range(0, int(GRAPH_WINDOW_S) + 1, 2):
            tv = tmin + i
            xx = mx(tv)
            p.setPen(QPen(QColor(t["border"]), 1))
            p.drawLine(QPointF(xx, top), QPointF(xx, top + ph))
            p.setPen(QColor(t["muted"]))
            p.drawText(QRectF(xx - 24, top + ph + 6, 48, 16),
                       Qt.AlignmentFlag.AlignHCenter.value, f"{tv:.0f}s")

        p.setPen(QPen(QColor(t["floor"]), 1.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(left, top, pw, ph), 8, 8)

        # axis captions
        p.setPen(QColor(t["muted"]))
        p.drawText(QPointF(left + pw - 70, h - 6), "time (s)")
        p.save()
        p.translate(14, top + ph / 2 + 30)
        p.rotate(-90)
        p.drawText(QPointF(0, 0), "height (px)")
        p.restore()

        # curves
        p.setClipRect(QRectF(left, top - 2, pw, ph + 4))
        for b, hist in zip(wd.balls, wd.history):
            pts = [QPointF(mx(tt), my(hh)) for tt, hh in hist]
            if len(pts) > 1:
                area = QPolygonF(pts + [QPointF(pts[-1].x(), my(0)), QPointF(pts[0].x(), my(0))])
                fc = QColor(b.color)
                fc.setAlpha(20)
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(fc)
                p.drawPolygon(area)
            poly = QPolygonF(pts)
            pen = QPen(b.color, 1.8)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(poly)
        p.end()


# --------------------------------------------------------------------------
# Slider + spin box control
# --------------------------------------------------------------------------
class ParamControl(QWidget):
    changed = pyqtSignal(float)

    def __init__(self, title, lo, hi, val, decimals=0, suffix=""):
        super().__init__()
        self.f = 10 ** decimals
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(8)
        self.setMinimumHeight(66)

        row = QHBoxLayout()
        row.addWidget(QLabel(title))
        row.addStretch()
        self.spin = QDoubleSpinBox()
        self.spin.setDecimals(decimals)
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(1.0 / self.f if decimals else 1)
        self.spin.setSuffix(suffix)
        self.spin.setValue(val)
        self.spin.setKeyboardTracking(False)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        row.addWidget(self.spin)
        lay.addLayout(row)

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(round(lo * self.f), round(hi * self.f))
        self.slider.setValue(round(val * self.f))
        self.slider.setFixedHeight(28)
        lay.addWidget(self.slider)

        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)

    def value(self):
        return self.spin.value()

    def _from_slider(self, v):
        val = v / self.f
        self.spin.blockSignals(True)
        self.spin.setValue(val)
        self.spin.blockSignals(False)
        self.changed.emit(val)

    def _from_spin(self, v):
        self.slider.blockSignals(True)
        self.slider.setValue(round(v * self.f))
        self.slider.blockSignals(False)
        self.changed.emit(v)



# --------------------------------------------------------------------------
# Start screen
# --------------------------------------------------------------------------
class WelcomePage(QWidget):
    play = pyqtSignal()
    exit_app = pyqtSignal()

    def __init__(self, theme):
        super().__init__()
        self.t = theme
        rng = random.Random(11)
        # decorative balls: [x (0..1), height px, vy, vx per tick, radius, colour]
        self.deco = []
        for i in range(10):
            hue = (i * 0.618033988749895) % 1.0
            self.deco.append([rng.random(), rng.uniform(0, 250), rng.uniform(0, 12),
                              rng.choice([-1, 1]) * rng.uniform(0.0006, 0.0018),
                              rng.uniform(14, 26), QColor.fromHsvF(hue, 0.7, 1.0)])
        self.anim = QTimer(self)
        self.anim.setInterval(16)
        self.anim.timeout.connect(self._tick)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        outer.addStretch(1)

        hero = QFrame()
        hero.setObjectName("hero")
        hero.setMaximumWidth(520)
        self.hero_lay = None
        lay = QVBoxLayout(hero)
        lay.setContentsMargins(40, 36, 40, 36)
        lay.setSpacing(14)
        self.hero_lay = lay

        title = QLabel("Bouncing Ball\nPhysics Playground")
        title.setObjectName("heroTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = title
        self._small = None
        sub = QLabel("Visualize the concepts")
        sub.setObjectName("heroSub")
        sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        lay.addWidget(sub)
        lay.addSpacing(12)

        play = QPushButton("Play")
        play.setObjectName("launch")
        play.setCursor(Qt.CursorShape.PointingHandCursor)
        play.clicked.connect(self.play.emit)
        quit_btn = QPushButton("Exit")
        quit_btn.setObjectName("ghost")
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.clicked.connect(self.exit_app.emit)
        lay.addWidget(play)
        lay.addWidget(quit_btn)

        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(hero, 100)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)

    def set_theme(self, theme):
        self.t = theme
        self.update()

    def resizeEvent(self, e):
        small = self.width() < 560
        if small != self._small:
            self._small = small
            self.title.setStyleSheet("font-size: 24px;" if small else "")
            m = 22 if small else 40
            self.hero_lay.setContentsMargins(m, 30 if small else 36, m, 30 if small else 36)
        super().resizeEvent(e)

    def showEvent(self, e):
        self.anim.start()
        super().showEvent(e)

    def hideEvent(self, e):
        self.anim.stop()
        super().hideEvent(e)

    def _tick(self):
        for b in self.deco:
            b[1] += b[2]
            b[2] -= 0.6
            b[0] += b[3]
            if b[0] < 0.02 or b[0] > 0.98:
                b[3] = -b[3]
            if b[1] <= 0:
                b[1] = 0
                b[2] = random.uniform(12, 22)
        self.update()

    def paintEvent(self, _):
        t = self.t
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, 0, h)
        g.setColorAt(0.0, QColor(t["bg"]))
        g.setColorAt(1.0, QColor(t["panel"]))
        p.fillRect(self.rect(), g)
        floor = h - 28
        p.setPen(QPen(QColor(t["floor"]), 3))
        p.drawLine(0, floor, w, floor)
        p.setPen(Qt.PenStyle.NoPen)
        for x, hh, _vy, _vx, r, col in self.deco:
            cx, cy = x * w, floor - r - hh
            glow = QColor(col)
            glow.setAlpha(40)
            p.setBrush(glow)
            p.drawEllipse(QPointF(cx, cy), r * 1.6, r * 1.6)
            grad = QRadialGradient(QPointF(cx - r * 0.35, cy - r * 0.4), r * 1.5)
            grad.setColorAt(0.0, col.lighter(170))
            grad.setColorAt(0.45, col)
            grad.setColorAt(1.0, col.darker(165))
            p.setBrush(grad)
            p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bouncing Ball Physics Playground")
        geo = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1600, int(geo.width() * 0.94)), min(1000, int(geo.height() * 0.94)))
        self.setMinimumSize(340, 520)

        self.theme_name = "dark"
        self.theme = THEMES["dark"]
        self.world = World()
        self.running = False
        self.accum = 0.0
        self.last_time = time.perf_counter()
        self.frames = 0
        self.fps = 0.0
        self.fps_stamp = self.last_time
        self.frame_counter = 0

        root = QWidget()
        root.setObjectName("root")
        self.stack = QStackedWidget()
        self.setCentralWidget(self.stack)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(16, 16, 16, 16)
        outer.setSpacing(16)

        self.outer = outer
        self.sidebar = self._build_sidebar()
        outer.addWidget(self.sidebar)

        self.sim = SimView(self.world, self.theme)
        self.plot = PlotView(self.world, self.theme)
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(10)
        split.addWidget(self.sim)
        split.addWidget(self.plot)
        split.setStretchFactor(0, 5)
        split.setStretchFactor(1, 3)
        self.split = split
        outer.addWidget(split, 1)

        self.welcome = WelcomePage(self.theme)
        self.welcome.play.connect(self._launch)
        self.welcome.exit_app.connect(self.close)
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(root)
        self.stack.setCurrentWidget(self.welcome)

        self._rebuild_world()
        self._apply_theme()
        self._update_buttons()
        self._compact = None
        self._apply_layout(self.width() < COMPACT_WIDTH)

        # ~60 FPS game loop
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._frame)
        self.timer.start()

    # ---- UI construction -------------------------------------------------
    def _build_sidebar(self):
        card = QFrame()
        card.setObjectName("card")
        card.setMinimumWidth(270)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(20, 20, 20, 20)
        lay.setSpacing(16)

        title = QLabel("Physics Playground")
        title.setObjectName("title")
        sub = QLabel("Bouncing balls, gravity & energy loss")
        sub.setObjectName("subtitle")
        lay.addWidget(title)
        lay.addWidget(sub)

        lay.addSpacing(4)
        sec = QLabel("PLAYBACK")
        sec.setObjectName("section")
        lay.addWidget(sec)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.btn_start = QPushButton("Start")
        self.btn_start.setObjectName("primary")
        self.btn_pause = QPushButton("Pause")
        self.btn_reset = QPushButton("Reset")
        self.btn_reset.setObjectName("danger")
        for b in (self.btn_start, self.btn_pause, self.btn_reset):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            row.addWidget(b)
        lay.addLayout(row)
        self.btn_start.clicked.connect(self.start)
        self.btn_pause.clicked.connect(self.pause)
        self.btn_reset.clicked.connect(self.reset)

        lay.addSpacing(4)
        sec2 = QLabel("PARAMETERS")
        sec2.setObjectName("section")
        lay.addWidget(sec2)

        self.c_balls = ParamControl("Number of balls", 1, 30, 5, 0)
        self.c_grav = ParamControl("Gravity", 0.05, 3.0, 0.5, 2, " px/tick²")
        self.c_rest = ParamControl("Restitution", 0.0, 1.0, 0.85, 2)
        self.c_drop = ParamControl("Initial drop height", 20, 520, 400, 0, " px")
        self.c_speed = ParamControl("Simulation speed", 0.1, 4.0, 1.0, 2, "×")
        for c in (self.c_balls, self.c_grav, self.c_rest, self.c_drop, self.c_speed):
            lay.addWidget(c)

        self.c_balls.changed.connect(lambda _: self._rebuild_world())
        self.c_drop.changed.connect(lambda _: self._rebuild_world())
        self.c_grav.changed.connect(self._params_changed)
        self.c_rest.changed.connect(self._params_changed)
        self._params_changed()

        self.chk_alive = QCheckBox("Keep balls alive (energy floor)")
        self.chk_alive.setChecked(True)
        self.chk_alive.toggled.connect(self._params_changed)
        self.chk_exact = QCheckBox("Energy-exact bounce (e = 1 never decays)")
        self.chk_exact.setChecked(True)
        self.chk_exact.toggled.connect(self._params_changed)
        self.chk_trails = QCheckBox("Show fading trails")
        self.chk_trails.setChecked(True)
        self.chk_trails.toggled.connect(self._trails_toggled)
        lay.addWidget(self.chk_alive)
        lay.addWidget(self.chk_exact)
        lay.addWidget(self.chk_trails)

        lay.addStretch()

        self.lbl_stats = QLabel()
        self.lbl_stats.setObjectName("stat")
        lay.addWidget(self.lbl_stats)

        self.btn_home = QPushButton("\u2190 Start screen")
        self.btn_home.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_home.clicked.connect(self._go_home)
        lay.addWidget(self.btn_home)

        self.btn_theme = QPushButton("Switch to light theme")
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.clicked.connect(self._toggle_theme)
        lay.addWidget(self.btn_theme)

        scroll = QScrollArea()
        scroll.setWidget(card)
        scroll.setWidgetResizable(True)
        scroll.setFixedWidth(362)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.viewport().setObjectName("vp")
        return scroll

    # ---- Controls --------------------------------------------------------
    def _params_changed(self, *_):
        self.world.gravity = self.c_grav.value()
        self.world.restitution = self.c_rest.value()
        self.world.keep_alive = self.chk_alive.isChecked() if hasattr(self, "chk_alive") else True
        self.world.exact = self.chk_exact.isChecked() if hasattr(self, "chk_exact") else True

    def _trails_toggled(self, on):
        self.sim.show_trails = on
        self.sim.update()

    def _rebuild_world(self):
        """Create balls from the current n / drop-height settings."""
        self.world.reset(int(self.c_balls.value()), self.c_drop.value())
        self.plot.set_ymax(self.world.drop_height)
        self.accum = 0.0
        self.sim.update()
        self.plot.update()
        self._update_stats()

    def _launch(self):
        self.stack.setCurrentIndex(1)
        self.reset()
        self.start()

    def _apply_layout(self, compact):
        """Desktop: sidebar left. Phone/narrow window: simulation + graph on top, controls below."""
        if compact != self._compact:
            self._compact = compact
            self.outer.removeWidget(self.sidebar)
            self.outer.removeWidget(self.split)
            if compact:
                self.outer.setDirection(QBoxLayout.Direction.TopToBottom)
                self.outer.setContentsMargins(8, 8, 8, 8)
                self.outer.setSpacing(8)
                self.sidebar.setMinimumWidth(0)
                self.sidebar.setMaximumWidth(16777215)
                self.outer.addWidget(self.split, 1)
                self.outer.addWidget(self.sidebar)
            else:
                self.outer.setDirection(QBoxLayout.Direction.LeftToRight)
                self.outer.setContentsMargins(16, 16, 16, 16)
                self.outer.setSpacing(16)
                self.sidebar.setMinimumHeight(0)
                self.sidebar.setMaximumHeight(16777215)
                self.sidebar.setFixedWidth(362)
                self.outer.addWidget(self.sidebar)
                self.outer.addWidget(self.split, 1)
        if compact:
            self.sidebar.setFixedHeight(max(200, int(self.height() * 0.42)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "_compact"):
            self._apply_layout(self.width() < COMPACT_WIDTH)

    def _go_home(self):
        self.pause()
        self.stack.setCurrentWidget(self.welcome)

    def start(self):
        self.running = True
        self.last_time = time.perf_counter()
        self._update_buttons()

    def pause(self):
        self.running = False
        self._update_buttons()

    def reset(self):
        self.running = False
        self._rebuild_world()
        self._update_buttons()

    def _update_buttons(self):
        self.btn_start.setEnabled(not self.running)
        self.btn_pause.setEnabled(self.running)
        self.sim.paused = not self.running
        self.sim.update()

    def _toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.theme = THEMES[self.theme_name]
        self.btn_theme.setText("Switch to dark theme" if self.theme_name == "light"
                               else "Switch to light theme")
        self._apply_theme()

    def _apply_theme(self):
        self.setStyleSheet(make_qss(self.theme))
        self.sim.set_theme(self.theme)
        self.plot.set_theme(self.theme)
        self.welcome.set_theme(self.theme)

    def _update_stats(self):
        w = self.world
        self.lbl_stats.setText(
            f"t = {w.time:6.2f} s    bounces: {w.bounces}    {self.fps:4.0f} FPS")

    # ---- Game loop -------------------------------------------------------
    def _frame(self):
        now = time.perf_counter()
        dt = min(now - self.last_time, 0.1)
        self.last_time = now
        stepped = False

        if self.running:
            self.accum += dt * TICKS_PER_SECOND * self.c_speed.value()
            n = 0
            while self.accum >= 1.0 and n < MAX_TICKS_PER_FRAME:
                self.world.step()
                self.accum -= 1.0
                n += 1
                stepped = True
            if n == MAX_TICKS_PER_FRAME:
                self.accum = 0.0

        if stepped:
            self.sim.update()
            self.frame_counter += 1
            if self.frame_counter % 2 == 0:      # graph at ~30 FPS is plenty
                self.plot.update()

        self.frames += 1
        if now - self.fps_stamp >= 0.5:
            self.fps = self.frames / (now - self.fps_stamp)
            self.frames = 0
            self.fps_stamp = now
            self._update_stats()


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()