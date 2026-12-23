import os
import tempfile
from datetime import date

from PySide6.QtCore import Qt, QUrl, QRectF, QEvent
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QLineEdit, QComboBox, QDialog,
    QFormLayout, QTableWidgetItem, QMessageBox, QHeaderView, QTabWidget, QFileDialog, QSpinBox,
    QScrollArea, QGridLayout, QMenu,
)
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPen

from auth import is_email_correct
from style import ACCENT, ACCENT_TEXT, AMBER, BORDER, GREEN, MUTED, RED, SURFACE, SURFACE2, TEXT
from ai_features import VacationAdviceDialog
import contract_files
from contract_pdf import ContractPreviewDialog, load_contract
from data_io import import_file, save_template, export_csv, stats_text, KIND_TITLES
from database import run_select, run_change, DatabaseError
from ui_helpers import make_page_header, make_table, fill_table, make_stat_card, text_or_dash, format_date
from vacation_logic import parse_date, count_days, count_vacation_days, vacation_balance, approved_days


class DataDialog(QDialog):
    def __init__(self, title, fields, table_name, values=None):
        super().__init__()
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self.inputs = {}
        self.table_name = table_name
        layout = QVBoxLayout(self)
        form = QFormLayout()

        for field, label in fields:
            if field == "department_id":
                widget = QComboBox()
                widget.addItem("Не выбран", None)
                rows = run_select("SELECT id, name FROM departments ORDER BY name")
                for row in rows:
                    widget.addItem(row["name"], row["id"])
            elif field == "position_id":
                widget = QComboBox()
                widget.addItem("Не выбрана", None)
                rows = run_select("SELECT id, title FROM positions ORDER BY title")
                for row in rows:
                    widget.addItem(row["title"], row["id"])
            elif field == "employee_id":
                widget = QComboBox()
                rows = run_select("SELECT id, first_name, last_name FROM employees ORDER BY last_name")
                for row in rows:
                    widget.addItem(row["last_name"] + " " + row["first_name"], row["id"])
            elif field == "status":
                widget = QComboBox()
                if table_name == "employees":
                    widget.addItems(["Активен", "Неактивен"])
                elif table_name == "contracts":
                    widget.addItems(["Действует", "Истёк", "Ожидает подписания"])
                else:
                    widget.addItems(["Ожидает", "Одобрена", "Отклонена"])
            else:
                widget = QLineEdit()
                if "date" in field:
                    widget.setPlaceholderText("ГГГГ-ММ-ДД")
                elif field == "salary":
                    widget.setPlaceholderText("Например, 250000")
                elif field == "vacation_days":
                    widget.setPlaceholderText("Например, 24")
                elif field == "email":
                    widget.setPlaceholderText("example@mail.com")

            if values is not None:
                value = values[field]
                if isinstance(widget, QComboBox):
                    index = widget.findData(value)
                    if index >= 0:
                        widget.setCurrentIndex(index)
                elif value is not None:
                    widget.setText(str(value))
            self.inputs[field] = widget
            form.addRow(label, widget)

        self.form = form  # наследники (например, окно договора) могут добавить свои строки
        layout.addLayout(form)
        buttons = QHBoxLayout()
        save_button = QPushButton("Сохранить")
        cancel_button = QPushButton("Отмена")
        save_button.setObjectName("darkButton")
        cancel_button.setObjectName("outlineButton")
        save_button.clicked.connect(self.accept)
        cancel_button.clicked.connect(self.reject)
        buttons.addWidget(save_button)
        buttons.addWidget(cancel_button)
        layout.addLayout(buttons)

    def get_data(self):
        data = {}
        for field, widget in self.inputs.items():
            if isinstance(widget, QComboBox):
                data[field] = widget.currentData()
            else:
                value = widget.text().strip()
                if field in ("salary", "vacation_days"):
                    value = 0 if value == "" else int(value)
                data[field] = value
        return data


REQUIRED_TEXT = ("first_name", "last_name", "name", "title", "number")
REQUIRED_DATES = ("signed_date", "start_date", "end_date")


