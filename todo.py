"""Daily Todo - a small always-on-top desktop widget.

Data lives next to this file:
    tasks.txt    the live list      kind|id|created|done|parent|title
    history.txt  completion log     date|kind|id|title

Run with:  py todo.py
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSequentialAnimationGroup,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(APP_DIR, "tasks.txt")
HISTORY_FILE = os.path.join(APP_DIR, "history.txt")
SETTINGS_FILE = os.path.join(APP_DIR, "settings.json")

ROW_HEIGHT = 38
ROW_STEP = ROW_HEIGHT + 1
CARD_RADIUS = 14
DRAG_THRESHOLD = 5
INDENT = 24


# ------------------------------------------------------------------ theme ---
class Theme:
    def __init__(self, **kw):
        self.__dict__.update(kw)


DARK = Theme(
    name="dark",
    bg=QColor("#16181D"),
    bg_top=QColor("#1B1E25"),
    border=QColor("#2A2F3A"),
    text=QColor("#E6E8EC"),
    muted=QColor("#767E8E"),
    faint=QColor("#454C5A"),
    accent=QColor("#34D399"),
    amber=QColor("#F5A524"),
    blue=QColor("#60A5FA"),
    check=QColor("#0E1116"),
    row_hover=QColor(255, 255, 255, 10),
    row_lift=QColor("#242833"),
    track=QColor(255, 255, 255, 16),
    shadow=QColor(0, 0, 0, 165),
    input_bg="rgba(255,255,255,0.05)",
    input_bg_focus="rgba(255,255,255,0.075)",
    icon_hover="rgba(255,255,255,0.07)",
    scroll="rgba(255,255,255,0.13)",
    scroll_hover="rgba(255,255,255,0.24)",
    chip_bg="rgba(255,255,255,0.06)",
    chip_bg_hover="rgba(255,255,255,0.11)",
    chip_border="rgba(255,255,255,0.10)",
    daily_bg="rgba(96,165,250,0.16)",
    daily_bg_hover="rgba(96,165,250,0.26)",
    daily_border="rgba(96,165,250,0.35)",
    hist_rule="rgba(255,255,255,0.07)",
)

LIGHT = Theme(
    name="light",
    bg=QColor("#F4F5F8"),
    bg_top=QColor("#FFFFFF"),
    border=QColor("#DFE3EA"),
    text=QColor("#1B1F27"),
    muted=QColor("#6B7280"),
    faint=QColor("#AEB5C2"),
    accent=QColor("#10B981"),
    amber=QColor("#C2740A"),
    blue=QColor("#3B82F6"),
    check=QColor("#FFFFFF"),
    row_hover=QColor(0, 0, 0, 12),
    row_lift=QColor("#FFFFFF"),
    track=QColor(0, 0, 0, 26),
    shadow=QColor(90, 100, 120, 90),
    input_bg="rgba(0,0,0,0.045)",
    input_bg_focus="rgba(0,0,0,0.02)",
    icon_hover="rgba(0,0,0,0.06)",
    scroll="rgba(0,0,0,0.16)",
    scroll_hover="rgba(0,0,0,0.28)",
    chip_bg="rgba(0,0,0,0.05)",
    chip_bg_hover="rgba(0,0,0,0.09)",
    chip_border="rgba(0,0,0,0.09)",
    daily_bg="rgba(59,130,246,0.12)",
    daily_bg_hover="rgba(59,130,246,0.20)",
    daily_border="rgba(59,130,246,0.32)",
    hist_rule="rgba(0,0,0,0.07)",
)

T = DARK


def set_theme(name: str) -> None:
    global T
    T = LIGHT if name == "light" else DARK


def lerp_color(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


# ------------------------------------------------------------------ model ---
@dataclass
class Task:
    kind: str  # "daily" | "once"
    tid: str
    created: date
    done: date | None
    title: str
    parent: str | None = None  # tid of the task this is indented under

    def checked(self, today: date) -> bool:
        """Daily tasks are ticked for the day; a one-off stays ticked once done."""
        if self.kind == "daily":
            return self.done == today
        return self.done is not None

    def visible(self, today: date) -> bool:
        """Daily tasks always show. One-off tasks show until the day after they're done."""
        if self.kind == "daily":
            return True
        return self.done is None or self.done == today

    def overdue_days(self, today: date) -> int:
        if self.kind == "once" and self.done is None and self.created < today:
            return (today - self.created).days
        return 0

    def to_line(self) -> str:
        done = self.done.isoformat() if self.done else ""
        return f"{self.kind}|{self.tid}|{self.created.isoformat()}|{done}|{self.parent or ''}|{clean(self.title)}"


def clean(text: str) -> str:
    return text.replace("|", "/").replace("\n", " ").strip()


HEADER = (
    "# Daily Todo store. One task per line: kind|id|created|done|parent|title\n"
    "# kind   : daily (repeats every day) or once (single task)\n"
    "# done   : for 'once', the day it was completed; for 'daily', the last day\n"
    "#          it was completed. Empty means not done.\n"
    "# parent : id of the task this one is indented under. Empty for top level.\n"
    "#          A task with subtasks is done when all of them are.\n"
    "# Line order is your priority order - drag rows in the app to change it.\n"
    "# Safe to edit by hand while the app is closed.\n"
)

HISTORY_HEADER = (
    "# Daily Todo completion log, append-only: date|kind|id|title\n"
    "# One line each time a task is ticked. Unticking removes the line again.\n"
)


