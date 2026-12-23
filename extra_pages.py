import html
import os
import re
import urllib.parse
from datetime import datetime

from PySide6.QtCore import Qt, QThread, Signal, QUrl, QTimer, QRectF, QVariantAnimation, QEasingCurve, QEvent
from PySide6.QtGui import QDesktopServices, QPainter, QPen, QColor, QFont, QTextOption
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QLineEdit, QComboBox, QTabWidget,
    QTableWidgetItem, QMessageBox, QFileDialog, QCheckBox, QScrollArea, QTextEdit, QInputDialog, QSizePolicy,
    QProgressBar, QButtonGroup, QHeaderView, QApplication,
)

import ai_client
from ai_chat import ChatWidget, ResumeWidget
import analytics
import auth
import data_io
import messenger
from animations import fade_in
from auth import get_user_by_id
from database import run_select
from ui_helpers import make_page_header, make_table, make_stat_card


# =====================================================================  AI-анализ
LEVEL_OBJECT = {analytics.RISK: "aiRisk", analytics.WARN: "aiWarn", analytics.INFO: "aiInfo", analytics.OK: "aiOk"}
LEVEL_COLORS = {analytics.RISK: "#FF7B6E", analytics.WARN: "#F5BE55", analytics.OK: "#6EDBA0", analytics.INFO: "#7E968A"}


def gauge_color(value):
    if value >= 85:
        return "#6EDBA0"
    if value >= 60:
        return "#C6F36B"
    if value >= 40:
        return "#F5BE55"
    return "#FF7B6E"


def heat_color(ratio):
    """0 - спокойно (зелёный), 1 - внимание (красный). Цвет полупрозрачный, чтобы текст читался."""
    ratio = max(0.0, min(1.0, ratio))
    if ratio < 0.5:
        r, g, b = 110, 219, 160
        alpha = 30 + int(ratio * 60)
    else:
        mix = (ratio - 0.5) * 2
        r, g, b = int(245 + 10 * mix), int(190 - 67 * mix), int(85 + 25 * mix)
        alpha = 60 + int(mix * 70)
    return QColor(r, g, b, alpha)


class GaugeWidget(QWidget):
    """Круговой индикатор с плавным заполнением."""

    def __init__(self, size=156):
        super().__init__()
        self.setFixedSize(size, size)
        self._value = 0.0
        self._animation = QVariantAnimation(self)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._on_value)

    def _on_value(self, value):
        self._value = float(value)
        self.update()

    def set_value(self, value, animate=True):
        self._animation.stop()
        if not animate:
            self._value = float(value)
            self.update()
            return
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(float(value))
        self._animation.setDuration(1100)
        self._animation.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        thickness = 13
        rect = QRectF(thickness, thickness, self.width() - 2 * thickness, self.height() - 2 * thickness)
        pen = QPen(QColor("#2A3F35"), thickness)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawArc(rect, 0, 360 * 16)
        pen.setColor(QColor(gauge_color(self._value)))
        painter.setPen(pen)
        painter.drawArc(rect, 90 * 16, int(-self._value / 100.0 * 360 * 16))

        painter.setPen(QColor("#F4F8F5"))
        font = QFont()
        font.setPointSize(30)
        font.setBold(True)
        painter.setFont(font)
        center = QTextOption(Qt.AlignmentFlag.AlignCenter)
        painter.drawText(QRectF(rect.x(), rect.y() + rect.height() * 0.22, rect.width(), rect.height() * 0.38),
                         str(int(round(self._value))), center)
        painter.setPen(QColor("#93A79C"))
        font.setPointSize(10)
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(QRectF(rect.x(), rect.y() + rect.height() * 0.58, rect.width(), rect.height() * 0.2),
                         "из 100", center)


def make_finding_card(finding):
    card = QFrame()
    card.setObjectName(LEVEL_OBJECT[finding["level"]])
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 10, 16, 10)
    layout.setSpacing(3)
    head = QLabel(analytics.LEVEL_TITLES[finding["level"]].upper() + "  •  " + finding["area"])
    head.setObjectName("aiTag")
    title = QLabel(finding["title"])
    title.setObjectName("aiTitle")
    title.setWordWrap(True)
    layout.addWidget(head)
    layout.addWidget(title)
    if finding["detail"]:
        detail = QLabel(finding["detail"])
        detail.setWordWrap(True)
        detail.setObjectName("aiText")
        layout.addWidget(detail)
    if finding["action"]:
        action = QLabel("→ " + finding["action"])
        action.setWordWrap(True)
        action.setObjectName("aiAction")
        layout.addWidget(action)
    return card