class CrudPage(QWidget):
    dialog_class = DataDialog

    def __init__(self, title, table_name, fields, headers, query):
        super().__init__()
        self.table_name = table_name
        self.fields = fields
        self.headers = headers
        self.query = query
        self.main_layout = QVBoxLayout(self)
        layout = self.main_layout
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(14)
        header, subtitle = make_page_header("УПРАВЛЕНИЕ ПЕРСОНАЛОМ", title, "Просмотр и управление данными HRDesk")
        layout.addLayout(header)

        self.actions = QHBoxLayout()
        actions = self.actions
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по таблице...")
        self.search.textChanged.connect(self.refresh)
        actions.addWidget(self.search, 1)
        add_button = QPushButton("+ Добавить")
        edit_button = QPushButton("Изменить")
        delete_button = QPushButton("Удалить")
        add_button.setObjectName("darkButton")
        edit_button.setObjectName("outlineButton")
        delete_button.setObjectName("dangerButton")
        add_button.clicked.connect(self.add_record)
        edit_button.clicked.connect(self.edit_record)
        delete_button.clicked.connect(self.delete_record)
        actions.addWidget(add_button)
        actions.addWidget(edit_button)
        actions.addWidget(delete_button)
        layout.addLayout(actions)
        self.write_buttons = [add_button, edit_button, delete_button]

        self.table = make_table(headers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.table, 1)
        self.refresh()

    def add_action(self, text, callback, style="outlineButton", writes=False):
        """Добавляет дополнительную кнопку справа от поиска (до кнопок добавления/изменения/удаления).
        writes=True - кнопка меняет данные, руководителю (режим «только просмотр») она не показывается."""
        button = QPushButton(text)
        button.setObjectName(style)
        button.clicked.connect(callback)
        self.actions.insertWidget(self.actions.count() - 3, button)
        if writes:
            self.write_buttons.append(button)
        return button

    def set_read_only(self, read_only):
        """Режим «только просмотр» для роли «Руководитель»."""
        for button in self.write_buttons:
            button.setVisible(not read_only)

    # ----- данные таблицы -----
    def load_rows(self):
        """Строки для таблицы; первый элемент каждой строки - id записи."""
        return [list(row) for row in run_select(self.query)]

    def refresh(self, *_):
        rows = self.load_rows()
        search_text = self.search.text().strip().lower()
        visible = []
        for row in rows:
            row_text = " ".join([str(value) for value in row if value is not None]).lower()
            if search_text in row_text:
                visible.append(row)
        was_sorting = self.table.isSortingEnabled()
        self.table.setSortingEnabled(False)  # отключаем на время заполнения, иначе строки перемешаются
        self.table.setRowCount(len(visible))
        for row_number, row in enumerate(visible):
            for column in range(len(row)):
                item = QTableWidgetItem(text_or_dash(row[column]))
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, row[0])
                self.table.setItem(row_number, column, item)
        self.table.setSortingEnabled(was_sorting)
        self.after_refresh(visible)

    def after_refresh(self, rows):
        pass

    def selected_id(self):
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Внимание", "Сначала выберите запись")
            return None
        return self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)

    # ----- проверки перед сохранением -----
    def validate(self, data, record_id=None):
        """Возвращает текст ошибки (сохранение запрещено) или None."""
        for field, label in self.fields:
            value = data.get(field)
            if field in REQUIRED_TEXT and not value:
                return "Заполните поле «" + label + "»"
            if "date" in field:
                if not value and field in REQUIRED_DATES:
                    return "Заполните поле «" + label + "»"
                if value and parse_date(value) is None:
                    return "Поле «" + label + "»: дата должна быть в формате ГГГГ-ММ-ДД, например 2026-12-31"
            if field == "email" and value and not is_email_correct(value):
                return "Неверный формат почты"
            if field in ("salary", "vacation_days") and isinstance(value, int) and value < 0:
                return "Поле «" + label + "» не может быть отрицательным"
        return None

    def warn(self, data, record_id=None):
        """Возвращает текст предупреждения (можно сохранить после подтверждения) или None."""
        return None

    def save_dialog(self, dialog, record_id=None):
        try:
            data = dialog.get_data()
        except ValueError:
            QMessageBox.warning(self, "Ошибка", "Проверьте числовые поля")
            return
        error = self.validate(data, record_id)
        if error:
            QMessageBox.warning(self, "Проверьте данные", error)
            return
        warning = self.warn(data, record_id)
        if warning:
            answer = QMessageBox.question(self, "Внимание", warning + "\n\nВсё равно сохранить?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        try:
            if record_id is None:
                names = list(data.keys())
                sql = "INSERT INTO " + self.table_name + " (" + ", ".join(names) + ") VALUES (" + ", ".join(["?"] * len(names)) + ")"
                saved_id = run_change(sql, tuple(data.values()))
            else:
                parts = [name + " = ?" for name in data]
                sql = "UPDATE " + self.table_name + " SET " + ", ".join(parts) + " WHERE id = ?"
                run_change(sql, tuple(list(data.values()) + [record_id]))
                saved_id = record_id
            self.after_save(dialog, saved_id)
            self.refresh()
            QMessageBox.information(self, "HRDesk", "Запись добавлена" if record_id is None else "Запись изменена")
        except DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))
        except Exception as error:
            QMessageBox.warning(self, "Ошибка", str(error))

    def after_save(self, dialog, record_id):
        """Вызывается после сохранения записи (до обновления таблицы). Для дополнительных данных, например файлов."""
        pass

    def add_record(self):
        dialog = self.dialog_class("Добавить запись", self.fields, self.table_name)
        if dialog.exec():
            self.save_dialog(dialog)

    def edit_record(self):
        record_id = self.selected_id()
        if record_id is None:
            return
        rows = run_select("SELECT * FROM " + self.table_name + " WHERE id = ?", (record_id,))
        if not rows:
            return
        dialog = self.dialog_class("Изменить запись", self.fields, self.table_name, rows[0])
        if dialog.exec():
            self.save_dialog(dialog, record_id)

    def delete_record(self):
        record_id = self.selected_id()
        if record_id is None:
            return
        answer = QMessageBox.question(self, "Удаление", "Удалить выбранную запись?")
        if answer == QMessageBox.StandardButton.Yes:
            try:
                run_change("DELETE FROM " + self.table_name + " WHERE id = ?", (record_id,))
                self.refresh()
                QMessageBox.information(self, "HRDesk", "Запись удалена")
            except DatabaseError as error:
                QMessageBox.warning(self, "Ошибка базы данных", str(error))
            except Exception as error:
                QMessageBox.warning(self, "Ошибка", str(error))

    # ----- импорт / экспорт -----
    def run_import(self, kind):
        box = QMessageBox(self)
        box.setWindowTitle("Импорт: " + KIND_TITLES[kind])
        box.setText("Загрузите файл CSV или Excel (.xlsx). Названия колонок должны быть в первой строке.\n"
                    "Не знаете формат — скачайте шаблон.")
        choose = box.addButton("Выбрать файл", QMessageBox.ButtonRole.AcceptRole)
        template = box.addButton("Скачать шаблон", QMessageBox.ButtonRole.ActionRole)
        box.addButton("Отмена", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is template:
            path, _ = QFileDialog.getSaveFileName(self, "Сохранить шаблон", "шаблон_" + kind + ".csv", "CSV (*.csv)")
            if path:
                try:
                    save_template(kind, path)
                    QMessageBox.information(self, "HRDesk", "Шаблон сохранён:\n" + path +
                                            "\n\nЗаполните его и загрузите через «Импорт».")
                except OSError as error:
                    QMessageBox.warning(self, "Ошибка", str(error))
            return
        if clicked is not choose:
            return
        path, _ = QFileDialog.getOpenFileName(self, "Выберите файл для импорта", "", "Таблицы (*.csv *.xlsx);;Все файлы (*)")
        if not path:
            return
        try:
            stats = import_file(kind, path)
        except ValueError as error:
            QMessageBox.warning(self, "Импорт", str(error))
            return
        except Exception as error:
            QMessageBox.warning(self, "Импорт", "Не удалось прочитать файл: " + str(error))
            return
        self.refresh()
        QMessageBox.information(self, "Импорт завершён", stats_text(stats))

    def run_export(self, default_name):
        rows = []
        for row in self.load_rows():
            rows.append(row[1:])
        path, _ = QFileDialog.getSaveFileName(self, "Экспорт в CSV", default_name, "CSV (*.csv)")
        if not path:
            return
        try:
            export_csv(path, self.headers[1:], rows)
            QMessageBox.information(self, "HRDesk", "Файл сохранён:\n" + path)
        except OSError as error:
            QMessageBox.warning(self, "Ошибка", "Не удалось сохранить файл: " + str(error))


def people_word(n):
    """1 сотрудник, 2 сотрудника, 5 сотрудников."""
    if n % 10 == 1 and n % 100 != 11:
        return str(n) + " сотрудник"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return str(n) + " сотрудника"
    return str(n) + " сотрудников"


class DepartmentStaffDialog(QDialog):
    """Список сотрудников выбранного отдела."""

    def __init__(self, dept_id, dept_name, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Сотрудники отдела")
        self.setMinimumSize(640, 420)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        title = QLabel(text_or_dash(dept_name))
        title.setStyleSheet(f"color: {TEXT}; font-size: 22px; font-weight: bold;")
        layout.addWidget(title)
        rows = run_select(
            "SELECT e.last_name || ' ' || e.first_name, p.title, e.phone, e.status FROM employees e "
            "LEFT JOIN positions p ON p.id = e.position_id WHERE e.department_id = ? ORDER BY e.last_name, e.first_name",
            (dept_id,),
        )
        counter = QLabel(people_word(len(rows)))
        counter.setStyleSheet(f"color: {MUTED}; font-size: 13px;")
        layout.addWidget(counter)
        if rows:
            table = make_table(["Сотрудник", "Должность", "Телефон", "Статус"])
            fill_table(table, [[text_or_dash(value) for value in row] for row in rows])
            layout.addWidget(table, 1)
        else:
            empty = QLabel("В этом отделе пока нет сотрудников")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color: {MUTED}; font-size: 15px;")
            layout.addWidget(empty, 1)
        close = QPushButton("Закрыть")
        close.setObjectName("darkButton")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)


class DepartmentCard(QFrame):
    """Карточка отдела: название, код и число сотрудников. Клик выбирает отдел и показывает его сотрудников."""

    def __init__(self, dept_id, name, code, staff, on_click):
        super().__init__()
        self.dept_id = dept_id
        self.name = name
        self._on_click = on_click
        self.setObjectName("deptCard")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(150)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(8)
        top = QHBoxLayout()
        badge = QLabel(text_or_dash(code))
        badge.setStyleSheet(f"background: {ACCENT}; color: {ACCENT_TEXT}; border-radius: 9px; padding: 3px 10px; font-weight: bold; font-size: 12px;")
        top.addWidget(badge)
        top.addStretch()
        number = QLabel("№ " + str(dept_id))
        number.setStyleSheet(f"color: {MUTED}; font-size: 12px; background: transparent;")
        top.addWidget(number)
        layout.addLayout(top)
        layout.addStretch()
        title = QLabel(text_or_dash(name))
        title.setWordWrap(True)
        title.setStyleSheet(f"color: {TEXT}; font-size: 18px; font-weight: bold; background: transparent;")
        layout.addWidget(title)
        people = QLabel(people_word(staff))
        people.setStyleSheet(f"color: {MUTED}; font-size: 13px; background: transparent;")
        layout.addWidget(people)
        self.set_selected(False)

    def set_selected(self, selected):
        border = ACCENT if selected else BORDER
        width = 2 if selected else 1
        self.setStyleSheet(
            f"QFrame#deptCard {{ background: {SURFACE2 if selected else SURFACE}; border: {width}px solid {border}; border-radius: 16px; }}"
        )

    def mousePressEvent(self, event):
        self._on_click(self.dept_id)



class DepartmentsPage(CrudPage):
    """Отделы показываем карточками, а не таблицей. Таблица остаётся скрытой как источник данных:
    через неё работают выбор, правка и удаление записи (всё из CrudPage)."""

    CARD_WIDTH = 300

    def __init__(self):
        self.cards = []
        self.current_id = None
        self.ready = False
        super().__init__(
            "Отделы", "departments", [("name", "Название отдела"), ("code", "Код отдела")],
            ["ID", "Название", "Код", "Сотрудников"],
            "SELECT d.id, d.name, d.code, COUNT(e.id) FROM departments d "
            "LEFT JOIN employees e ON e.department_id = d.id GROUP BY d.id ORDER BY d.id",
        )
        self.search.setPlaceholderText("Поиск по отделам...")
        self.table.hide()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        holder = QWidget()
        self.grid = QGridLayout(holder)
        self.grid.setContentsMargins(0, 4, 0, 4)
        self.grid.setSpacing(16)
        self.scroll.setWidget(holder)
        self.main_layout.addWidget(self.scroll, 1)
        self.ready = True
        self.refresh()

    def after_refresh(self, rows):
        if not self.ready:
            return
        for card in self.cards:
            self.grid.removeWidget(card)
            card.hide()  # иначе старая карточка дорисовывается на прежнем месте до удаления
            card.setParent(None)
            card.deleteLater()
        self.cards = []
        for row in rows:
            card = DepartmentCard(row[0], row[1], row[2], row[3] or 0, self.open_department)
            self.cards.append(card)
        if self.current_id not in [c.dept_id for c in self.cards]:
            self.current_id = None
        self.place_cards()
        self.select_department(self.current_id)

    def place_cards(self):
        columns = max(1, self.scroll.viewport().width() // self.CARD_WIDTH)
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // columns, index % columns)
        for column in range(columns):
            self.grid.setColumnStretch(column, 1)
        self.grid.setRowStretch(len(self.cards) // columns + 1, 1)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.ready:
            self.place_cards()

    def select_department(self, dept_id):
        self.current_id = dept_id
        for card in self.cards:
            card.set_selected(card.dept_id == dept_id)
        self.table.clearSelection()
        for row in range(self.table.rowCount()):
            item = self.table.item(row, 0)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == dept_id:
                self.table.setCurrentCell(row, 0)
                self.table.selectRow(row)
                break

    def open_department(self, dept_id):
        """Клик по карточке: выбираем отдел (для кнопок «Изменить» и «Удалить») и показываем его сотрудников."""
        self.select_department(dept_id)
        name = next((c.name for c in self.cards if c.dept_id == dept_id), "")
        DepartmentStaffDialog(dept_id, name, self).exec()


class VacationRing(QWidget):
    """Кольцо с числом дней отпуска: чем больше дней, тем длиннее дуга (полный круг - 45 дней)."""

    def __init__(self, days, color):
        super().__init__()
        self.days = days
        self.color = color
        self.setFixedSize(64, 64)
        self.setToolTip("Отпуск: " + text_or_dash(days) + " дн.")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        area = QRectF(5, 5, 54, 54)
        painter.setPen(QPen(QColor(BORDER), 5))
        painter.drawEllipse(area)
        pen = QPen(QColor(self.color), 5)
        pen.setCapStyle(Qt.RoundCap)
        painter.setPen(pen)
        share = min((self.days or 0) / 45, 1)
        painter.drawArc(area, 90 * 16, -int(360 * 16 * share))
        font = painter.font()
        font.setPixelSize(17)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(TEXT))
        painter.drawText(QRectF(0, 12, 64, 26), Qt.AlignCenter, text_or_dash(self.days))
        font.setPixelSize(10)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(MUTED))
        painter.drawText(QRectF(0, 35, 64, 14), Qt.AlignCenter, "отпуск")


class EmployeeInfoDialog(QDialog):
    """Карточка сотрудника: контакты, работа, отпуск. Открывается по клику на кружок в «Должностях»."""

    def __init__(self, employee_id, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Сотрудник")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        rows = run_select(
            "SELECT e.*, p.title AS position_title, p.schedule AS schedule, d.name AS department_name "
            "FROM employees e LEFT JOIN positions p ON p.id = e.position_id "
            "LEFT JOIN departments d ON d.id = e.department_id WHERE e.id = ?", (employee_id,))
        if not rows:
            layout.addWidget(QLabel("Сотрудник не найден"))
            return
        e = rows[0]

        title = QLabel(e["last_name"] + " " + e["first_name"])
        title.setStyleSheet(f"color: {TEXT}; font-size: 22px; font-weight: bold;")
        layout.addWidget(title)

        balance = vacation_balance(date.today().year, employee_id)[0]
        salary = format(e["salary"] or 0, ",").replace(",", " ") + " ₸"
        contracts = run_select(
            "SELECT number, status FROM contracts WHERE employee_id = ? ORDER BY signed_date DESC", (employee_id,))
        vacations = run_select(
            "SELECT start_date, end_date, status FROM vacations WHERE employee_id = ? ORDER BY start_date DESC LIMIT 5",
            (employee_id,))

        form = QFormLayout()
        form.setHorizontalSpacing(24)
        form.setVerticalSpacing(8)

        def line(label, value):
            name = QLabel(label)
            name.setStyleSheet(f"color: {MUTED};")
            text = QLabel(text_or_dash(value))
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextSelectableByMouse)  # можно скопировать телефон или почту
            form.addRow(name, text)

        line("Должность", e["position_title"])
        line("Отдел", e["department_name"])
        line("График", e["schedule"])
        line("Статус", e["status"])
        line("Телефон", e["phone"])
        line("Email", e["email"])
        line("Дата приёма", format_date(e["hire_date"]))
        line("Зарплата", salary)
        line("Договор", "\n".join(c["number"] + " (" + c["status"] + ")" for c in contracts))
        line("Отпуск " + str(balance["year"]),
             f"положено {balance['total']}, одобрено {balance['taken']}, "
             f"ожидает {balance['pending']}, осталось {balance['left']} дн.")
        line("Последние заявки", "\n".join(
            format_date(v["start_date"]) + " – " + format_date(v["end_date"]) + ": " + v["status"] for v in vacations))
        layout.addLayout(form)

        close = QPushButton("Закрыть")
        close.setObjectName("darkButton")
        close.clicked.connect(self.accept)
        layout.addWidget(close, 0, Qt.AlignRight)


