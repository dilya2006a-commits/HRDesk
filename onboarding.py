"""Приветственное знакомство (onboarding) при первом запуске HRDesk.

Три страницы: приветствие, сотрудники, аналитика. Оформление берётся из style.py,
факт прохождения хранится в таблице app_settings (ключ onboarding_done) через auth.get_setting/set_setting.
"""
from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QPainter, QColor, QPen, QBrush, QFont, QPainterPath, QLinearGradient
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QHBoxLayout,
)

import auth
from animations import FadeStack, fade_in
from style import (
    BG, SURFACE, SURFACE2, BORDER, TEXT, MUTED, ACCENT, ACCENT_HOVER, ACCENT_TEXT, AMBER,
)

SETTING_KEY = "onboarding_done"


# ------------------------------------------------------------------ сохранение состояния
def is_onboarding_done():
    """True, если знакомство уже пройдено (или пропущено). При ошибке чтения базы не мешаем запуску."""
    try:
        return auth.get_setting(SETTING_KEY, "") == "1"
    except Exception:
        return True


def mark_onboarding_done():
    try:
        auth.set_setting(SETTING_KEY, "1")
    except Exception:
        pass  # не удалось записать - не блокируем работу программы


# ------------------------------------------------------------------ содержимое страниц
PAGES = [
    {
        "kind": "welcome",
        "title": "Добро пожаловать в HRDesk",
        "text": "Единое пространство для управления персоналом и кадровыми процессами. "
                "Вся важная информация о сотрудниках в одном защищённом месте.",
    },
    {
        "kind": "staff",
        "title": "Все сотрудники под контролем",
        "text": "Управляйте карточками сотрудников, отделами, должностями и трудовыми договорами в единой системе.",
    },
    {
        "kind": "analytics",
        "title": "Работайте эффективнее",
        "text": "Анализируйте кадровые данные, формируйте отчёты и контролируйте основные показатели работы организации.",
    },
]


# ------------------------------------------------------------------ рисование иллюстраций
def _c(color, alpha=1.0):
    q = QColor(color)
    q.setAlphaF(max(0.0, min(1.0, alpha)))
    return q


def _seg(t, a, b):
    """Участок анимации [a, b] -> 0..1 с плавным замедлением."""
    if b <= a:
        return 1.0
    x = max(0.0, min(1.0, (t - a) / (b - a)))
    return 1 - (1 - x) ** 3


def _round_rect(p, x, y, w, h, r, fill=None, border=None, border_w=1.0):
    p.setPen(QPen(border, border_w) if border is not None else Qt.NoPen)
    p.setBrush(QBrush(fill) if fill is not None else Qt.NoBrush)
    p.drawRoundedRect(QRectF(x, y, w, h), r, r)


def _person(p, cx, cy, size, color):
    """Значок человека: голова и плечи."""
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(color))
    p.drawEllipse(QPointF(cx, cy - size * 0.2), size * 0.2, size * 0.2)
    shoulders = QPainterPath()
    shoulders.addEllipse(QRectF(cx - size * 0.4, cy + size * 0.06, size * 0.8, size * 0.8))
    clip = QPainterPath()
    clip.addRect(QRectF(cx - size, cy + size * 0.06, size * 2, size * 0.36))
    p.drawPath(shoulders.intersected(clip))


def _popin(p, cx, cy, amount):
    """Появление элемента: масштаб от 0.6 и прозрачность. Возвращает False, если рисовать ещё рано."""
    if amount <= 0.001:
        return False
    scale = 0.6 + 0.4 * amount
    p.translate(cx, cy)
    p.scale(scale, scale)
    p.translate(-cx, -cy)
    p.setOpacity(amount)
    return True