def make_score_cell(score, level):
    """Ячейка таблицы: тонкая полоса + число."""
    cell = QWidget()
    row = QHBoxLayout(cell)
    row.setContentsMargins(6, 0, 6, 0)
    row.setSpacing(10)
    bar = QProgressBar()
    bar.setRange(0, 100)
    bar.setValue(score)
    bar.setTextVisible(False)
    bar.setFixedWidth(110)
    bar.setStyleSheet("QProgressBar::chunk { background-color: " + LEVEL_COLORS[level] + "; }")
    number = QLabel(str(score))
    number.setStyleSheet("font-weight: bold; color: " + LEVEL_COLORS[level] + "; background: transparent;")
    row.addWidget(bar)
    row.addWidget(number)
    row.addStretch()
    return cell


SCAN_STEPS = [
    "Читаю карточки сотрудников…",
    "Проверяю трудовые договоры…",
    "Считаю баланс отпусков…",
    "Сравниваю зарплаты по должностям…",
    "Оцениваю риски по отделам…",
    "Формирую рекомендации…",
]


class AIAnalysisPage(QWidget):
    """Автоматический анализ кадровых данных: индекс, риски, сотрудники в зоне внимания, отделы."""

    def __init__(self, user_id=None):
        super().__init__()
        self.user_id = user_id
        self.result = None
        self.scan_step = 0
        self.filter_level = None

        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page.addWidget(scroll)
        self.page_scroll = scroll
        content = QWidget()
        scroll.setWidget(content)
        self.page_content = content
        scroll.viewport().installEventFilter(self)  # следим за высотой окна, см. fit_chat_height
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(16)
        self.page_layout = layout

        header, subtitle = make_page_header(
            "AI-АНАЛИЗ", "Умный анализ кадров",
            "Система сама просматривает данные и подсказывает, на что обратить внимание")
        layout.addLayout(header)
        self.header_layout = header

        # ---- верхняя «героическая» панель
        hero = QFrame()
        hero.setObjectName("aiHero")
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(28, 22, 28, 22)
        hero_layout.setSpacing(28)
        self.gauge = GaugeWidget()
        hero_layout.addWidget(self.gauge)

        right = QVBoxLayout()
        right.setSpacing(6)
        title = QLabel("Индекс кадрового порядка")
        title.setObjectName("aiHeroTitle")
        self.status_label = QLabel("")
        self.status_label.setObjectName("aiHeroStatus")
        self.headline_label = QLabel("")
        self.headline_label.setObjectName("aiHeroText")
        self.headline_label.setWordWrap(True)
        self.scan_label = QLabel("")
        self.scan_label.setObjectName("aiScan")
        self.scan_bar = QProgressBar()
        self.scan_bar.setRange(0, len(SCAN_STEPS))
        self.scan_bar.setTextVisible(False)
        self.scan_label.hide()
        self.scan_bar.hide()
        buttons = QHBoxLayout()
        self.run_button = QPushButton("Запустить анализ")
        self.run_button.setObjectName("primaryButton")
        self.run_button.setCursor(Qt.PointingHandCursor)
        self.run_button.clicked.connect(self.start_scan)
        self.export_button = QPushButton("Экспорт результатов")
        self.export_button.setObjectName("outlineButton")
        self.export_button.setCursor(Qt.PointingHandCursor)
        self.export_button.clicked.connect(self.export_results)
        self.stamp = QLabel("")
        self.stamp.setObjectName("expertMuted")
        buttons.addWidget(self.run_button)
        buttons.addWidget(self.export_button)
        buttons.addWidget(self.stamp)
        buttons.addStretch()
        right.addWidget(title)
        right.addWidget(self.status_label)
        right.addWidget(self.headline_label)
        right.addSpacing(4)
        right.addWidget(self.scan_label)
        right.addWidget(self.scan_bar)
        right.addLayout(buttons)
        hero_layout.addLayout(right, 1)
        layout.addWidget(hero)
        self.hero = hero

        self.scan_timer = QTimer(self)
        self.scan_timer.timeout.connect(self.scan_tick)

        # ---- вкладки
        self.tabs = QTabWidget()
        self.tabs.setMinimumHeight(440)
        self.tabs.addTab(self.build_findings_tab(), "Выводы")
        self.tabs.addTab(self.build_people_tab(), "Сотрудники в зоне внимания")
        self.tabs.addTab(self.build_departments_tab(), "Отделы")
        self.tabs.addTab(self.build_assistant_tab(), "AI-помощник")
        self.tabs.addTab(self.build_resume_tab(), "Резюме кандидата")
        self.tabs.setCornerWidget(self.build_key_button(), Qt.Corner.TopRightCorner)
        layout.addWidget(self.tabs, 1)
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.on_tab_changed(self.tabs.currentIndex())

        self.refresh()

    def on_tab_changed(self, index):
        """На вкладке «AI-помощник» прячем верхние панели: чат занимает весь экран, поле ввода всегда внизу
        и до него не нужно листать."""
        chat_mode = self.tabs.widget(index) is self.chat
        # высоту вкладок задаёт только открытая: иначе длинные «Выводы» растягивают чат за край экрана
        for i in range(self.tabs.count()):
            vertical = QSizePolicy.Policy.Preferred if i == index else QSizePolicy.Policy.Ignored
            self.tabs.widget(i).setSizePolicy(QSizePolicy.Policy.Preferred, vertical)
            self.tabs.widget(i).updateGeometry()
        self.tabs.setMinimumHeight(340 if chat_mode else 440)
        if chat_mode:
            QTimer.singleShot(0, self.chat.input.setFocus)
        self.fit_chat_height()
        self.hero.setVisible(not chat_mode)
        self.page_layout.setContentsMargins(16, 8, 16, 8) if chat_mode else self.page_layout.setContentsMargins(30, 24, 30, 24)
        QTimer.singleShot(0, lambda: self.page_scroll.verticalScrollBar().setValue(0))
        for i in range(self.header_layout.count()):
            item = self.header_layout.itemAt(i)
            if item.widget() is not None:
                item.widget().setVisible(not chat_mode)
            elif item.layout() is not None:
                for j in range(item.layout().count()):
                    inner = item.layout().itemAt(j).widget()
                    if inner is not None:
                        inner.setVisible(not chat_mode)

    def fit_chat_height(self):
        """В чате страница не прокручивается: её высота равна видимой области, поэтому поле ввода
        всегда внизу экрана, а листается только переписка."""
        if not hasattr(self, "chat"):
            return
        if self.tabs.currentWidget() is self.chat:
            self.page_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self.page_content.setFixedHeight(self.page_scroll.viewport().height())
        else:  # на остальных вкладках всё как раньше
            self.page_content.setMinimumHeight(0)
            self.page_content.setMaximumHeight(16777215)
            self.page_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Resize and watched is self.page_scroll.viewport():
            self.fit_chat_height()
        return super().eventFilter(watched, event)

    # ----- построение вкладок -----
    def build_findings_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.chip_group = QButtonGroup(self)
        self.chips = {}
        for key, text in ((None, "Все"), (analytics.RISK, "Риски"), (analytics.WARN, "Внимание"), (analytics.INFO, "Информация")):
            chip = QPushButton(text)
            chip.setObjectName("chipButton")
            chip.setCheckable(True)
            chip.setCursor(Qt.PointingHandCursor)
            chip.clicked.connect(lambda checked, k=key: self.set_filter(k))
            self.chip_group.addButton(chip)
            self.chips[key] = chip
            chips.addWidget(chip)
        self.chips[None].setChecked(True)
        chips.addStretch()
        layout.addLayout(chips)
        self.findings_host = QWidget()
        self.findings_layout = QVBoxLayout(self.findings_host)
        self.findings_layout.setContentsMargins(0, 0, 0, 0)
        self.findings_layout.setSpacing(8)
        layout.addWidget(self.findings_host)
        layout.addStretch()
        return tab

    def build_people_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        note = QLabel("Индекс внимания 0–100 считается по понятным правилам: договор, остаток отпуска, зарплата относительно "
                      "коллег, адаптация. Чем выше, тем скорее стоит заняться этим сотрудником.")
        note.setObjectName("expertInfo")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.people_table = make_table(["Сотрудник", "Отдел", "Индекс внимания", "Причины"])
        self.people_table.setSortingEnabled(False)  # в колонке «Индекс внимания» виджет-бейдж, сортировка его не двигает
        self.people_table.verticalHeader().setDefaultSectionSize(52)
        header = self.people_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.people_table, 1)
        return tab

    def build_departments_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(14, 14, 14, 14)
        note = QLabel("Тепловая карта: чем краснее ячейка, тем сильнее отклонение. Помогает быстро увидеть отдел, где что-то не так.")
        note.setObjectName("expertInfo")
        note.setWordWrap(True)
        layout.addWidget(note)
        self.dep_table = make_table(["Отдел", "Сотрудников", "Ср. зарплата", "Ср. остаток отпуска, дн.",
                                     "Без договора", "В отпуске сейчас", "Индекс внимания"])
        self.dep_table.verticalHeader().setDefaultSectionSize(48)
        layout.addWidget(self.dep_table, 1)
        return tab

    def build_key_button(self):
        """Кнопка ключа API осталась в углу вкладок: он нужен AI-помощнику и анализу резюме."""
        key_button = QPushButton("Ключ API…")
        key_button.setObjectName("outlineButton")
        key_button.clicked.connect(self.set_key)
        return key_button

    def build_assistant_tab(self):
        self.chat = ChatWidget(self.user_id, self.chat_context, lambda: self.ai_ready("AI-помощник"))
        return self.chat

    def build_resume_tab(self):
        self.resume = ResumeWidget(self.user_id, lambda: self.ai_ready("Анализ резюме"))
        return self.resume

    def chat_context(self):
        """Свежая обезличенная сводка для вопроса пользователя."""
        self.compute()
        return analytics.build_llm_summary(self.result)

    def ai_ready(self, title):
        """Можно ли отправлять данные во внешнюю модель: есть согласие в профиле и ключ API."""
        if self.user_id is not None and not auth.get_consents(self.user_id)["ai"]:
            QMessageBox.information(self, title, "В профиле выключено «Разрешаю обезличенный AI-анализ». "
                                    "Включите его, чтобы отправлять данные во внешнюю модель.")
            return False
        if not ai_client.get_api_key():
            QMessageBox.information(self, title, "Сначала укажите ключ API (кнопка «Ключ API…» справа над вкладками) или задайте переменную окружения GEMINI_API_KEY.")
            return False
        return True

    # ----- анализ и отрисовка -----
    def refresh(self, *_):
        """Мгновенный пересчёт (при открытии страницы)."""
        if self.scan_timer.isActive():
            return
        self.compute()
        self.render(animate=True)

    def compute(self):
        try:
            self.result = analytics.analyze()
            self.scores = analytics.employee_scores()
            self.departments = analytics.department_stats()
        except Exception as error:
            QMessageBox.warning(self, "AI-анализ", "Не удалось выполнить анализ: " + str(error))
            self.result = None

    def render(self, animate=True):
        if self.result is None:
            return
        result = self.result
        self.gauge.set_value(result["score"], animate)
        self.status_label.setText(analytics.score_label(result["score"]))
        self.headline_label.setText(analytics.headline(result))
        self.stamp.setText("Анализ выполнен " + datetime.now().strftime("%d.%m.%Y в %H:%M"))
        self.update_chip_counts()
        self.render_findings(animate)
        self.render_people()
        self.render_departments()

    def export_results(self):
        """Сохраняет результаты AI-анализа (индекс, находки, сотрудники в зоне внимания) в CSV-файл."""
        if self.result is None:
            QMessageBox.information(self, "Экспорт", "Сначала запустите анализ.")
            return
        name = "ai_analiz_" + datetime.now().strftime("%Y%m%d_%H%M") + ".csv"
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт результатов анализа", name, "CSV (*.csv)")
        if not path:
            return
        try:
            import csv
            with open(path, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["Индекс кадрового порядка", self.result["score"]])
                writer.writerow(["Сформировано", datetime.now().strftime("%d.%m.%Y %H:%M")])
                writer.writerow([])
                writer.writerow(["Тип", "Раздел", "Сообщение", "Детали", "Что сделать"])
                for finding in self.result["findings"]:
                    writer.writerow([finding["level"], finding["area"], finding["title"],
                                      finding.get("detail", ""), finding.get("action", "")])
                writer.writerow([])
                writer.writerow(["Сотрудник", "Отдел", "Индекс внимания", "Причины"])
                for row in self.scores:
                    if row["score"] > 0:
                        writer.writerow([row["name"], row["department"], row["score"], "; ".join(row["factors"])])
            QMessageBox.information(self, "HRDesk", "Результаты анализа сохранены:\n" + path)
        except OSError as error:
            QMessageBox.warning(self, "Ошибка", "Не удалось сохранить файл: " + str(error))

    def update_chip_counts(self):
        counts = {}
        for f in self.result["findings"]:
            counts[f["level"]] = counts.get(f["level"], 0) + 1
        titles = {None: "Все", analytics.RISK: "Риски", analytics.WARN: "Внимание", analytics.INFO: "Информация"}
        for key, chip in self.chips.items():
            total = len(self.result["findings"]) if key is None else counts.get(key, 0)
            chip.setText(titles[key] + "  " + str(total))

    def set_filter(self, level):
        self.filter_level = level
        self.render_findings(animate=True)

    def render_findings(self, animate=True):
        while self.findings_layout.count():
            item = self.findings_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        shown = 0
        for finding in self.result["findings"]:
            if self.filter_level is not None:
                # «ОК» показываем вместе с информацией
                level = analytics.INFO if finding["level"] == analytics.OK else finding["level"]
                if level != self.filter_level:
                    continue
            card = make_finding_card(finding)
            self.findings_layout.addWidget(card)
            if animate:
                fade_in(card, 320, min(shown, 10) * 60)
            shown += 1
        if shown == 0:
            empty = QLabel("В этой категории замечаний нет.")
            empty.setObjectName("panelSubtitle")
            self.findings_layout.addWidget(empty)

    def render_people(self):
        rows = [r for r in self.scores if r["score"] > 0][:40]
        self.people_table.setRowCount(len(rows))
        for i, row in enumerate(rows):
            self.people_table.setItem(i, 0, QTableWidgetItem(row["name"]))
            self.people_table.setItem(i, 1, QTableWidgetItem(row["department"]))
            self.people_table.setItem(i, 2, QTableWidgetItem(""))
            self.people_table.setCellWidget(i, 2, make_score_cell(row["score"], row["level"]))
            self.people_table.setItem(i, 3, QTableWidgetItem("; ".join(row["factors"])))

    def render_departments(self):
        rows = self.departments
        self.dep_table.setSortingEnabled(False)
        self.dep_table.setRowCount(len(rows))
        max_left = max([r["avg_left"] for r in rows] + [1])
        for i, r in enumerate(rows):
            values = [r["name"], str(r["count"]), format(r["avg_salary"], ",").replace(",", " ") + " ₸",
                      str(r["avg_left"]), str(r["no_contract"]), str(r["on_leave"]), str(r["attention"])]
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                if j == 3:
                    item.setBackground(heat_color(r["avg_left"] / max_left * 0.9))
                elif j == 4:
                    item.setBackground(heat_color(min(1.0, r["no_contract"] / 2.0)))
                elif j == 6:
                    item.setBackground(heat_color(r["attention"] / 50.0))
                self.dep_table.setItem(i, j, item)
        self.dep_table.setSortingEnabled(True)

    # ----- «сканирование» -----
    def start_scan(self):
        if self.scan_timer.isActive():
            return
        self.run_button.setEnabled(False)
        self.scan_step = 0
        self.scan_bar.setValue(0)
        self.scan_label.setText(SCAN_STEPS[0])
        self.scan_label.show()
        self.scan_bar.show()
        self.gauge.set_value(0, animate=False)
        self.scan_timer.start(430)

    def scan_tick(self):
        self.scan_step += 1
        self.scan_bar.setValue(self.scan_step)
        if self.scan_step < len(SCAN_STEPS):
            self.scan_label.setText(SCAN_STEPS[self.scan_step])
            return
        self.scan_timer.stop()
        self.scan_label.hide()
        self.scan_bar.hide()
        self.run_button.setEnabled(True)
        self.compute()
        self.render(animate=True)

    # ----- внешняя модель -----
    def set_key(self):
        current = ai_client.get_api_key()
        text, ok = QInputDialog.getText(
            self, "Ключ API", "Вставьте ключ API: Google Gemini (AQ.… / AIza…, есть бесплатный тариф) или Anthropic (sk-ant-…).\nХранится в базе программы на этом компьютере.\n"
            "Оставьте пустым, чтобы удалить ключ.", QLineEdit.EchoMode.Password, "" if current else "")
        if ok:
            ai_client.save_api_key(text)
            QMessageBox.information(self, "HRDesk", "Ключ сохранён." if text.strip() else "Ключ удалён.")