def load_tasks() -> list[Task]:
    if not os.path.exists(DATA_FILE):
        return []
    tasks: list[Task] = []
    with open(DATA_FILE, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|", 5)
            if len(parts) == 5:  # written before subtasks existed
                parts.insert(4, "")
            if len(parts) != 6:
                continue
            kind, tid, created, done, parent, title = parts
            if kind not in ("daily", "once") or not title.strip():
                continue
            try:
                created_d = date.fromisoformat(created)
                done_d = date.fromisoformat(done) if done else None
            except ValueError:
                continue
            tasks.append(Task(kind, tid, created_d, done_d, title, parent or None))
    # one level deep only: anything pointing at a missing or nested parent goes top level
    roots = {t.tid for t in tasks if t.parent is None}
    for t in tasks:
        if t.parent is not None and t.parent not in roots:
            t.parent = None
    return tasks


def _write_atomic(path: str, text: str) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def save_tasks(tasks: list[Task]) -> None:
    _write_atomic(DATA_FILE, HEADER + "".join(t.to_line() + "\n" for t in tasks))


# ---------------------------------------------------------------- history ---
@dataclass
class Entry:
    day: date
    kind: str
    tid: str
    title: str

    def to_line(self) -> str:
        return f"{self.day.isoformat()}|{self.kind}|{self.tid}|{clean(self.title)}"


def load_history() -> list[Entry]:
    if not os.path.exists(HISTORY_FILE):
        return []
    out: list[Entry] = []
    with open(HISTORY_FILE, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split("|", 3)
            if len(parts) != 4:
                continue
            day, kind, tid, title = parts
            try:
                out.append(Entry(date.fromisoformat(day), kind, tid, title))
            except ValueError:
                continue
    return out


def save_history(entries: list[Entry]) -> None:
    _write_atomic(HISTORY_FILE, HISTORY_HEADER + "".join(e.to_line() + "\n" for e in entries))


def append_history(task: Task, day: date) -> None:
    if not os.path.exists(HISTORY_FILE):
        save_history([])
    with open(HISTORY_FILE, "a", encoding="utf-8") as fh:
        fh.write(Entry(day, task.kind, task.tid, task.title).to_line() + "\n")


def remove_history(task: Task, day: date) -> None:
    """Drop the most recent log line for this task on this day (an untick)."""
    entries = load_history()
    for i in range(len(entries) - 1, -1, -1):
        if entries[i].tid == task.tid and entries[i].day == day:
            del entries[i]
            save_history(entries)
            return


def seed_history(tasks: list[Task]) -> None:
    """First run after the history feature landed: recover what tasks.txt knows."""
    if os.path.exists(HISTORY_FILE):
        return
    seeded = [
        Entry(t.done, t.kind, t.tid, t.title)
        for t in tasks
        if t.done is not None
    ]
    seeded.sort(key=lambda e: e.day)
    save_history(seeded)


def load_settings() -> dict:
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_settings(data: dict) -> None:
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    except OSError:
        pass


# ---------------------------------------------------------------- tickbox ---
class TickBox(QWidget):
    """Circle that fills, pops and draws a checkmark stroke when ticked."""

    SIZE = 21

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.SIZE, self.SIZE)
        self._fill = 0.0
        self._stroke = 0.0
        self._pop = 1.0
        self._burst = 0.0
        self._anim = None

    def _get_fill(self):
        return self._fill

    def _set_fill(self, v):
        self._fill = v
        self.update()

    def _get_stroke(self):
        return self._stroke

    def _set_stroke(self, v):
        self._stroke = v
        self.update()

    def _get_pop(self):
        return self._pop

    def _set_pop(self, v):
        self._pop = v
        self.update()

    def _get_burst(self):
        return self._burst

    def _set_burst(self, v):
        self._burst = v
        self.update()

    fill = Property(float, _get_fill, _set_fill)
    stroke = Property(float, _get_stroke, _set_stroke)
    pop = Property(float, _get_pop, _set_pop)
    burst = Property(float, _get_burst, _set_burst)

    def set_checked_instantly(self, checked: bool) -> None:
        self._anim = None
        self._fill = 1.0 if checked else 0.0
        self._stroke = 1.0 if checked else 0.0
        self._pop = 1.0
        self._burst = 0.0
        self.update()

    def animate(self, checked: bool) -> None:
        self._anim = self._build_check_anim() if checked else self._build_uncheck_anim()
        self._anim.start()

    def _build_check_anim(self) -> QParallelAnimationGroup:
        group = QParallelAnimationGroup(self)

        fill = QPropertyAnimation(self, b"fill", self)
        fill.setDuration(260)
        fill.setStartValue(0.0)
        fill.setEndValue(1.0)
        fill.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(fill)

        # squash-and-stretch pop
        pop = QSequentialAnimationGroup(self)
        up = QPropertyAnimation(self, b"pop", self)
        up.setDuration(130)
        up.setStartValue(1.0)
        up.setEndValue(1.22)
        up.setEasingCurve(QEasingCurve.OutQuad)
        down = QPropertyAnimation(self, b"pop", self)
        down.setDuration(280)
        down.setStartValue(1.22)
        down.setEndValue(1.0)
        down.setEasingCurve(QEasingCurve.OutBack)
        pop.addAnimation(up)
        pop.addAnimation(down)
        group.addAnimation(pop)

        # checkmark draws itself in, just after the fill starts
        stroke_seq = QSequentialAnimationGroup(self)
        stroke_seq.addPause(70)
        stroke = QPropertyAnimation(self, b"stroke", self)
        stroke.setDuration(230)
        stroke.setStartValue(0.0)
        stroke.setEndValue(1.0)
        stroke.setEasingCurve(QEasingCurve.OutCubic)
        stroke_seq.addAnimation(stroke)
        group.addAnimation(stroke_seq)

        # expanding ring that fades out
        burst = QPropertyAnimation(self, b"burst", self)
        burst.setDuration(480)
        burst.setStartValue(0.0)
        burst.setEndValue(1.0)
        burst.setEasingCurve(QEasingCurve.OutQuad)
        group.addAnimation(burst)
        return group

    def _build_uncheck_anim(self) -> QParallelAnimationGroup:
        group = QParallelAnimationGroup(self)
        for name, dur in ((b"stroke", 110), (b"fill", 160)):
            anim = QPropertyAnimation(self, name, self)
            anim.setDuration(dur)
            anim.setStartValue(1.0)
            anim.setEndValue(0.0)
            anim.setEasingCurve(QEasingCurve.InCubic)
            group.addAnimation(anim)
        reset = QPropertyAnimation(self, b"burst", self)
        reset.setDuration(1)
        reset.setEndValue(0.0)
        group.addAnimation(reset)
        return group

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = QPointF(self.width() / 2, self.height() / 2)
        r = (self.SIZE / 2 - 2.2) * self._pop

        if 0.0 < self._burst < 1.0:
            ring = T.accent.lighter(110)
            ring.setAlphaF(0.55 * (1.0 - self._burst))
            p.setPen(QPen(ring, 2.0 * (1.0 - self._burst) + 0.4))
            p.setBrush(Qt.NoBrush)
            br = r + self._burst * 9.0
            p.drawEllipse(c, br, br)

        p.setPen(QPen(lerp_color(T.faint, T.accent, self._fill), 1.6))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(c, r, r)

        if self._fill > 0:
            body = QColor(T.accent)
            body.setAlphaF(min(1.0, self._fill))
            p.setPen(Qt.NoPen)
            p.setBrush(body)
            p.drawEllipse(c, r * self._fill, r * self._fill)

        if self._stroke > 0:
            s = self.SIZE / 21.0
            pts = [QPointF(6.0 * s, 11.0 * s), QPointF(9.1 * s, 14.3 * s), QPointF(15.2 * s, 7.0 * s)]
            # scale around centre so the tick pops with the circle
            pts = [QPointF(c.x() + (pt.x() - c.x()) * self._pop, c.y() + (pt.y() - c.y()) * self._pop) for pt in pts]
            l1 = ((pts[1].x() - pts[0].x()) ** 2 + (pts[1].y() - pts[0].y()) ** 2) ** 0.5
            l2 = ((pts[2].x() - pts[1].x()) ** 2 + (pts[2].y() - pts[1].y()) ** 2) ** 0.5
            d = self._stroke * (l1 + l2)
            path = QPainterPath(pts[0])
            if d <= l1:
                t = d / l1
                path.lineTo(pts[0].x() + (pts[1].x() - pts[0].x()) * t, pts[0].y() + (pts[1].y() - pts[0].y()) * t)
            else:
                path.lineTo(pts[1])
                t = (d - l1) / l2
                path.lineTo(pts[1].x() + (pts[2].x() - pts[1].x()) * t, pts[1].y() + (pts[2].y() - pts[1].y()) * t)
            pen = QPen(T.check, 2.3)
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)


