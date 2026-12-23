"""Плавные переходы: появление страниц и окон, бег чисел, поэтапное появление карточек."""
from PySide6.QtCore import QPropertyAnimation, QVariantAnimation, QEasingCurve, QTimer
from PySide6.QtWidgets import QStackedWidget, QGraphicsOpacityEffect


def fade_in(widget, duration=260, delay=0):
    """Плавно проявляет виджет. Эффект прозрачности снимается по завершении, чтобы не тормозить отрисовку."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)

    animation = QPropertyAnimation(effect, b"opacity", widget)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def cleanup():
        # снимаем эффект уже после выхода из обработчика сигнала
        QTimer.singleShot(0, lambda: _remove_effect(widget, effect))

    animation.finished.connect(cleanup)
    widget._fade_animation = animation  # держим ссылку, иначе анимацию удалит сборщик мусора

    if delay > 0:
        timer = QTimer(widget)
        timer.setSingleShot(True)
        timer.timeout.connect(animation.start)
        timer.start(delay)
    else:
        animation.start()


def _remove_effect(widget, effect):
    try:
        if widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)
    except RuntimeError:
        pass  # виджет уже удалён


def fade_in_window(window, duration=380):
    """Плавное появление окна целиком."""
    window.setWindowOpacity(0.0)
    animation = QPropertyAnimation(window, b"windowOpacity", window)
    animation.setDuration(duration)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    window._window_fade = animation
    animation.start()


def count_up(label, target, duration=700, suffix=""):
    """Число в QLabel «набегает» от 0 до target."""
    animation = QVariantAnimation(label)
    animation.setStartValue(0)
    animation.setEndValue(int(target))
    animation.setDuration(duration)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)
    animation.valueChanged.connect(lambda value: label.setText(str(int(value)) + suffix))
    label._count_animation = animation
    animation.start()


class FadeStack(QStackedWidget):
    """QStackedWidget, который плавно проявляет страницу при переключении."""

    def setCurrentIndex(self, index):
        changed = index != self.currentIndex()
        super().setCurrentIndex(index)
        widget = self.currentWidget()
        if changed and widget is not None:
            fade_in(widget, 240)