# =====================================================================  Обмен данными между HR
class ExchangePage(QWidget):
    def __init__(self, user_id, changed_callback=None):
        super().__init__()
        self.user_id = user_id
        self.changed_callback = changed_callback
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(14)
        header, subtitle = make_page_header(
            "ОБМЕН ДАННЫМИ", "Обмен данными с другими HR",
            "Отправляйте сотрудников, договоры и отпуска коллегам и принимайте данные от них")
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.messenger = messenger.MessengerWidget(user_id, changed_callback)
        self.tabs.addTab(self.messenger, "Чат")
        self.tabs.addTab(self.build_send_tab(), "Отправить данные")
        layout.addWidget(self.tabs, 1)
        self.refresh()

    # ----- вкладка «Отправить» -----
    def build_send_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        layout.addWidget(self.label("1. Что отправить"))
        self.check_employees = QCheckBox("Сотрудники (карточки, отдел, должность, зарплата)")
        self.check_contracts = QCheckBox("Трудовые договоры (все из базы, вместе с прикреплёнными файлами)")
        self.check_vacations = QCheckBox("Отпуска")
        self.check_employees.setChecked(True)
        self.check_contracts.setChecked(True)
        for box in (self.check_employees, self.check_contracts, self.check_vacations):
            layout.addWidget(box)

        layout.addWidget(self.label("2. Кому"))
        row = QHBoxLayout()
        self.recipient = QComboBox()
        self.recipient.currentIndexChanged.connect(self.on_recipient_changed)
        self.recipient.setMinimumWidth(260)
        row.addWidget(QLabel("HR в системе:"))
        row.addWidget(self.recipient, 1)
        layout.addLayout(row)
        row2 = QHBoxLayout()
        self.email = QComboBox()
        self.email.setEditable(True)
        self.email.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.email.lineEdit().setPlaceholderText("Выберите почту из списка или впишите любую")
        self.email.activated.connect(lambda i: self.email.setEditText(self.email.itemData(i) or self.email.currentText()))
        row2.addWidget(QLabel("Email:"))
        row2.addWidget(self.email, 1)
        layout.addLayout(row2)
        self.subject = QLineEdit()
        self.subject.setPlaceholderText("Тема (необязательно)")
        layout.addWidget(self.subject)

        buttons = QHBoxLayout()
        send_button = QPushButton("Отправить HR в HRDesk")
        send_button.setObjectName("darkButton")
        send_button.clicked.connect(self.send_internal)
        file_button = QPushButton("Сохранить файл для передачи")
        file_button.setObjectName("outlineButton")
        file_button.clicked.connect(self.save_file)
        mail_button = QPushButton("Отправить по e-mail")
        mail_button.setObjectName("outlineButton")
        mail_button.clicked.connect(self.send_email)
        from_file = QPushButton("Импорт из файла .hrdesk")
        from_file.setObjectName("outlineButton")
        from_file.clicked.connect(self.import_from_file)
        for b in (send_button, file_button, mail_button, from_file):
            buttons.addWidget(b)
        buttons.addStretch()
        layout.addLayout(buttons)

        hint = QLabel("• «Отправить HR в HRDesk» — коллега получит их файлом во вкладке «Чат» "
                      "(если вы работаете с одной базой hrdesk.db).\n"
                      "• Если коллега на другом компьютере — сохраните файл .hrdesk или отправьте его по e-mail: "
                      "почтовая программа откроется с готовым письмом, останется прикрепить файл. "
                      "Получатель загрузит его кнопкой «Импорт из файла .hrdesk».\n"
                      "• Записи, которые у получателя уже есть, не дублируются.")
        hint.setWordWrap(True)
        hint.setObjectName("expertInfo")
        layout.addWidget(hint)
        layout.addStretch()
        return tab

    def label(self, text):
        label = QLabel(text)
        label.setObjectName("panelTitle")
        return label

    def selected_kinds(self):
        kinds = []
        if self.check_employees.isChecked():
            kinds.append("employees")
        if self.check_contracts.isChecked():
            kinds.append("contracts")
        if self.check_vacations.isChecked():
            kinds.append("vacations")
        return kinds

    def make_package(self):
        if not auth.get_consents(self.user_id)["sharing"]:
            QMessageBox.information(self, "Обмен данными", "В профиле выключено «Разрешаю делиться данными с другими HR». "
                                    "Включите его, чтобы отправлять данные.")
            return None
        kinds = self.selected_kinds()
        if not kinds:
            QMessageBox.warning(self, "Обмен данными", "Отметьте, что нужно отправить.")
            return None
        if "contracts" in kinds or "vacations" in kinds:
            # договоры и отпуска привязываются к сотрудникам, поэтому сотрудники нужны получателю
            if "employees" not in kinds:
                answer = QMessageBox.question(
                    self, "Обмен данными",
                    "Договоры и отпуска привязываются к сотрудникам. Если этих сотрудников нет у получателя, "
                    "записи не загрузятся. Отправить без сотрудников?")
                if answer != QMessageBox.StandardButton.Yes:
                    return None
        user = get_user_by_id(self.user_id)
        package = data_io.build_package(kinds, user["name"], user["email"])
        if not any(package["data"].values()):
            QMessageBox.information(self, "Обмен данными", "Выбранные разделы пусты — отправлять нечего.")
            return None
        return package

    def default_subject(self):
        return self.subject.text().strip() or ("Данные HRDesk от " + datetime.now().strftime("%d.%m.%Y"))

    def send_internal(self):
        recipient_id = self.recipient.currentData()
        if recipient_id is None:
            QMessageBox.warning(self, "Обмен данными", "Нет других HR в системе. Пусть коллега зарегистрируется "
                                "в HRDesk или используйте файл / e-mail.")
            return
        package = self.make_package()
        if package is None:
            return
        answer = QMessageBox.question(
            self, "Отправка", "Отправить " + data_io.package_summary(package) + "\nполучателю: " + self.recipient.currentText() +
            "?\n\nВ данных есть персональные сведения (в том числе зарплаты).")
        if answer != QMessageBox.StandardButton.Yes:
            return
        messenger.send(self.user_id, recipient_id, self.default_subject(),
                       "hrdesk_" + datetime.now().strftime("%Y%m%d_%H%M") + data_io.PACKAGE_EXTENSION,
                       data_io.package_to_text(package).encode("utf-8"))
        QMessageBox.information(self, "HRDesk", "Данные отправлены в чат.")
        self.refresh()

    def write_package_file(self, package, suggested_name):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить пакет данных", suggested_name,
                                              "Пакет HRDesk (*" + data_io.PACKAGE_EXTENSION + ")")
        if not path:
            return None
        if not path.lower().endswith(data_io.PACKAGE_EXTENSION):
            path += data_io.PACKAGE_EXTENSION
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(data_io.package_to_text(package))
        except OSError as error:
            QMessageBox.warning(self, "Ошибка", "Не удалось сохранить файл: " + str(error))
            return None
        return path

    def save_file(self):
        package = self.make_package()
        if package is None:
            return
        name = "hrdesk_" + datetime.now().strftime("%Y%m%d_%H%M")
        path = self.write_package_file(package, name)
        if path:
            QMessageBox.information(self, "HRDesk", "Файл сохранён:\n" + path +
                                    "\n\nПередайте его коллеге: он загрузит его кнопкой «Импорт из файла .hrdesk».")

    def send_email(self):
        address = self.email.currentText().strip()
        if " — " in address or "  —  " in address:
            address = address.split("—")[0].strip()
        if not address:
            QMessageBox.warning(self, "Обмен данными", "Выберите почту получателя из списка или впишите её.")
            return
        if not auth.is_email_correct(address):
            QMessageBox.warning(self, "Обмен данными", "Неверный формат email получателя.")
            return
        package = self.make_package()
        if package is None:
            return
        user = get_user_by_id(self.user_id)
        name = "hrdesk_" + datetime.now().strftime("%Y%m%d_%H%M")
        body = ("Здравствуйте!\n\nВо вложении данные из HRDesk (" + data_io.package_summary(package) + ").\n"
                "Чтобы загрузить: HRDesk → Обмен данными → Отправить данные → Импорт из файла .hrdesk.\n\n" + user["name"])

        if auth.smtp_is_configured():
            import tempfile
            path = os.path.join(tempfile.mkdtemp(), name + data_io.PACKAGE_EXTENSION)
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(data_io.package_to_text(package))
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
                sent, error = auth.send_email(address, self.default_subject(), body, [path])
            except OSError as error_:
                sent, error = False, str(error_)
            finally:
                QApplication.restoreOverrideCursor()
                try:
                    os.remove(path)
                except OSError:
                    pass
            if sent:
                QMessageBox.information(self, "HRDesk", "Файл отправлен на " + address + ".")
                return
            QMessageBox.warning(self, "Обмен данными", "Не удалось отправить письмо: " + str(error) +
                                "\n\nСейчас откроется запасной вариант: файл и письмо в вашей почтовой программе.")

        path = self.write_package_file(package, name)
        if not path:
            return
        url = "mailto:" + urllib.parse.quote(address) + "?subject=" + urllib.parse.quote(self.default_subject()) + \
              "&body=" + urllib.parse.quote(body)
        QDesktopServices.openUrl(QUrl(url))
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))
        QMessageBox.information(self, "HRDesk", "Письмо подготовлено в вашей почтовой программе.\n"
                                "Прикрепите к нему файл:\n" + path + "\n\nМы открыли папку с файлом.")

    def on_recipient_changed(self, *_):
        row = self.recipient.currentIndex()
        if row >= 0:
            self.email.setEditText(self.recipient.itemData(row, Qt.ItemDataRole.UserRole + 1) or "")

    # ----- импорт из файла -----
    def import_from_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Выберите файл от коллеги", "",
                                              "Пакет HRDesk (*" + data_io.PACKAGE_EXTENSION + ");;Все файлы (*)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                package = data_io.parse_package(f.read())
        except (OSError, UnicodeDecodeError) as error:
            QMessageBox.warning(self, "Импорт", "Не удалось прочитать файл: " + str(error))
            return
        except ValueError as error:
            QMessageBox.warning(self, "Импорт", str(error))
            return
        sender = package.get("sender", {})
        answer = QMessageBox.question(
            self, "Загрузить данные?",
            "Файл от: " + str(sender.get("name", "неизвестно")) + " (" + str(sender.get("email", "")) + ")\n"
            "Создан: " + str(package.get("created_at", "")) + "\nСодержимое: " + data_io.package_summary(package) +
            "\n\nЗагрузить в вашу базу?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            stats = data_io.apply_package(package)
        except Exception as error:
            QMessageBox.warning(self, "Импорт", "Не удалось загрузить данные: " + str(error))
            return
        QMessageBox.information(self, "Данные загружены", data_io.stats_text(stats))
        self.refresh()

    # ----- обновление -----
    def refresh(self, *_):
        self.messenger.refresh()
        current = self.recipient.currentData()
        self.recipient.blockSignals(True)
        self.recipient.clear()
        for user in run_select("SELECT id, name, email FROM users WHERE id != ? AND role != ? ORDER BY name",
                               (self.user_id, auth.ROLE_MANAGER)):
            self.recipient.addItem(user["name"] + " (" + user["email"] + ")", user["id"])
            self.recipient.setItemData(self.recipient.count() - 1, user["email"], Qt.ItemDataRole.UserRole + 1)
        if current is not None:
            index = self.recipient.findData(current)
            if index >= 0:
                self.recipient.setCurrentIndex(index)
        self.recipient.blockSignals(False)
        typed = self.email.currentText()
        self.email.clear()
        for user in run_select("SELECT name, email FROM users ORDER BY name"):
            self.email.addItem(user["email"] + "  —  " + user["name"], user["email"])
        self.email.setCurrentIndex(-1)
        self.email.setEditText(typed)

        if self.changed_callback:
            self.changed_callback()