class PositionCard(QFrame):
    """Должность: кольцо отпуска, название, график и кто сейчас на ней работает."""

    def __init__(self, position_id, title, schedule, days, people, color, on_click, on_double_click):
        super().__init__()
        self.position_id = position_id
        self.color = color
        self._on_click = on_click
        self._on_double_click = on_double_click
        self.setObjectName("positionCard")
        self.setCursor(Qt.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(14)
        layout.addWidget(VacationRing(days, color), 0, Qt.AlignTop)

        info = QVBoxLayout()
        info.setSpacing(6)
        name = QLabel(text_or_dash(title))
        name.setWordWrap(True)
        name.setStyleSheet(f"color: {TEXT}; font-size: 17px; font-weight: bold; background: transparent;")
        info.addWidget(name)
        hours = QLabel("График " + text_or_dash(schedule))
        hours.setStyleSheet(f"color: {MUTED}; font-size: 13px; background: transparent;")
        info.addWidget(hours)

        team = QHBoxLayout()
        team.setSpacing(4)
        for person in people[:4]:
            circle = QPushButton((person[0] or "?")[:1] + (person[1] or "")[:1])
            circle.setFixedSize(28, 28)
            circle.setCursor(Qt.PointingHandCursor)
            circle.setToolTip((person[0] or "") + " " + (person[1] or ""))
            circle.setStyleSheet(
                f"QPushButton {{ background: {color}; color: {ACCENT_TEXT}; border: 2px solid {color}; "
                f"border-radius: 14px; padding: 0; font-size: 11px; font-weight: bold; }}"
                f"QPushButton:hover {{ border-color: {TEXT}; }}")
            circle.clicked.connect(lambda _=False, i=person[2]: self.show_employee(i))
            team.addWidget(circle)
        if len(people) > 4:
            # «+N» открывает список остальных сотрудников
            more = QPushButton("+" + str(len(people) - 4))
            more.setCursor(Qt.PointingHandCursor)
            menu = QMenu(more)
            for person in people[4:]:
                action = menu.addAction(person[0] + " " + person[1])
                action.triggered.connect(lambda _=False, i=person[2]: self.show_employee(i))
            more.clicked.connect(lambda _=False, b=more, m=menu: m.popup(b.mapToGlobal(b.rect().bottomLeft())))
            more.setStyleSheet(f"QPushButton {{ color: {MUTED}; background: transparent; border: none; font-size: 12px; }}")
        else:
            more = QLabel("" if people else "Никто не назначен")
            more.setStyleSheet(f"color: {MUTED}; font-size: 12px; background: transparent;")
        team.addWidget(more)
        team.addStretch()
        info.addLayout(team)
        layout.addLayout(info, 1)
        self.set_selected(False)

    def show_employee(self, employee_id):
        try:
            EmployeeInfoDialog(employee_id, self.window()).exec()
        except DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))

    def set_selected(self, selected):
        border = self.color if selected else BORDER
        self.setStyleSheet(
            f"QFrame#positionCard {{ background: {SURFACE2 if selected else SURFACE}; border: 2px solid {border}; border-radius: 14px; }}"
        )

    def mousePressEvent(self, event):
        self._on_click(self.position_id)

    def mouseDoubleClickEvent(self, event):
        self._on_double_click(self.position_id)