class Illustration(QWidget):
    """Иллюстрация, нарисованная кодом (без внешних картинок): масштабируется под размер окна."""
    W, H = 520, 320

    def __init__(self, kind):
        super().__init__()
        self.kind = kind
        self.t = 1.0
        self.setMinimumHeight(190)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._anim = QVariantAnimation(self)
        self._anim.setStartValue(0.0)
        self._anim.setEndValue(1.0)
        self._anim.setDuration(1100)
        self._anim.setEasingCurve(QEasingCurve.Type.Linear)
        self._anim.valueChanged.connect(self._on_tick)

    def _on_tick(self, value):
        self.t = float(value)
        self.update()

    def play(self):
        self._anim.stop()
        self.t = 0.0
        self._anim.start()

    # --- общий каркас
    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        # подложка: полупрозрачная серо-зелёная поверхность с тонкой границей
        outer = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        grad = QLinearGradient(outer.topLeft(), outer.bottomRight())
        grad.setColorAt(0, _c(SURFACE2, 0.55))
        grad.setColorAt(1, _c(SURFACE, 0.35))
        p.setPen(QPen(_c(BORDER, 0.9), 1))
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(outer, 22, 22)

        margin = 14
        avail_w = max(1, self.width() - 2 * margin)
        avail_h = max(1, self.height() - 2 * margin)
        scale = min(avail_w / self.W, avail_h / self.H)
        p.translate((self.width() - self.W * scale) / 2, (self.height() - self.H * scale) / 2)
        p.scale(scale, scale)

        {"welcome": self._draw_welcome, "staff": self._draw_staff, "analytics": self._draw_analytics}[self.kind](p)
        p.end()

    # --- страница 1: хаб HR и сотрудники вокруг, защищённое место
    def _draw_welcome(self, p):
        t = self.t
        cx, cy = 260, 160

        # кольца
        ring = _seg(t, 0.0, 0.35)
        for radius in (74, 112, 150):
            p.setPen(QPen(_c(BORDER, 0.8 * ring), 1, Qt.DashLine if radius > 100 else Qt.SolidLine))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), radius * (0.7 + 0.3 * ring), radius * (0.7 + 0.3 * ring) * 0.78)

        nodes = [(112, 92, 0.25), (414, 84, 0.33), (104, 236, 0.41), (420, 238, 0.49)]
        # линии связи
        for x, y, start in nodes:
            k = _seg(t, start - 0.1, start + 0.3)
            p.setPen(QPen(_c(ACCENT, 0.35 * k), 1.5))
            p.drawLine(QPointF(cx, cy), QPointF(cx + (x - cx) * k, cy + (y - cy) * k))
        # сотрудники
        for i, (x, y, start) in enumerate(nodes):
            p.save()
            if _popin(p, x, y, _seg(t, start, start + 0.3)):
                p.setPen(QPen(_c(BORDER), 1.2))
                p.setBrush(QBrush(_c(SURFACE2)))
                p.drawEllipse(QPointF(x, y), 31, 31)
                _person(p, x, y + 1, 36, _c(TEXT, 0.85))
                p.setPen(QPen(_c(SURFACE), 2))
                p.setBrush(QBrush(_c(ACCENT if i != 2 else AMBER)))
                p.drawEllipse(QPointF(x + 22, y + 22), 6, 6)
            p.restore()

        # центр
        p.save()
        if _popin(p, cx, cy, _seg(t, 0.05, 0.45)):
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(_c(ACCENT, 0.14)))
            p.drawEllipse(QPointF(cx, cy), 76, 76)
            g = QLinearGradient(cx, cy - 56, cx, cy + 56)
            g.setColorAt(0, QColor(ACCENT_HOVER))
            g.setColorAt(1, QColor(ACCENT))
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(cx, cy), 56, 56)
            _person(p, cx, cy + 2, 62, QColor(ACCENT_TEXT))
        p.restore()

        # щит с галочкой
        p.save()
        sx, sy = cx + 52, cy + 50
        if _popin(p, sx, sy, _seg(t, 0.55, 0.9)):
            shield = QPainterPath()
            shield.moveTo(sx, sy - 24)
            shield.lineTo(sx + 20, sy - 17)
            shield.lineTo(sx + 20, sy + 2)
            shield.cubicTo(sx + 20, sy + 14, sx + 9, sy + 22, sx, sy + 26)
            shield.cubicTo(sx - 9, sy + 22, sx - 20, sy + 14, sx - 20, sy + 2)
            shield.lineTo(sx - 20, sy - 17)
            shield.closeSubpath()
            p.setPen(QPen(_c(ACCENT), 2))
            p.setBrush(QBrush(_c(BG)))
            p.drawPath(shield)
            p.setPen(QPen(_c(ACCENT), 3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline([QPointF(sx - 8, sy + 1), QPointF(sx - 2, sy + 8), QPointF(sx + 9, sy - 7)])
        p.restore()

    # --- страница 2: карточки сотрудников, отдел и договор
    def _draw_staff(self, p):
        t = self.t
        cards = [  # x, y, w, h, поворот, старт, выделенная
            (46, 74, 142, 186, -6, 0.05, False),
            (332, 74, 142, 186, 6, 0.15, False),
            (186, 44, 148, 222, 0, 0.25, True),
        ]
        names = [(70, 8), (62, 8), (84, 9)]
        for (x, y, w, h, rot, start, main), (name_w, name_h) in zip(cards, names):
            k = _seg(t, start, start + 0.4)
            if k <= 0.001:
                continue
            p.save()
            cx, cy = x + w / 2, y + h / 2
            p.translate(cx, cy + (1 - k) * 34)
            p.rotate(rot * k)
            p.translate(-cx, -cy)
            p.setOpacity(k)
            fill = _c(SURFACE2, 0.96) if main else _c(SURFACE, 0.96)
            _round_rect(p, x, y, w, h, 16, fill, _c(ACCENT if main else BORDER, 0.9 if main else 1), 1.5 if main else 1)
            # аватар
            ay = y + (58 if main else 52)
            p.setPen(QPen(_c(ACCENT if main else BORDER), 2))
            p.setBrush(QBrush(_c(BG)))
            p.drawEllipse(QPointF(cx, ay), 30 if main else 26, 30 if main else 26)
            _person(p, cx, ay + 2, 34 if main else 30, _c(ACCENT if main else TEXT, 0.9 if main else 0.7))
            # имя и должность
            ny = ay + (46 if main else 42)
            _round_rect(p, cx - name_w / 2, ny, name_w, name_h, name_h / 2, _c(TEXT, 0.85))
            _round_rect(p, cx - 30, ny + 18, 60, 6, 3, _c(MUTED, 0.6))
            # метки отдела и договора
            ty = ny + 40
            _round_rect(p, x + 16, ty, 46, 16, 8, _c(ACCENT, 0.16), _c(ACCENT, 0.5), 1)
            _round_rect(p, x + 68, ty, w - 84, 16, 8, _c(MUTED, 0.14), _c(BORDER), 1)
            if main:
                _round_rect(p, x + 16, ty + 28, w - 32, 6, 3, _c(BORDER))
                _round_rect(p, x + 16, ty + 28, (w - 32) * 0.7 * k, 6, 3, _c(ACCENT, 0.9))
                _round_rect(p, x + 16, ty + 44, w - 32, 6, 3, _c(BORDER))
                _round_rect(p, x + 16, ty + 44, (w - 32) * 0.45 * k, 6, 3, _c(MUTED, 0.7))
            p.restore()

        font = QFont(self.font())
        font.setPixelSize(12)
        font.setBold(True)
        p.setFont(font)
        # плавающие бейджи
        for (bx, by, label, start, accent) in [(30, 26, "Отдел", 0.55, True), (366, 262, "Договор", 0.7, False)]:
            p.save()
            bw = 86
            if _popin(p, bx + bw / 2, by + 15, _seg(t, start, start + 0.3)):
                _round_rect(p, bx, by, bw, 30, 15, _c(BG, 0.96), _c(ACCENT if accent else BORDER), 1.2)
                p.setPen(Qt.NoPen)
                p.setBrush(QBrush(_c(ACCENT if accent else AMBER)))
                p.drawEllipse(QPointF(bx + 15, by + 15), 4.5, 4.5)
                p.setPen(QPen(_c(TEXT)))
                p.drawText(QRectF(bx + 26, by, bw - 30, 30), Qt.AlignVCenter | Qt.AlignLeft, label)
            p.restore()

    # --- страница 3: график, диаграмма, показатель
    def _draw_analytics(self, p):
        t = self.t
        # главная панель с графиком
        px, py, pw, ph = 28, 34, 312, 252
        k = _seg(t, 0.0, 0.25)
        p.save()
        p.setOpacity(k)
        _round_rect(p, px, py, pw, ph, 16, _c(SURFACE, 0.96), _c(BORDER))
        _round_rect(p, px + 18, py + 18, 96, 8, 4, _c(TEXT, 0.85))
        _round_rect(p, px + 18, py + 34, 64, 6, 3, _c(MUTED, 0.55))
        p.restore()

        # сетка и столбцы
        base_y = py + ph - 26
        top_y = py + 70
        chart_h = base_y - top_y
        p.save()
        p.setOpacity(k)
        for i in range(4):
            y = base_y - chart_h * i / 3
            p.setPen(QPen(_c(BORDER, 0.7), 1, Qt.DotLine))
            p.drawLine(QPointF(px + 18, y), QPointF(px + pw - 18, y))
        p.restore()

        values = [0.38, 0.52, 0.45, 0.68, 0.6, 0.82, 0.95]
        n = len(values)
        slot = (pw - 36) / n
        bar_w = slot * 0.5
        points = []
        for i, v in enumerate(values):
            grow = _seg(t, 0.15 + i * 0.07, 0.5 + i * 0.07)
            h = chart_h * v * grow
            x = px + 18 + slot * i + (slot - bar_w) / 2
            last = i == n - 1
            _round_rect(p, x, base_y - h, bar_w, h, 5, _c(ACCENT, 0.9) if last else _c("#2F4A3D"))
            points.append(QPointF(x + bar_w / 2, base_y - chart_h * min(1.0, v + 0.08)))

        # линия тренда
        line_k = _seg(t, 0.5, 0.95)
        if line_k > 0:
            total = (n - 1) * line_k
            full = int(total)
            frac = total - full
            shown = points[:full + 1]
            if full < n - 1:
                a, b = points[full], points[full + 1]
                shown.append(QPointF(a.x() + (b.x() - a.x()) * frac, a.y() + (b.y() - a.y()) * frac))
            p.setPen(QPen(_c(TEXT, 0.9), 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            if len(shown) > 1:
                p.drawPolyline(shown)
            p.setBrush(QBrush(_c(BG)))
            p.setPen(QPen(_c(TEXT), 2))
            for pt in shown[:full + 1]:
                p.drawEllipse(pt, 3.5, 3.5)

        # круговая диаграмма
        dx, dy, dw, dh = 360, 34, 132, 122
        dk = _seg(t, 0.2, 0.5)
        p.save()
        if _popin(p, dx + dw / 2, dy + dh / 2, dk):
            _round_rect(p, dx, dy, dw, dh, 16, _c(SURFACE, 0.96), _c(BORDER))
            ring = QRectF(dx + dw / 2 - 36, dy + dh / 2 - 36, 72, 72)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(_c(BORDER), 11))
            p.drawEllipse(ring)
            sweep = _seg(t, 0.3, 0.8)
            start = 90 * 16
            for share, color in ((0.46, ACCENT), (0.30, "#6EDBA0"), (0.24, "#3A5045")):
                span = int(-share * 360 * 16 * sweep)
                p.setPen(QPen(_c(color), 11, Qt.SolidLine, Qt.FlatCap))
                p.drawArc(ring, start, span)
                start += span
        p.restore()

        # показатель
        kx, ky, kw, kh = 360, 170, 132, 116
        p.save()
        if _popin(p, kx + kw / 2, ky + kh / 2, _seg(t, 0.4, 0.7)):
            _round_rect(p, kx, ky, kw, kh, 16, _c(SURFACE, 0.96), _c(BORDER))
            _round_rect(p, kx + 16, ky + 18, 54, 6, 3, _c(MUTED, 0.55))
            font = QFont(self.font())
            font.setPixelSize(30)
            font.setBold(True)
            p.setFont(font)
            p.setPen(QPen(_c(ACCENT)))
            p.drawText(QRectF(kx + 14, ky + 32, kw - 20, 44), Qt.AlignVCenter | Qt.AlignLeft, "+12%")
            spark = [0.2, 0.35, 0.3, 0.55, 0.5, 0.8]
            sw = (kw - 32) / (len(spark) - 1)
            pts = [QPointF(kx + 16 + sw * i, ky + kh - 16 - 18 * v) for i, v in enumerate(spark)]
            p.setPen(QPen(_c(ACCENT, 0.8), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPolyline(pts)
        p.restore()


# ------------------------------------------------------------------ точки-индикаторы
class Dots(QWidget):
    """Три точки; текущая вытягивается в салатовую «таблетку» с плавной анимацией."""

    def __init__(self, count):
        super().__init__()
        self.count = count
        self.current = 0
        self._pos = 0.0
        self.setFixedSize(count * 18 + 22, 14)
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_tick)

    def _on_tick(self, value):
        self._pos = float(value)
        self.update()

    def set_current(self, index):
        self.current = index
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(float(index))
        self._anim.start()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        x = 0.0
        y = self.height() / 2
        for i in range(self.count):
            weight = max(0.0, 1 - abs(self._pos - i))  # 1 у текущей точки
            width = 8 + 14 * weight
            color = QColor(ACCENT) if weight > 0.5 else QColor("#3A5045")
            if 0 < weight <= 0.5:
                color = QColor("#4F6A5B")
            p.setBrush(QBrush(color))
            p.drawRoundedRect(QRectF(x, y - 4, width, 8), 4, 4)
            x += width + 10
        p.end()


# ------------------------------------------------------------------ страница и окно
class OnboardingPage(QWidget):
    def __init__(self, data):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.illustration = Illustration(data["kind"])
        self.title = QLabel(data["title"])
        self.title.setObjectName("onbTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setWordWrap(True)
        self.text = QLabel(data["text"])
        self.text.setObjectName("onbText")
        self.text.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(560)
        self.text.setMinimumHeight(64)  # место под три строки: заголовок не «прыгает» между страницами

        layout.addWidget(self.illustration, 1)
        layout.addSpacing(22)
        layout.addWidget(self.title)
        layout.addSpacing(8)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(self.text, 1)
        row.addStretch()
        layout.addLayout(row)

    def play(self):
        self.illustration.play()
        for label in (self.title, self.text):  # прерываем прошлую анимацию, если страницы листают быстро
            previous = getattr(label, "_fade_animation", None)
            if previous is not None:
                previous.stop()
        fade_in(self.title, 420, 120)
        fade_in(self.text, 420, 240)


ONBOARDING_STYLE = f"""
QLabel#onbTitle {{ font-size: 30px; font-weight: bold; color: #F4F8F5; background: transparent; }}
QLabel#onbText {{ font-size: 15px; color: {MUTED}; background: transparent; }}
QLabel#onbCounter {{
    background-color: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px;
    padding: 4px 12px; color: {TEXT}; font-weight: bold;
}}
"""


class OnboardingWindow(QWidget):
    """Окно знакомства. Сигнал finished приходит и после «Пропустить», и после «Начать работу»."""
    finished = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("authWindow")  # тот же фон, что у окна входа
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("HRDesk — Добро пожаловать")
        self.resize(960, 680)
        self.setMinimumSize(720, 540)
        self.setStyleSheet(ONBOARDING_STYLE)
        self._closing_by_flow = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 26, 40, 30)
        outer.setSpacing(0)

        # верхняя строка: название, счётчик, «Пропустить»
        top = QHBoxLayout()
        brand = QLabel("HRDESK")
        brand.setObjectName("brand")
        self.counter = QLabel("1/3")
        self.counter.setObjectName("onbCounter")
        self.skip_button = QPushButton("Пропустить")
        self.skip_button.setObjectName("linkButton")
        self.skip_button.setCursor(Qt.PointingHandCursor)
        top.addWidget(brand)
        top.addSpacing(14)
        top.addWidget(self.counter)
        top.addStretch()
        top.addWidget(self.skip_button)
        outer.addLayout(top)
        outer.addSpacing(18)

        # страницы
        self.stack = FadeStack()
        self.pages = [OnboardingPage(data) for data in PAGES]
        for page in self.pages:
            self.stack.addWidget(page)
        body = QHBoxLayout()
        body.addStretch()
        body.addWidget(self.stack, 1)
        body.addStretch()
        self.stack.setMaximumWidth(780)
        outer.addLayout(body, 1)
        outer.addSpacing(22)

        # нижняя строка: «Назад», точки, «Далее»
        bottom = QHBoxLayout()
        self.back_button = QPushButton("Назад")
        self.back_button.setObjectName("outlineButton")
        self.next_button = QPushButton("Далее")
        self.next_button.setObjectName("primaryButton")
        for button in (self.back_button, self.next_button):
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedWidth(150)
        retain = self.back_button.sizePolicy()
        retain.setRetainSizeWhenHidden(True)  # точки остаются по центру, когда «Назад» скрыта
        self.back_button.setSizePolicy(retain)
        self.dots = Dots(len(PAGES))
        bottom.addWidget(self.back_button)
        bottom.addStretch()
        bottom.addWidget(self.dots)
        bottom.addStretch()
        bottom.addWidget(self.next_button)
        outer.addLayout(bottom)

        self.skip_button.clicked.connect(self.skip)
        self.back_button.clicked.connect(self.go_back)
        self.next_button.clicked.connect(self.go_next)

        self.index = 0
        self._show_page(0, animate=False)

    # --- навигация
    def _show_page(self, index, animate=True):
        self.index = index
        last = len(PAGES) - 1
        self.stack.setCurrentIndex(index)
        self.counter.setText(f"{index + 1}/{len(PAGES)}")
        self.back_button.setVisible(index > 0)
        self.next_button.setText("Начать работу" if index == last else "Далее")
        self.dots.set_current(index)
        if animate:
            self.pages[index].play()

    def go_next(self):
        if self.index >= len(PAGES) - 1:
            self.finish()
        else:
            self._show_page(self.index + 1)

    def go_back(self):
        if self.index > 0:
            self._show_page(self.index - 1)

    def skip(self):
        self.finish()

    def finish(self):
        """Запоминаем, что знакомство пройдено, и сообщаем окну-владельцу."""
        mark_onboarding_done()
        self._closing_by_flow = True
        self.finished.emit()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Right, Qt.Key_Return, Qt.Key_Enter):
            self.go_next()
        elif event.key() == Qt.Key_Left:
            self.go_back()
        else:
            super().keyPressEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_first_shown", False):
            self._first_shown = True
            self.pages[self.index].play()