# ------------------------------------------------------------- task label ---
class TaskLabel(QWidget):
    """Elided task text with an animated strikethrough sweep."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self._text = text
        self._strike = 0.0
        self._group = False
        self._anim = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        f = QFont(self.font())
        f.setPointSizeF(10.0)
        self.setFont(f)

    def set_group(self, group: bool) -> None:
        """A task with subtasks: bold, and it turns green instead of striking through."""
        if group == self._group:
            return
        self._group = group
        f = QFont(self.font())
        f.setWeight(QFont.DemiBold if group else QFont.Normal)
        self.setFont(f)
        self.update()

    def _get_strike(self):
        return self._strike

    def _set_strike(self, v):
        self._strike = v
        self.update()

    strike = Property(float, _get_strike, _set_strike)

    def set_struck_instantly(self, struck: bool) -> None:
        self._anim = None
        self._strike = 1.0 if struck else 0.0
        self.update()

    def animate(self, struck: bool) -> None:
        anim = QPropertyAnimation(self, b"strike", self)
        anim.setDuration(320 if struck else 170)
        anim.setStartValue(self._strike)
        anim.setEndValue(1.0 if struck else 0.0)
        anim.setEasingCurve(QEasingCurve.OutCubic if struck else QEasingCurve.InCubic)
        self._anim = anim
        anim.start()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        fm = QFontMetrics(self.font())
        text = fm.elidedText(self._text, Qt.ElideRight, self.width())
        p.setPen(lerp_color(T.text, T.accent if self._group else T.faint, self._strike))
        p.setFont(self.font())
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, text)

        if self._strike > 0 and not self._group:
            w = min(fm.horizontalAdvance(text), self.width())
            y = self.height() / 2 + 0.5
            pen = QPen(lerp_color(T.text, T.faint, self._strike * 0.7), 1.4)
            pen.setCapStyle(Qt.RoundCap)
            p.setPen(pen)
            p.drawLine(QPointF(0, y), QPointF(w * self._strike, y))


# --------------------------------------------------------------- task row ---
class TaskRow(QWidget):
    def __init__(self, task: Task, today: date, on_toggle, on_delete, depth: int = 0, parent=None):
        super().__init__(parent)
        self.task = task
        self.today = today
        self.on_toggle = on_toggle
        self.on_delete = on_delete
        self.depth = depth  # 0 top level, 1 indented under the row above
        self.progress: tuple[int, int] | None = None  # (done, total) when it has subtasks
        self._shown_done: bool | None = None
        self._hover = False
        self._dragging = False
        self._press_pos = None
        self._moved = False
        self._anim = None
        self._pos_anim = None
        self.setFixedHeight(ROW_HEIGHT)
        self.setCursor(Qt.PointingHandCursor)

        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 6, 0)
        row.setSpacing(9)

        self.tick = TickBox(self)
        self.tick.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row.addWidget(self.tick)

        self.label = TaskLabel(task.title, self)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        row.addWidget(self.label, 1)

        self.badge = QLabel(self)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        bf = QFont(self.badge.font())
        bf.setPointSizeF(7.6)
        bf.setWeight(QFont.DemiBold)
        self.badge.setFont(bf)
        row.addWidget(self.badge)

        self.delete_btn = QPushButton("×", self)
        self.delete_btn.setFixedSize(20, 20)
        self.delete_btn.setCursor(Qt.PointingHandCursor)
        self.delete_btn.setToolTip("Delete task")
        self.delete_btn.clicked.connect(lambda: self.on_delete(self))
        self.delete_btn.hide()
        row.addWidget(self.delete_btn)

        self.restyle()
        self.refresh_state(animate=False)

    # -- state ------------------------------------------------------------
    def restyle(self) -> None:
        self.delete_btn.setStyleSheet(
            f"QPushButton {{ border: none; background: transparent; color: {T.faint.name()};"
            f" font-size: 15px; }}"
            f"QPushButton:hover {{ color: #F87171; }}"
        )
        self._refresh_badge(self.task.checked(self.today))
        self.tick.update()
        self.label.update()
        self.update()

    def refresh_state(self, animate: bool) -> None:
        """Bring the tick, label and badge in line with the task; only animates real changes."""
        done = self.task.checked(self.today)
        self.label.set_group(self.progress is not None)
        if not animate:
            self.tick.set_checked_instantly(done)
            self.label.set_struck_instantly(done)
        elif done != self._shown_done:
            self.tick.animate(done)
            self.label.animate(done)
        self._shown_done = done
        self._refresh_badge(done)
        self.update()

    def _refresh_badge(self, done: bool) -> None:
        overdue = self.task.overdue_days(self.today)
        if self.progress is not None:
            n, total = self.progress
            colour = T.accent if n == total else T.muted
            self.badge.setText(f"{n}/{total}")
            self.badge.setStyleSheet(f"color: {colour.name()}; background: transparent;")
        elif done:
            self.badge.setText("")
        elif overdue:
            word = "day" if overdue == 1 else "days"
            self.badge.setText(f"{overdue} {word} over")
            self.badge.setStyleSheet(f"color: {T.amber.name()}; background: transparent;")
        elif self.task.kind == "daily":
            self.badge.setText("daily")
            self.badge.setStyleSheet(f"color: {T.blue.darker(115).name()}; background: transparent;")
        else:
            self.badge.setText("")

    # -- interaction -------------------------------------------------------
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
            self._moved = False

    def mouseMoveEvent(self, event):
        if self._press_pos is None:
            return
        delta = event.position().toPoint() - self._press_pos
        if not self._dragging and max(abs(delta.x()), abs(delta.y())) > DRAG_THRESHOLD:
            self._dragging = True
            self._moved = True
            self.delete_btn.hide()
            self.setCursor(Qt.ClosedHandCursor)
            self.parent().begin_drag(self)
        if self._dragging:
            self.parent().drag_to(self, self.x() + delta.x(), self.y() + delta.y())

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        was_dragging = self._dragging
        self._dragging = False
        self._press_pos = None
        self.setCursor(Qt.PointingHandCursor)
        if was_dragging:
            self.parent().end_drag(self)
        elif not self._moved and self.rect().contains(event.position().toPoint()):
            self.on_toggle(self)

    def enterEvent(self, event):
        self._hover = True
        if not self._dragging:
            self.delete_btn.show()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.delete_btn.hide()
        self.update()
        super().leaveEvent(event)

    # -- animation ---------------------------------------------------------
    def slide_to(self, x: int, y: int, animate: bool) -> None:
        end = QPoint(x, y)
        self.stop_sliding()
        if not animate or not self.isVisible():
            self.move(end)
            return
        if self.pos() == end:
            return
        anim = QPropertyAnimation(self, b"pos", self)
        anim.setDuration(220)
        anim.setStartValue(self.pos())
        anim.setEndValue(end)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        self._pos_anim = anim
        anim.start()

    def stop_sliding(self) -> None:
        if self._pos_anim is not None:
            self._pos_anim.stop()
            self._pos_anim = None

    def fade_in(self, x: int, y: int) -> None:
        effect = QGraphicsOpacityEffect(self)
        effect.setOpacity(0.0)
        self.setGraphicsEffect(effect)
        self.move(x, y + 10)

        group = QParallelAnimationGroup(self)
        slide = QPropertyAnimation(self, b"pos", self)
        slide.setDuration(250)
        slide.setStartValue(QPoint(x, y + 10))
        slide.setEndValue(QPoint(x, y))
        slide.setEasingCurve(QEasingCurve.OutCubic)
        group.addAnimation(slide)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(280)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        group.addAnimation(fade)
        group.finished.connect(lambda: self.setGraphicsEffect(None))
        self._anim = group
        group.start()

    def fade_out(self, done_callback) -> None:
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        group = QParallelAnimationGroup(self)
        fade = QPropertyAnimation(effect, b"opacity", self)
        fade.setDuration(170)
        fade.setStartValue(1.0)
        fade.setEndValue(0.0)
        group.addAnimation(fade)
        slide = QPropertyAnimation(self, b"pos", self)
        slide.setDuration(200)
        slide.setStartValue(self.pos())
        slide.setEndValue(QPoint(self.x() + 24, self.y()))
        slide.setEasingCurve(QEasingCurve.InCubic)
        group.addAnimation(slide)
        group.finished.connect(done_callback)
        self._anim = group
        group.start()

    def set_lifted(self, lifted: bool) -> None:
        if lifted:
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(18)
            shadow.setOffset(0, 4)
            shadow.setColor(T.shadow)
            self.setGraphicsEffect(shadow)
            self.raise_()
        else:
            self.setGraphicsEffect(None)
        self._dragging = lifted
        self.update()

    def paintEvent(self, _event):
        if not self._hover and not self._dragging:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(T.row_lift if self._dragging else T.row_hover)
        if self._dragging:
            p.setPen(QPen(T.border, 1))
        else:
            p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 8, 8)


# ---------------------------------------------------------------- list view --
class ListView(QWidget):
    """Manually positioned rows, so they can be dragged and slide out of the way."""

    def __init__(self, on_reorder, parent=None):
        super().__init__(parent)
        self.on_reorder = on_reorder
        self.rows: list[TaskRow] = []
        self._drag_unit: list[TaskRow] = []  # the dragged row, plus its subtasks if it has any
        self._drag_from: list[tuple[TaskRow, int]] = []

    def _fit(self, row: TaskRow) -> None:
        row.resize(self.width() - row.depth * INDENT, ROW_HEIGHT)

    def reflow(self, animate: bool = True, skip=()) -> None:
        for i, row in enumerate(self.rows):
            self._fit(row)
            if row not in skip:
                row.slide_to(row.depth * INDENT, i * ROW_STEP, animate)
        self.setMinimumHeight(max(0, len(self.rows) * ROW_STEP))

    def resizeEvent(self, event):
        for row in self.rows:
            self._fit(row)
        super().resizeEvent(event)

    def add_row(self, row: TaskRow, index: int, animate: bool) -> None:
        self.rows.insert(index, row)
        row.setParent(self)
        self._fit(row)
        row.show()
        self.reflow(animate=animate, skip=(row,) if animate else ())
        if animate:
            row.fade_in(row.depth * INDENT, index * ROW_STEP)
        else:
            row.move(row.depth * INDENT, index * ROW_STEP)

    def remove_row(self, row: TaskRow) -> None:
        if row in self.rows:
            self.rows.remove(row)
        row.setParent(None)
        row.deleteLater()
        self.reflow(animate=True)

    def clear(self) -> None:
        for row in self.rows:
            row.setParent(None)
            row.deleteLater()
        self.rows = []
        self.setMinimumHeight(0)

    # -- drag reorder / indent ---------------------------------------------
    def begin_drag(self, row: TaskRow) -> None:
        i = self.rows.index(row)
        unit = [row]
        if row.depth == 0:  # a task carries its subtasks with it
            while i + len(unit) < len(self.rows) and self.rows[i + len(unit)].depth == 1:
                unit.append(self.rows[i + len(unit)])
        self._drag_unit = unit
        self._drag_from = [(r, r.depth) for r in self.rows]
        for r in unit:
            r.stop_sliding()
            r.set_lifted(True)

    def drag_to(self, row: TaskRow, x: int, y: int) -> None:
        """y picks the slot; dragging right by half an indent nests it under the task above."""
        unit = self._drag_unit
        if not unit or unit[0] is not row:
            return
        rest = [r for r in self.rows if r not in unit]
        target = max(0, min(len(rest), round(y / ROW_STEP)))
        # only a lone task can nest (one level deep), and only if something is above it
        depth = 1 if len(unit) == 1 and x > INDENT // 2 and target > 0 else 0
        if depth == 0:
            # a top-level task can't land between a task and its subtasks
            target = self._nearest_block_edge(rest, target)

        changed = depth != row.depth
        row.depth = depth
        order = rest[:target] + unit + rest[target:]
        changed |= order != self.rows
        self.rows = order

        y = max(0, min((len(order) - len(unit)) * ROW_STEP, y))
        for k, r in enumerate(unit):
            r.move(r.depth * INDENT, y + k * ROW_STEP)
        if changed:
            self.reflow(animate=True, skip=unit)

    @staticmethod
    def _nearest_block_edge(rest: list[TaskRow], target: int) -> int:
        for dist in range(len(rest) + 1):
            for i in (target - dist, target + dist):
                if 0 <= i <= len(rest) and (i == len(rest) or rest[i].depth == 0):
                    return i
        return len(rest)

    def end_drag(self, row: TaskRow) -> None:
        unit = self._drag_unit
        if not unit or unit[0] is not row:
            return
        self._drag_unit = []
        for r in unit:
            r.set_lifted(False)
        self.reflow(animate=True)
        if [(r, r.depth) for r in self.rows] != self._drag_from:
            self.on_reorder()


# ----------------------------------------------------------- history view ---
class HistoryView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(14, 6, 12, 10)
        self.lay.setSpacing(0)
        self.lay.addStretch(1)

    def rebuild(self, entries: list[Entry], today: date) -> None:
        while self.lay.count():
            item = self.lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not entries:
            empty = QLabel("Nothing completed yet.\nTick something off and it shows up here.")
            empty.setObjectName("emptyLabel")
            empty.setAlignment(Qt.AlignCenter)
            self.lay.addWidget(empty)
            self.lay.addStretch(1)
            return

        summary = QLabel(f"{len(entries)} completed, all time")
        summary.setObjectName("histSummary")
        self.lay.addWidget(summary)

        groups: dict[date, list[Entry]] = {}
        for e in entries:
            groups.setdefault(e.day, []).append(e)

        for day in sorted(groups, reverse=True):
            head = QWidget()
            head_lay = QHBoxLayout(head)
            head_lay.setContentsMargins(0, 12, 0, 4)
            head_lay.setSpacing(6)
            title = QLabel(self._day_text(day, today))
            title.setObjectName("histDate")
            head_lay.addWidget(title)
            head_lay.addStretch(1)
            count = QLabel(str(len(groups[day])))
            count.setObjectName("histCount")
            head_lay.addWidget(count)
            self.lay.addWidget(head)

            rule = QWidget()
            rule.setObjectName("histRule")
            rule.setFixedHeight(1)
            self.lay.addWidget(rule)

            for e in groups[day]:
                item = QLabel(f"·  {e.title}")
                item.setObjectName("histEntry")
                item.setWordWrap(True)
                self.lay.addWidget(item)

        self.lay.addStretch(1)

    @staticmethod
    def _day_text(day: date, today: date) -> str:
        if day == today:
            return "Today"
        if day == today - timedelta(days=1):
            return "Yesterday"
        if day.year == today.year:
            return f"{day.strftime('%a')} {day.day} {day.strftime('%b')}"
        return f"{day.day} {day.strftime('%b %Y')}"


# --------------------------------------------------------- progress strip ---
class ProgressStrip(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(3)
        self._value = 0.0
        self._anim = None

    def _get_value(self):
        return self._value

    def _set_value(self, v):
        self._value = v
        self.update()

    value = Property(float, _get_value, _set_value)

    def set_value(self, v: float, animate: bool = True) -> None:
        v = max(0.0, min(1.0, v))
        if not animate:
            self._value = v
            self.update()
            return
        anim = QPropertyAnimation(self, b"value", self)
        anim.setDuration(420)
        anim.setStartValue(self._value)
        anim.setEndValue(v)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim = anim
        anim.start()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(T.track)
        p.drawRoundedRect(QRectF(0, 0, self.width(), 3), 1.5, 1.5)
        if self._value > 0:
            p.setBrush(T.accent)
            p.drawRoundedRect(QRectF(0, 0, self.width() * self._value, 3), 1.5, 1.5)


# ------------------------------------------------------------- resize grip --
class ResizeGrip(QWidget):
    def __init__(self, window: QWidget, parent=None):
        super().__init__(parent)
        self.window_ref = window
        self.setFixedHeight(10)
        self.setCursor(Qt.SizeVerCursor)
        self._start = None
        self._start_h = 0

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = event.globalPosition().toPoint()
            self._start_h = self.window_ref.height()

    def mouseMoveEvent(self, event):
        if self._start is not None:
            delta = event.globalPosition().toPoint().y() - self._start.y()
            self.window_ref.resize(self.window_ref.width(), max(260, min(900, self._start_h + delta)))

    def mouseReleaseEvent(self, _event):
        self._start = None
        self.window_ref.persist_settings()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(T.faint)
        w = 26
        p.drawRoundedRect(QRectF((self.width() - w) / 2, 3.5, w, 3), 1.5, 1.5)


# ------------------------------------------------------------- title drag ---
class DragBar(QWidget):
    def __init__(self, window: QWidget, parent=None):
        super().__init__(parent)
        self.window_ref = window
        self._offset = None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._offset = event.globalPosition().toPoint() - self.window_ref.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._offset is not None:
            self.window_ref.move(event.globalPosition().toPoint() - self._offset)

    def mouseReleaseEvent(self, _event):
        self._offset = None
        self.window_ref.persist_settings()


# ----------------------------------------------------------------- window ---
class TodoWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.tasks = load_tasks()
        seed_history(self.tasks)
        self.today = date.today()
        if self._sync_groups():
            save_tasks(self.tasks)
        self.daily_mode = bool(self.settings.get("daily_mode", False))
        self.on_top = bool(self.settings.get("on_top", True))
        self.showing_history = False
        set_theme(self.settings.get("theme", "dark"))

        self.setWindowTitle("Daily Todo")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self._apply_flags()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)

        self.card = QWidget(self)
        self.card.setObjectName("card")
        self.shadow = QGraphicsDropShadowEffect(self.card)
        self.shadow.setBlurRadius(34)
        self.shadow.setOffset(0, 6)
        self.card.setGraphicsEffect(self.shadow)
        outer.addWidget(self.card)

        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(0, 0, 0, 0)
        card_layout.setSpacing(0)
        card_layout.addWidget(self._build_header())
        card_layout.addWidget(self._build_pages(), 1)
        card_layout.addWidget(self._build_footer())

        self.apply_theme()
        self._restore_geometry()
        self._schedule_midnight()

        self.rebuild_rows(animate=False)
        self.input.setFocus()

        QShortcut(QKeySequence("Ctrl+D"), self, activated=self.toggle_mode)
        QShortcut(QKeySequence("Ctrl+H"), self, activated=self.toggle_history)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.toggle_theme)
        QShortcut(QKeySequence("Esc"), self, activated=self._escape)

    # -- chrome -----------------------------------------------------------
    def _build_header(self) -> QWidget:
        bar = DragBar(self)
        bar.setFixedHeight(42)
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 0, 8, 0)
        lay.setSpacing(2)

        self.date_label = QLabel(self._date_text())
        self.date_label.setObjectName("dateLabel")
        lay.addWidget(self.date_label)
        lay.addStretch(1)

        self.history_btn = self._icon_button("◷", "History (Ctrl+H)", self.toggle_history)
        lay.addWidget(self.history_btn)
        self.theme_btn = self._icon_button("☀", "Light / dark (Ctrl+L)", self.toggle_theme)
        lay.addWidget(self.theme_btn)
        self.pin_btn = self._icon_button("◉", "Always on top", self.toggle_on_top)
        lay.addWidget(self.pin_btn)
        lay.addWidget(self._icon_button("✕", "Close", self.close))
        return bar

    def _icon_button(self, glyph: str, tip: str, slot) -> QPushButton:
        btn = QPushButton(glyph)
        btn.setObjectName("iconBtn")
        btn.setFixedSize(24, 24)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(tip)
        btn.clicked.connect(slot)
        return btn

    def _build_pages(self) -> QWidget:
        self.pages = QStackedWidget()

        self.scroll = QScrollArea()
        self.scroll.setObjectName("scroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        holder = QWidget()
        holder_lay = QVBoxLayout(holder)
        holder_lay.setContentsMargins(6, 2, 6, 8)
        holder_lay.setSpacing(0)
        self.list_view = ListView(self.commit_order)
        holder_lay.addWidget(self.list_view)
        self.empty_label = QLabel("All clear.\nAdd something below.")
        self.empty_label.setObjectName("emptyLabel")
        self.empty_label.setAlignment(Qt.AlignCenter)
        holder_lay.addWidget(self.empty_label)
        holder_lay.addStretch(1)
        self.scroll.setWidget(holder)
        self.pages.addWidget(self.scroll)

        self.hist_scroll = QScrollArea()
        self.hist_scroll.setObjectName("scroll")
        self.hist_scroll.setWidgetResizable(True)
        self.hist_scroll.setFrameShape(QScrollArea.NoFrame)
        self.hist_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.history_view = HistoryView()
        self.hist_scroll.setWidget(self.history_view)
        self.pages.addWidget(self.hist_scroll)
        return self.pages

    def _build_footer(self) -> QWidget:
        footer = QWidget()
        lay = QVBoxLayout(footer)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        divider = QWidget()
        divider.setObjectName("divider")
        divider.setFixedHeight(1)
        lay.addWidget(divider)

        input_row = QWidget()
        input_lay = QHBoxLayout(input_row)
        input_lay.setContentsMargins(10, 8, 10, 8)
        input_lay.setSpacing(7)

        self.input = QLineEdit()
        self.input.setObjectName("input")
        self.input.setPlaceholderText("Add a task…   - for a subtask")
        self.input.setToolTip("Start with - to add it under the last task in the list")
        self.input.returnPressed.connect(self.add_from_input)
        input_lay.addWidget(self.input, 1)

        self.mode_btn = QPushButton()
        self.mode_btn.setObjectName("modeBtn")
        self.mode_btn.setFixedHeight(26)
        self.mode_btn.setCursor(Qt.PointingHandCursor)
        self.mode_btn.setToolTip("Ctrl+D to switch")
        self.mode_btn.clicked.connect(self.toggle_mode)
        input_lay.addWidget(self.mode_btn)
        lay.addWidget(input_row)

        self.progress = ProgressStrip()
        strip_wrap = QWidget()
        strip_lay = QHBoxLayout(strip_wrap)
        strip_lay.setContentsMargins(12, 0, 12, 6)
        strip_lay.addWidget(self.progress)
        lay.addWidget(strip_wrap)

        count_row = QWidget()
        count_lay = QHBoxLayout(count_row)
        count_lay.setContentsMargins(14, 0, 14, 2)
        self.count_label = QLabel("")
        self.count_label.setObjectName("countLabel")
        count_lay.addWidget(self.count_label)
        count_lay.addStretch(1)
        lay.addWidget(count_row)

        lay.addWidget(ResizeGrip(self))
        return footer

    def _stylesheet(self) -> str:
        return f"""
        #card {{
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                        stop:0 {T.bg_top.name()}, stop:1 {T.bg.name()});
            border: 1px solid {T.border.name()};
            border-radius: {CARD_RADIUS}px;
        }}
        #dateLabel {{ color: {T.text.name()}; font-size: 12px; font-weight: 600; }}
        #countLabel {{ color: {T.muted.name()}; font-size: 10px; }}
        #emptyLabel {{ color: {T.faint.name()}; font-size: 11px; padding: 34px 0; }}
        #divider {{ background: {T.border.name()}; }}
        #histSummary {{ color: {T.faint.name()}; font-size: 10px; padding-top: 4px; }}
        #histDate {{ color: {T.text.name()}; font-size: 11px; font-weight: 600; }}
        #histCount {{ color: {T.faint.name()}; font-size: 10px; }}
        #histRule {{ background: {T.hist_rule}; }}
        #histEntry {{ color: {T.muted.name()}; font-size: 11px; padding: 3px 0 3px 2px; }}
        #iconBtn {{
            border: none; background: transparent; color: {T.faint.name()};
            font-size: 12px; border-radius: 6px;
        }}
        #iconBtn:hover {{ color: {T.text.name()}; background: {T.icon_hover}; }}
        #input {{
            background: {T.input_bg};
            border: 1px solid transparent;
            border-radius: 8px;
            padding: 5px 9px;
            color: {T.text.name()};
            font-size: 12px;
            selection-background-color: {T.accent.darker(140).name()};
        }}
        #input:focus {{ border: 1px solid {T.border.name()}; background: {T.input_bg_focus}; }}
        #modeBtn {{ border-radius: 8px; padding: 0 10px; font-size: 10.5px; font-weight: 600; }}
        QScrollArea, #scroll > QWidget > QWidget {{ background: transparent; }}
        QScrollBar:vertical {{ background: transparent; width: 7px; margin: 2px; }}
        QScrollBar::handle:vertical {{ background: {T.scroll};
                                       border-radius: 3px; min-height: 26px; }}
        QScrollBar::handle:vertical:hover {{ background: {T.scroll_hover}; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page,
        QScrollBar::sub-page {{ height: 0; background: transparent; }}
        QToolTip {{ background: {T.bg_top.name()}; color: {T.text.name()};
                    border: 1px solid {T.border.name()}; padding: 3px 6px; }}
        """

    def apply_theme(self) -> None:
        self.setStyleSheet(self._stylesheet())
        self.shadow.setColor(T.shadow)
        self.theme_btn.setText("☾" if T.name == "light" else "☀")
        self._sync_mode_button()
        self._sync_pin_button()
        self._sync_history_button()
        for row in self.list_view.rows:
            row.restyle()
        for w in self.findChildren(QWidget):
            w.update()

    # -- data / rendering --------------------------------------------------
    def _date_text(self) -> str:
        if self.showing_history:
            return "History"
        d = self.today
        return f"{d.strftime('%a')} {d.day} {d.strftime('%b')}"

    def _subtasks(self) -> dict[str, list[Task]]:
        kids: dict[str, list[Task]] = {}
        for t in self.tasks:
            if t.parent is not None:
                kids.setdefault(t.parent, []).append(t)
        return kids

    def _sync_groups(self) -> bool:
        """A task with subtasks is ticked exactly when all of them are. Returns True if anything changed."""
        changed = False
        subtasks = self._subtasks()
        for parent in self.tasks:
            kids = subtasks.get(parent.tid)
            if not kids:
                continue
            complete = all(k.checked(self.today) for k in kids)
            if complete != parent.checked(self.today):
                self._set_checked(parent, complete)
                changed = True
        return changed

    def _set_checked(self, task: Task, on: bool) -> None:
        if task.checked(self.today) == on:
            return
        if on:
            task.done = self.today
            append_history(task, self.today)
        else:
            remove_history(task, task.done)
            task.done = None

    def _ordered_visible(self) -> list[tuple[Task, int]]:
        """Your manual order for anything outstanding, with today's finished work below.
        Subtasks ride along under their task, and show for as long as it does."""
        kids = self._subtasks()
        pending: list[tuple[Task, int]] = []
        done: list[tuple[Task, int]] = []
        for t in self.tasks:
            if t.parent is not None or not t.visible(self.today):
                continue
            mine = kids.get(t.tid, [])
            block = [(t, 0)]
            block += [(k, 1) for k in mine if not k.checked(self.today)]
            block += [(k, 1) for k in mine if k.checked(self.today)]
            (done if t.checked(self.today) else pending).extend(block)
        return pending + done

    def rebuild_rows(self, animate: bool) -> None:
        self.list_view.clear()
        for i, (task, depth) in enumerate(self._ordered_visible()):
            row = TaskRow(task, self.today, self.toggle_task, self.delete_task, depth)
            self.list_view.add_row(row, i, animate=False)
        self.list_view.reflow(animate=False)
        self.empty_label.setVisible(not self.list_view.rows)
        self.refresh_rows(animate=False)
        self.refresh_counts(animate=animate)

    def refresh_rows(self, animate: bool) -> None:
        kids = self._subtasks()
        for row in self.list_view.rows:
            mine = kids.get(row.task.tid) if row.depth == 0 else None
            row.progress = (sum(k.checked(self.today) for k in mine), len(mine)) if mine else None
            row.refresh_state(animate)

    def refresh_counts(self, animate: bool = True) -> None:
        # a task with subtasks is just their sum, so count the subtasks instead of it
        kids = self._subtasks()
        visible = [t for t, _ in self._ordered_visible() if t.tid not in kids]
        total = len(visible)
        done = sum(1 for t in visible if t.checked(self.today))
        overdue = sum(1 for t in visible if t.overdue_days(self.today))
        if total == 0:
            self.count_label.setText("nothing on today")
        elif done == total:
            self.count_label.setText(f"all {total} done — nice")
        else:
            text = f"{done} of {total} done"
            if overdue:
                text += f"  ·  {overdue} overdue"
            self.count_label.setText(text)
        self.progress.set_value(done / total if total else 0.0, animate=animate)

    def commit_order(self) -> None:
        """Write the on-screen order and indentation back into tasks.txt."""
        head = None
        for row in self.list_view.rows:
            if row.depth == 0 or head is None:
                row.depth = 0
                row.task.parent = None
                head = row.task
            else:
                row.task.parent = head.tid
        new_order = iter([row.task for row in self.list_view.rows])
        visible = {id(row.task) for row in self.list_view.rows}
        self.tasks = [next(new_order) if id(t) in visible else t for t in self.tasks]
        self._sync_groups()
        save_tasks(self.tasks)
        self.refresh_rows(animate=True)
        self.refresh_counts()

    # -- actions -----------------------------------------------------------
    def add_from_input(self) -> None:
        title = clean(self.input.text())
        as_subtask = title.startswith("-")
        if as_subtask:
            title = clean(title[1:])
        if not title:
            return

        # new tasks land at the end of the last outstanding task's block, above anything
        # already ticked; "-" makes it a subtask of that task
        index, head, pending = 0, None, False
        for i, r in enumerate(self.list_view.rows):
            if r.depth == 0:
                pending = not r.task.checked(self.today)
                if pending:
                    head = r.task
            if pending:
                index = i + 1
        parent = head if as_subtask else None

        task = Task(
            kind="daily" if self.daily_mode else "once",
            tid=uuid.uuid4().hex[:8],
            created=self.today,
            done=None,
            title=title,
            parent=parent.tid if parent else None,
        )
        self.tasks.append(task)
        save_tasks(self.tasks)
        self.input.clear()
        if self.showing_history:
            self.toggle_history()

        row = TaskRow(task, self.today, self.toggle_task, self.delete_task, 1 if parent else 0)
        self.list_view.add_row(row, index, animate=True)
        self.empty_label.hide()
        self.refresh_rows(animate=True)
        self.refresh_counts()

    def toggle_task(self, row: TaskRow) -> None:
        task = row.task
        kids = self._subtasks().get(task.tid) if row.depth == 0 else None
        want = not task.checked(self.today)
        for t in kids or [task]:  # ticking a task with subtasks ticks (or clears) all of them
            self._set_checked(t, want)
        self._sync_groups()
        save_tasks(self.tasks)
        self.refresh_rows(animate=True)
        self.refresh_counts()

    def delete_task(self, row: TaskRow) -> None:
        task = row.task
        if task in self.tasks:
            self.tasks.remove(task)
        for t in self.tasks:  # its subtasks stay, moved out to top level
            if t.parent == task.tid:
                t.parent = None
        self._sync_groups()
        save_tasks(self.tasks)

        def finish():
            for r in self.list_view.rows:
                if r.task.parent is None:
                    r.depth = 0
            self.list_view.remove_row(row)
            self.empty_label.setVisible(not self.list_view.rows)
            self.refresh_rows(animate=True)
            self.refresh_counts()

        row.fade_out(finish)

    def toggle_mode(self) -> None:
        self.daily_mode = not self.daily_mode
        self._sync_mode_button()
        self.persist_settings()
        self.input.setFocus()

    def _sync_mode_button(self) -> None:
        if self.daily_mode:
            self.mode_btn.setText("Daily")
            self.mode_btn.setStyleSheet(
                f"#modeBtn {{ background: {T.daily_bg}; color: {T.blue.name()};"
                f" border: 1px solid {T.daily_border}; }}"
                f"#modeBtn:hover {{ background: {T.daily_bg_hover}; }}"
            )
        else:
            self.mode_btn.setText("Once")
            self.mode_btn.setStyleSheet(
                f"#modeBtn {{ background: {T.chip_bg}; color: {T.muted.name()};"
                f" border: 1px solid {T.chip_border}; }}"
                f"#modeBtn:hover {{ background: {T.chip_bg_hover}; }}"
            )

    def toggle_theme(self) -> None:
        set_theme("dark" if T.name == "light" else "light")
        self.apply_theme()
        self.persist_settings()

    def toggle_history(self) -> None:
        self.showing_history = not self.showing_history
        if self.showing_history:
            self.history_view.rebuild(load_history(), self.today)
            self.pages.setCurrentWidget(self.hist_scroll)
            self.hist_scroll.verticalScrollBar().setValue(0)
        else:
            self.pages.setCurrentWidget(self.scroll)
        self.date_label.setText(self._date_text())
        self._sync_history_button()
        self._fade_page()

    def _fade_page(self) -> None:
        page = self.pages.currentWidget()
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", self)
        anim.setDuration(190)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: page.setGraphicsEffect(None))
        self._page_anim = anim
        anim.start()

    def _sync_history_button(self) -> None:
        colour = T.accent.name() if self.showing_history else T.faint.name()
        self.history_btn.setStyleSheet(f"#iconBtn {{ color: {colour}; }}")

    def toggle_on_top(self) -> None:
        self.on_top = not self.on_top
        self._apply_flags()
        self.show()
        self._sync_pin_button()
        self.persist_settings()

    def _sync_pin_button(self) -> None:
        colour = T.accent.name() if self.on_top else T.faint.name()
        self.pin_btn.setStyleSheet(f"#iconBtn {{ color: {colour}; }}")
        self.pin_btn.setToolTip(f"Always on top: {'on' if self.on_top else 'off'}")

    def _escape(self) -> None:
        if self.input.text():
            self.input.clear()
        elif self.showing_history:
            self.toggle_history()

    def _apply_flags(self) -> None:
        flags = Qt.Window | Qt.FramelessWindowHint
        if self.on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)

    # -- day rollover ------------------------------------------------------
    def _schedule_midnight(self) -> None:
        now = datetime.now()
        nxt = datetime.combine(now.date() + timedelta(days=1), datetime.min.time())
        QTimer.singleShot(int((nxt - now).total_seconds() * 1000) + 2000, self._midnight)
        # cheap safety net for sleep/hibernate, where the single-shot timer drifts
        self._tick = QTimer(self)
        self._tick.timeout.connect(self.check_day_change)
        self._tick.start(60_000)

    def _midnight(self) -> None:
        self.check_day_change()
        self._schedule_midnight()

    def check_day_change(self) -> None:
        if date.today() != self.today:
            self.today = date.today()
            if self._sync_groups():
                save_tasks(self.tasks)
            self.date_label.setText(self._date_text())
            self.rebuild_rows(animate=False)
            if self.showing_history:
                self.history_view.rebuild(load_history(), self.today)

    # -- geometry ----------------------------------------------------------
    def _restore_geometry(self) -> None:
        h = int(self.settings.get("h", 470))
        self.resize(316, max(260, min(900, h)))
        if "x" in self.settings and "y" in self.settings:
            pos = QPoint(int(self.settings["x"]), int(self.settings["y"]))
            if any(s.availableGeometry().contains(pos) for s in QGuiApplication.screens()):
                self.move(pos)
                return
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(screen.right() - self.width() - 28, screen.top() + 60)

    def persist_settings(self) -> None:
        save_settings(
            {
                "x": self.x(),
                "y": self.y(),
                "h": self.height(),
                "on_top": self.on_top,
                "daily_mode": self.daily_mode,
                "theme": T.name,
            }
        )

    def closeEvent(self, event):
        self.persist_settings()
        save_tasks(self.tasks)
        super().closeEvent(event)


def main() -> int:
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    font = QFont("Segoe UI Variable Text")
    if not font.exactMatch():
        font = QFont("Segoe UI")
    font.setPointSizeF(9.5)
    app.setFont(font)

    win = TodoWindow()
    win.setWindowOpacity(0.0)
    win.show()
    fade = QPropertyAnimation(win, b"windowOpacity", win)
    fade.setDuration(220)
    fade.setStartValue(0.0)
    fade.setEndValue(1.0)
    fade.setEasingCurve(QEasingCurve.OutCubic)
    fade.start()
    win._boot_fade = fade
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