class PositionsPage(CrudPage):
    """Должности карточками, сгруппированными по отделам. Скрытая таблица остаётся источником данных для CrudPage."""

    CARD_WIDTH = 320
    COLORS = [ACCENT, GREEN, AMBER, "#7CC7FF", "#C9A7FF", RED]

    def __init__(self):
        self.cards = []
        self.grids = []
        self.current_id = None
        self.ready = False
        super().__init__(
            "Должности", "positions",
            [("title", "Название должности"), ("department_id", "Отдел"), ("schedule", "График"), ("vacation_days", "Дни отпуска")],
            ["ID", "Должность", "Отдел", "График", "Отпуск"],
            "SELECT p.id, p.title, d.name, p.schedule, p.vacation_days FROM positions p "
            "LEFT JOIN departments d ON d.id=p.department_id ORDER BY d.name, p.title",
        )
        self.search.setPlaceholderText("Поиск по должности или отделу...")
        self.table.hide()
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        self.main_layout.addWidget(self.scroll, 1)
        self.scroll.viewport().installEventFilter(self)  # чтобы колонки подстраивались под ширину окна
        self.ready = True
        self.refresh()

    def after_refresh(self, rows):
        if not self.ready:
            return
        people = {}
        for person in run_select("SELECT position_id, last_name, first_name, id FROM employees ORDER BY last_name"):
            people.setdefault(person[0], []).append((person[1], person[2], person[3]))
        groups = {}
        for row in rows:
            groups.setdefault(row[2] or "Без отдела", []).append(row)
        # цвет закреплён за отделом и не меняется при поиске
        names = [r[0] for r in run_select("SELECT name FROM departments ORDER BY name")]

        self.cards = []
        self.grids = []
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 4, 8, 4)
        column.setSpacing(10)
        for department, positions in groups.items():
            color = self.COLORS[names.index(department) % len(self.COLORS)] if department in names else MUTED
            heading = QLabel(department)
            heading.setStyleSheet(f"color: {color}; font-size: 18px; font-weight: bold; background: transparent; padding-top: 8px;")
            column.addWidget(heading)
            grid = QGridLayout()
            grid.setSpacing(12)
            cards = []
            for row in positions:
                card = PositionCard(row[0], row[1], row[3], row[4], people.get(row[0], []), color,
                                    self.select_position, self.open_position)
                cards.append(card)
            self.cards += cards
            self.grids.append((grid, cards))
            column.addLayout(grid)
        if not groups:
            empty = QLabel("Ничего не найдено" if self.search.text().strip() else "Должностей пока нет. Нажмите «+ Добавить».")
            empty.setAlignment(Qt.AlignCenter)
            empty.setStyleSheet(f"color: {MUTED}; font-size: 15px; background: transparent;")
            column.addWidget(empty)
        column.addStretch()
        self.scroll.setWidget(holder)  # старое содержимое Qt удаляет сам
        self.place_cards()
        visible = [card.position_id for card in self.cards]
        self.select_position(self.current_id if self.current_id in visible else None)

    def place_cards(self):
        columns = max(1, self.scroll.viewport().width() // self.CARD_WIDTH)
        for grid, cards in self.grids:
            for index, card in enumerate(cards):
                grid.addWidget(card, index // columns, index % columns)
            for number in range(max(columns, grid.columnCount())):
                grid.setColumnStretch(number, 1 if number < columns else 0)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize and self.ready and watched is self.scroll.viewport():
            self.place_cards()
        return super().eventFilter(watched, event)

    def select_position(self, position_id):
        self.current_id = position_id
        for card in self.cards:
            card.set_selected(card.position_id == position_id)

    def selected_id(self):
        if self.current_id is None:
            QMessageBox.warning(self, "Внимание", "Сначала выберите должность")
        return self.current_id

    def open_position(self, position_id):
        """Двойной клик - изменить (не для режима «только просмотр»)."""
        self.select_position(position_id)
        if not self.write_buttons[1].isHidden():
            self.edit_record()


class EmployeesPage(CrudPage):
    def __init__(self):
        super().__init__("Сотрудники", "employees", [
            ("first_name", "Имя"), ("last_name", "Фамилия"), ("email", "Email"),
            ("phone", "Телефон"), ("department_id", "Отдел"), ("position_id", "Должность"),
            ("hire_date", "Дата приёма"), ("salary", "Зарплата"),
            ("vacation_days", "Дни отпуска"), ("status", "Статус"),
        ], ["ID", "Имя", "Фамилия", "Email", "Телефон", "Отдел", "Должность", "Дата приёма", "Зарплата", "Отпуск", "Статус"],
            "SELECT e.id, e.first_name, e.last_name, e.email, e.phone, d.name, p.title, e.hire_date, e.salary, e.vacation_days, e.status "
            "FROM employees e LEFT JOIN departments d ON d.id=e.department_id LEFT JOIN positions p ON p.id=e.position_id ORDER BY e.id DESC")
        self.add_action("Экспорт CSV", lambda: self.run_export("сотрудники.csv"))


class ContractDialog(DataDialog):
    """Окно договора с загрузкой файла (скан PDF, Word, фото)."""

    def __init__(self, title, fields, table_name, values=None):
        super().__init__(title, fields, table_name, values)
        self.new_file_path = None
        self.remove_existing = False
        self.existing_name = contract_files.file_name_of(values["id"]) if values is not None else None

        holder = QWidget()
        row = QHBoxLayout(holder)
        row.setContentsMargins(0, 0, 0, 0)
        self.file_label = QLabel("")
        self.file_label.setWordWrap(True)
        pick_button = QPushButton("Выбрать файл…")
        pick_button.setObjectName("outlineButton")
        pick_button.clicked.connect(self.pick_file)
        clear_button = QPushButton("Убрать")
        clear_button.setObjectName("outlineButton")
        clear_button.clicked.connect(self.clear_file)
        row.addWidget(self.file_label, 1)
        row.addWidget(pick_button)
        row.addWidget(clear_button)
        self.form.addRow("Файл договора", holder)
        self.update_label()

    def update_label(self):
        if self.new_file_path:
            self.file_label.setText(os.path.basename(self.new_file_path) + " (будет загружен)")
        elif self.existing_name and not self.remove_existing:
            self.file_label.setText(self.existing_name)
        else:
            self.file_label.setText("не прикреплён (PDF, Word, фото, до 10 МБ)")

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Файл договора", "", contract_files.FILE_FILTER)
        if not path:
            return
        try:
            if os.path.getsize(path) > contract_files.MAX_FILE_SIZE:
                raise contract_files.ContractFileError("Файл больше 10 МБ")
            contract_files.check_file(os.path.basename(path), b"x")  # проверка расширения
        except (OSError, contract_files.ContractFileError) as error:
            QMessageBox.warning(self, "Файл договора", str(error))
            return
        self.new_file_path = path
        self.remove_existing = False
        self.update_label()

    def clear_file(self):
        self.new_file_path = None
        self.remove_existing = True
        self.update_label()


class ContractsPage(CrudPage):
    dialog_class = ContractDialog

    def __init__(self):
        super().__init__("Трудовые договоры", "contracts", [
            ("employee_id", "Сотрудник"), ("number", "Номер договора"), ("signed_date", "Дата подписания"),
            ("term", "Срок"), ("status", "Статус"),
        ], ["ID", "Сотрудник", "Номер", "Дата подписания", "Срок", "Статус", "Файл"],
            "SELECT c.id, e.last_name || ' ' || e.first_name, c.number, c.signed_date, c.term, c.status, "
            "COALESCE((SELECT f.file_name FROM contract_files f WHERE f.contract_id = c.id), '') "
            "FROM contracts c LEFT JOIN employees e ON e.id=c.employee_id ORDER BY c.id DESC")  # новые сверху
        self.add_action("PDF / Печать", self.open_pdf, "darkButton")
        self.table.cellDoubleClicked.connect(lambda *_: self.open_pdf())

    def after_save(self, dialog, contract_id):
        try:
            if dialog.new_file_path:
                contract_files.attach_path(contract_id, dialog.new_file_path)
            elif dialog.remove_existing and dialog.existing_name:
                contract_files.remove_file(contract_id)
        except contract_files.ContractFileError as error:
            QMessageBox.warning(self, "Файл договора", "Договор сохранён, но файл не прикреплён: " + str(error))

    def _selected_file(self):
        record_id = self.selected_id()
        if record_id is None:
            return None
        found = contract_files.get_file(record_id)
        if found is None:
            QMessageBox.information(self, "Файл договора", "К этому договору файл не прикреплён. "
                                    "Нажмите «Изменить» и выберите файл.")
            return None
        return record_id, found[0], found[1]

    def open_file(self):
        selected = self._selected_file()
        if selected is None:
            return
        record_id, name, data = selected
        try:
            folder = os.path.join(tempfile.gettempdir(), "HRDesk_contracts")
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, str(record_id) + "_" + contract_files.clean_name(name))
            with open(path, "wb") as f:
                f.write(data)
        except OSError as error:
            QMessageBox.warning(self, "Файл договора", "Не удалось открыть файл: " + str(error))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def save_file(self):
        selected = self._selected_file()
        if selected is None:
            return
        _, name, data = selected
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить файл договора", name)
        if not path:
            return
        try:
            with open(path, "wb") as f:
                f.write(data)
        except OSError as error:
            QMessageBox.warning(self, "Файл договора", "Не удалось сохранить файл: " + str(error))
            return
        QMessageBox.information(self, "HRDesk", "Файл сохранён:\n" + path)

    def open_pdf(self):
        record_id = self.selected_id()
        if record_id is None:
            return
        contract = load_contract(record_id)
        if contract is None:
            QMessageBox.warning(self, "Договор", "Договор не найден")
            return
        ContractPreviewDialog(contract, self).exec()


class VacationsPage(CrudPage):
    def __init__(self):
        super().__init__("Отпуска", "vacations", [
            ("employee_id", "Сотрудник"), ("start_date", "Дата начала"), ("end_date", "Дата окончания"), ("status", "Статус"),
        ], ["ID", "Сотрудник", "Начало", "Окончание", "Дней", "Статус", "Осталось дней"],
            "SELECT v.id, e.last_name || ' ' || e.first_name, v.start_date, v.end_date, v.status, v.employee_id "
            "FROM vacations v LEFT JOIN employees e ON e.id=v.employee_id ORDER BY v.id DESC")
        self.add_action("AI-подбор дат", self.open_advisor, writes=True)
        self.add_action("✓ Одобрить", lambda: self.set_status("Одобрена"), "darkButton", writes=True)
        self.add_action("✕ Отказать", lambda: self.set_status("Отклонена"), "dangerButton", writes=True)

        # вкладки: заявки + баланс по сотрудникам
        self.main_layout.removeWidget(self.table)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.table, "Заявки на отпуск")
        self.tabs.addTab(self.build_balance_tab(), "Баланс отпусков")
        self.main_layout.addWidget(self.tabs, 1)
        self.refresh()

    def set_status(self, status):
        """Одобрить или отклонить выбранную заявку и сохранить решение в базе."""
        if self.tabs.currentIndex() != 0 or not self.table.selectedItems():
            self.tabs.setCurrentIndex(0)
            QMessageBox.warning(self, "Внимание", "Сначала выберите заявку на отпуск в таблице")
            return
        record_id = self.selected_id()
        try:
            rows = run_select(
                "SELECT v.*, e.last_name || ' ' || e.first_name AS name FROM vacations v "
                "LEFT JOIN employees e ON e.id = v.employee_id WHERE v.id = ?", (record_id,))
            if not rows:
                self.refresh()
                return
            request = dict(rows[0])
            if request["status"] == status:
                QMessageBox.information(self, "HRDesk", "У этой заявки уже статус «" + status + "»")
                return
            text = ("Одобрить" if status == "Одобрена" else "Отклонить") + " отпуск?\n\n" + \
                text_or_dash(request["name"]) + "\n" + \
                format_date(request["start_date"]) + " – " + format_date(request["end_date"])
            if request["status"] != "Ожидает":
                text += "\n\nСейчас статус: «" + request["status"] + "»"
            if status == "Одобрена":
                # предупреждаем о превышении дней и пересечении дат
                warning = self.warn(dict(request, status=status), record_id)
                if warning:
                    text += "\n\nВнимание: " + warning
            if QMessageBox.question(self, "Решение по отпуску", text) != QMessageBox.StandardButton.Yes:
                return
            run_change("UPDATE vacations SET status = ? WHERE id = ?", (status, record_id))
            self.refresh()
        except DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))

    def open_advisor(self):
        dialog = VacationAdviceDialog(self)
        dialog.exec()
        if dialog.created:
            self.refresh()

    def build_balance_tab(self):
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        top = QHBoxLayout()
        note = QLabel("Сколько дней отпуска положено, сколько сотрудник уже взял (одобренные заявки) и сколько осталось.")
        note.setWordWrap(True)
        note.setObjectName("expertMuted")
        top.addWidget(note, 1)
        top.addWidget(QLabel("Год:"))
        self.year_box = QSpinBox()
        self.year_box.setRange(2000, 2100)
        self.year_box.setValue(date.today().year)
        self.year_box.valueChanged.connect(self.refresh_balance)
        top.addWidget(self.year_box)
        layout.addLayout(top)

        cards = QHBoxLayout()
        card1, self.sum_total = make_stat_card("Положено всего", "дней по всем сотрудникам")
        card2, self.sum_taken = make_stat_card("Взято", "одобренные заявки")
        card3, self.sum_left = make_stat_card("Осталось", "неиспользованных дней")
        for card in (card1, card2, card3):
            cards.addWidget(card)
        layout.addLayout(cards)

        self.balance_table = make_table(["Сотрудник", "Положено в год", "Взято (одобрено)", "Ожидает решения", "Осталось"])
        self.balance_table.verticalHeader().setDefaultSectionSize(44)
        layout.addWidget(self.balance_table, 1)
        return tab

    def load_rows(self):
        left_by_employee = {b["id"]: b["left"] for b in vacation_balance(date.today().year)}
        rows = []
        for row in run_select(self.query):
            days = count_vacation_days(row["start_date"], row["end_date"])
            left = left_by_employee.get(row["employee_id"])
            rows.append([row["id"], row[1], row["start_date"], row["end_date"], days, row["status"],
                         "" if left is None else left])
        return rows

    def refresh(self, *_):
        super().refresh()
        if hasattr(self, "balance_table"):
            self.refresh_balance()

    def refresh_balance(self, *_):
        balance = vacation_balance(self.year_box.value())
        self.sum_total.setText(str(sum(b["total"] for b in balance)))
        self.sum_taken.setText(str(sum(b["taken"] for b in balance)))
        self.sum_left.setText(str(sum(b["left"] for b in balance)))
        was_sorting = self.balance_table.isSortingEnabled()
        self.balance_table.setSortingEnabled(False)
        self.balance_table.setRowCount(len(balance))
        for i, b in enumerate(balance):
            values = [b["name"], str(b["total"]), str(b["taken"]), str(b["pending"]), str(b["left"])]
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                if j == 4:
                    item.setForeground(QColor("#FF7B6E" if b["left"] < 0 else "#6EDBA0"))
                self.balance_table.setItem(i, j, item)
        self.balance_table.setSortingEnabled(was_sorting)

    def validate(self, data, record_id=None):
        error = super().validate(data, record_id)
        if error:
            return error
        if parse_date(data["end_date"]) < parse_date(data["start_date"]):
            return "Дата окончания не может быть раньше даты начала"
        return None

    def warn(self, data, record_id=None):
        if data["status"] == "Отклонена" or data["employee_id"] is None:
            return None
        start = parse_date(data["start_date"])
        end = parse_date(data["end_date"])
        messages = []
        for year in sorted({start.year, end.year}):
            employee = run_select("SELECT first_name, last_name, vacation_days FROM employees WHERE id = ?", (data["employee_id"],))
            if not employee:
                continue
            used = approved_days(data["employee_id"], year, exclude_id=record_id)
            request_days = count_vacation_days(data["start_date"], data["end_date"], year)
            left = employee[0]["vacation_days"] - used - request_days
            if left < 0:
                messages.append("В " + str(year) + " году у сотрудника " + employee[0]["last_name"] + " " + employee[0]["first_name"] +
                                " положено " + str(employee[0]["vacation_days"]) + " дн., уже одобрено " + str(used) +
                                ", эта заявка — " + str(request_days) + ". Превышение: " + str(-left) + " дн.")
        overlap = run_select(
            "SELECT 1 FROM vacations WHERE employee_id = ? AND status != 'Отклонена' AND id != ? AND start_date <= ? AND end_date >= ?",
            (data["employee_id"], record_id or -1, data["end_date"], data["start_date"]))
        if overlap:
            messages.append("Эти даты пересекаются с другой заявкой сотрудника.")
        return "\n".join(messages) if messages else None
