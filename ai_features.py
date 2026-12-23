"""AI внутри рабочих экранов: подбор дат отпуска."""
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QComboBox, QSpinBox, QPushButton, QFrame, QMessageBox,
)

import analytics
from animations import fade_in
from database import run_select, run_change
from ui_helpers import format_date
from vacation_logic import vacation_balance


class VacationAdviceDialog(QDialog):
    """Подбирает три варианта дат отпуска так, чтобы в отделе одновременно отсутствовало меньше людей."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("AI-подбор дат отпуска")
        self.setMinimumWidth(560)
        self.created = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(10)

        title = QLabel("Подбор дат отпуска")
        title.setObjectName("panelTitle")
        note = QLabel("Выберите сотрудника и число дней — система найдёт периоды, когда коллеги из отдела почти не отсутствуют.")
        note.setObjectName("panelSubtitle")
        note.setWordWrap(True)
        layout.addWidget(title)
        layout.addWidget(note)

        row = QHBoxLayout()
        self.employee_box = QComboBox()
        balances = {b["id"]: b for b in vacation_balance(date.today().year)}
        for emp in run_select("SELECT id, first_name, last_name FROM employees WHERE status = 'Активен' ORDER BY last_name, first_name"):
            left = balances[emp["id"]]["left"] if emp["id"] in balances else 0
            self.employee_box.addItem(emp["last_name"] + " " + emp["first_name"] + "  (осталось " + str(left) + " дн.)", emp["id"])
        self.days_box = QSpinBox()
        self.days_box.setRange(1, 60)
        self.days_box.setValue(14)
        self.days_box.setSuffix(" дн.")
        search = QPushButton("Подобрать")
        search.setObjectName("darkButton")
        search.clicked.connect(self.search)
        row.addWidget(self.employee_box, 1)
        row.addWidget(self.days_box)
        row.addWidget(search)
        layout.addLayout(row)

        self.summary = QLabel("")
        self.summary.setObjectName("aiBanner")
        self.summary.setWordWrap(True)
        self.summary.hide()
        layout.addWidget(self.summary)

        self.options_layout = QVBoxLayout()
        self.options_layout.setSpacing(8)
        layout.addLayout(self.options_layout)
        layout.addStretch()

        close = QPushButton("Закрыть")
        close.setObjectName("outlineButton")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)

    def clear_options(self):
        while self.options_layout.count():
            item = self.options_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def search(self):
        self.clear_options()
        employee_id = self.employee_box.currentData()
        if employee_id is None:
            return
        days = self.days_box.value()
        result = analytics.suggest_vacation_windows(employee_id, days)
        if "error" in result:
            QMessageBox.warning(self, "Подбор дат", result["error"])
            return

        text = "Осталось дней отпуска: " + str(result["left"]) + ". "
        if not result["enough"]:
            text += "Запрошено " + str(days) + " — это больше остатка. "
        text += "Коллег в отделе: " + str(result["colleagues"]) + "."
        self.summary.setText(text)
        self.summary.setObjectName("aiBannerWarn" if not result["enough"] else "aiBanner")
        self.summary.style().unpolish(self.summary)
        self.summary.style().polish(self.summary)
        self.summary.show()

        if not result["options"]:
            empty = QLabel("Подходящих периодов не нашлось.")
            empty.setObjectName("panelSubtitle")
            self.options_layout.addWidget(empty)
            return
        for index, option in enumerate(result["options"]):
            card = self.make_option(employee_id, option, index == 0)
            self.options_layout.addWidget(card)
            fade_in(card, 300, index * 90)

    def make_option(self, employee_id, option, best):
        card = QFrame()
        card.setObjectName("optionCard")
        row = QHBoxLayout(card)
        row.setContentsMargins(16, 12, 16, 12)
        left = QVBoxLayout()
        left.setSpacing(2)
        head = QLabel(("Лучший вариант  •  " if best else "") + format_date(option["start"].isoformat()) + " — " + format_date(option["end"].isoformat()))
        head.setObjectName("aiTitle")
        if option["free"]:
            detail = "Никто из отдела в это время не отсутствует"
        else:
            detail = "Пересечение с коллегами: " + ", ".join(option["people"][:3]) + " (" + str(option["overlap_days"]) + " чел.-дн.)"
        sub = QLabel(detail)
        sub.setObjectName("aiText")
        sub.setWordWrap(True)
        left.addWidget(head)
        left.addWidget(sub)
        row.addLayout(left, 1)
        create = QPushButton("Создать заявку")
        create.setObjectName("outlineButton")
        create.clicked.connect(lambda: self.create_request(employee_id, option))
        row.addWidget(create)
        return card

    def create_request(self, employee_id, option):
        run_change("INSERT INTO vacations (employee_id, start_date, end_date, status) VALUES (?, ?, ?, 'Ожидает')",
                   (employee_id, option["start"].isoformat(), option["end"].isoformat()))
        self.created = True
        QMessageBox.information(self, "HRDesk", "Заявка создана со статусом «Ожидает». Одобрить её можно в списке заявок.")
        self.search()
