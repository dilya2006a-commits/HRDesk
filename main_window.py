from datetime import date

import os

from PySide6.QtGui import QPixmap
from PySide6.QtCore import Qt, Signal, QTimer, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QListWidget, QStackedWidget,
    QVBoxLayout, QHBoxLayout, QLineEdit, QComboBox, QTableWidgetItem, QMessageBox, QSpinBox, QTabWidget, QFormLayout, QHeaderView, QScrollArea, QGridLayout
)

import messenger
import auth
import database
from auth import get_user_by_id, update_profile, change_password, ROLE_ADMIN, ROLE_MANAGER, ROLE_TITLES
from crud import CrudPage, DepartmentsPage, EmployeesPage, PositionsPage, ContractsPage, VacationsPage
from database import run_select, run_change
from animations import FadeStack
from consent_ui import make_consent_rows
from extra_pages import AIAnalysisPage, ExchangePage
from users_page import UsersPage
from home import HomePage
from style import ACCENT, AMBER, BG, BORDER, MUTED, RED, SURFACE, TEXT
from ui_helpers import today_text, make_page_header, make_table, make_stat_card, fill_table, text_or_dash

PROFILE_INDEX = 10
AI_INDEX = 7
EXCHANGE_INDEX = 8
USERS_INDEX = 9


def money(value):
    return format(int(round(value)), ",").replace(",", " ") + " ₸"


def report_label(text, size=14, color=TEXT, bold=False, right=False):
    label = QLabel(str(text))
    weight = "bold" if bold else "normal"
    label.setStyleSheet(f"background: transparent; color: {color}; font-size: {size}px; font-weight: {weight};")
    if right:
        label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    return label


def report_line(horizontal=True):
    line = QFrame()
    line.setStyleSheet(f"background: {BORDER}; border: none;")
    if horizontal:
        line.setFixedHeight(1)
    else:
        line.setFixedWidth(1)
    return line


class ShareBar(QWidget):
    """Тонкая полоса: какую долю от целого занимают части (доля, цвет)."""

    def __init__(self, parts):
        super().__init__()
        self.parts = parts
        self.setFixedHeight(10)
        self.setMinimumWidth(100)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 5, 5)
        painter.setClipPath(shape)
        painter.fillRect(self.rect(), QColor(BG))
        left = 0.0
        for share, color in self.parts:
            width = self.width() * share
            painter.fillRect(QRectF(left, 0, width, self.height()), QColor(color))
            left += width


class ReportsPage(QWidget):
    """Отчёт в виде одного документа: сводка, разбивка по отделам и по статусам."""

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(14)
        top = QHBoxLayout()
        header, subtitle = make_page_header("АНАЛИТИКА", "Отчёты и аналитика", "Сводный кадровый отчёт на " + date.today().strftime("%d.%m.%Y"))
        self.subtitle = subtitle
        top.addLayout(header)
        top.addStretch()
        button = QPushButton("Обновить отчёт")
        button.setObjectName("darkButton")
        button.clicked.connect(self.refresh)
        top.addWidget(button, 0, Qt.AlignBottom)
        layout.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }")
        layout.addWidget(self.scroll, 1)
        self.refresh()

    def refresh(self):
        def count(sql):
            return run_select(sql)[0]["n"] or 0

        self.subtitle.setText("Сводный кадровый отчёт на " + date.today().strftime("%d.%m.%Y"))
        employees = count("SELECT COUNT(*) AS n FROM employees")
        salary = count("SELECT SUM(salary) AS n FROM employees")

        sheet = QFrame()
        sheet.setObjectName("reportSheet")
        sheet.setStyleSheet(f"QFrame#reportSheet {{ background: {SURFACE}; border: 1px solid {BORDER}; border-radius: 12px; }}")
        body = QVBoxLayout(sheet)
        body.setContentsMargins(26, 22, 26, 22)
        body.setSpacing(14)

        def section(title):
            body.addSpacing(8)
            body.addWidget(report_label(title, 17, bold=True))
            body.addWidget(report_line())

        # сводка: фонд оплаты труда крупно, остальные показатели в ряд
        body.addWidget(report_label("Фонд заработной платы", 13, MUTED))
        body.addWidget(report_label(money(salary), 36, ACCENT, True))
        average = money(salary / employees) if employees else "—"
        body.addWidget(report_label("Средняя зарплата: " + average, 13, MUTED))
        body.addWidget(report_line())
        figures = QHBoxLayout()
        figures.setSpacing(20)
        for index, (title, number) in enumerate([
            ("Сотрудников", employees),
            ("Отделов", count("SELECT COUNT(*) AS n FROM departments")),
            ("Договоров", count("SELECT COUNT(*) AS n FROM contracts")),
            ("Отпусков на согласовании", count("SELECT COUNT(*) AS n FROM vacations WHERE status = 'Ожидает'")),
        ]):
            if index:
                figures.addWidget(report_line(False))
            column = QVBoxLayout()
            column.addWidget(report_label(number, 26, bold=True))
            column.addWidget(report_label(title, 13, MUTED))
            figures.addLayout(column, 1)
        body.addLayout(figures)

        section("Численность и фонд по отделам")
        rows = [(r["name"], r["total"], r["fund"]) for r in run_select(
            "SELECT d.name, COUNT(e.id) AS total, COALESCE(SUM(e.salary), 0) AS fund FROM departments d "
            "LEFT JOIN employees e ON e.department_id = d.id GROUP BY d.id ORDER BY total DESC, d.name")]
        other = run_select("SELECT COUNT(*) AS total, COALESCE(SUM(salary), 0) AS fund FROM employees "
                           "WHERE department_id IS NULL OR department_id NOT IN (SELECT id FROM departments)")[0]
        if other["total"]:
            rows.append(("Без отдела", other["total"], other["fund"]))
        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(12)
        grid.setColumnStretch(1, 1)
        for column, title in enumerate(["Отдел", "Доля сотрудников", "Человек", "%", "Фонд в месяц"]):
            grid.addWidget(report_label(title, 12, MUTED, right=column > 1), 0, column)
        for line, (name, total, fund) in enumerate(rows, 1):
            share = total / employees if employees else 0
            grid.addWidget(report_label(name), line, 0)
            grid.addWidget(ShareBar([(share, ACCENT)]), line, 1)
            grid.addWidget(report_label(total, bold=True, right=True), line, 2)
            grid.addWidget(report_label(f"{share * 100:.0f}%", color=MUTED, right=True), line, 3)
            grid.addWidget(report_label(money(fund), right=True), line, 4)
        body.addLayout(grid)
        body.addWidget(report_line())
        total_row = QHBoxLayout()
        total_row.addWidget(report_label("Итого", bold=True))
        total_row.addStretch()
        total_row.addWidget(report_label(f"{employees} чел., {money(salary)}", bold=True))
        body.addLayout(total_row)

        section("Сотрудники по статусам")
        statuses = run_select("SELECT status, COUNT(*) AS total FROM employees GROUP BY status ORDER BY total DESC")
        colors = [ACCENT, AMBER, "#7CC7FF", RED, MUTED]
        parts = [(row["total"] / employees, colors[i % len(colors)]) for i, row in enumerate(statuses)]
        body.addWidget(ShareBar(parts))
        legend = QHBoxLayout()
        legend.setSpacing(24)
        for row, (share, color) in zip(statuses, parts):
            legend.addWidget(report_label(f"●  {row['status']}: {row['total']}", 13, color))
        legend.addStretch()
        body.addLayout(legend)
        body.addStretch()
        self.scroll.setWidget(sheet)


class ProfilePage(QWidget):
    def __init__(self, user_id, changed_callback):
        super().__init__()
        self.user_id = user_id
        self.changed_callback = changed_callback
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        content = QWidget()
        scroll.setWidget(content)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(8)
        header, subtitle = make_page_header("АККАУНТ", "Личный профиль", "Управление данными учётной записи")
        layout.addLayout(header)
        form = QFormLayout()
        self.name = QLineEdit()
        self.email = QLineEdit()
        self.phone = QLineEdit()
        self.role_label = QLabel("")
        self.old_password = QLineEdit()
        self.new_password = QLineEdit()
        self.repeat_password = QLineEdit()
        self.old_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.new_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.repeat_password.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Имя", self.name)
        form.addRow("Email", self.email)
        form.addRow("Телефон", self.phone)
        form.addRow("Роль", self.role_label)
        form.addRow("Текущий пароль", self.old_password)
        form.addRow("Новый пароль", self.new_password)
        form.addRow("Повторите пароль", self.repeat_password)
        layout.addLayout(form)
        save = QPushButton("Сохранить профиль")
        save.setObjectName("darkButton")
        save.clicked.connect(self.save_profile)
        password = QPushButton("Изменить пароль")
        password.setObjectName("outlineButton")
        password.clicked.connect(self.save_password)
        layout.addWidget(save)
        layout.addWidget(password)

        # ---- конфиденциальность
        layout.addSpacing(14)
        privacy_title = QLabel("Конфиденциальность")
        privacy_title.setObjectName("panelTitle")
        layout.addWidget(privacy_title)
        self.consent_boxes = make_consent_rows(layout, auth.get_consents(user_id))
        self.consent_boxes["processing"].setEnabled(False)   # пока вы работаете в программе, согласие обязательно
        save_privacy = QPushButton("Сохранить настройки конфиденциальности")
        save_privacy.setObjectName("outlineButton")
        save_privacy.clicked.connect(self.save_privacy)
        layout.addWidget(save_privacy)
        layout.addStretch()
        self.refresh()

    def refresh(self):
        user = get_user_by_id(self.user_id)
        if user is not None:
            self.name.setText(user["name"])
            self.email.setText(user["email"])
            self.phone.setText(user["phone"] or "")
            self.role_label.setText(ROLE_TITLES.get(user["role"], user["role"]))

    def save_privacy(self):
        try:
            ok, message = auth.set_consents(self.user_id, True, self.consent_boxes["sharing"].isChecked(),
                                            self.consent_boxes["ai"].isChecked())
        except database.DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))
            return
        QMessageBox.information(self, "HRDesk", message) if ok else QMessageBox.warning(self, "Профиль", message)

    def save_profile(self):
        try:
            ok, message = update_profile(self.user_id, self.name.text(), self.email.text(), self.phone.text())
        except database.DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))
            return
        if ok:
            self.changed_callback(self.name.text().strip())
            QMessageBox.information(self, "HRDesk", message)
        else:
            QMessageBox.warning(self, "Профиль", message)

    def save_password(self):
        try:
            ok, message = change_password(
                self.user_id, self.old_password.text(),
                self.new_password.text(), self.repeat_password.text()
            )
        except database.DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))
            return
        if ok:
            self.old_password.clear()
            self.new_password.clear()
            self.repeat_password.clear()
            QMessageBox.information(self, "HRDesk", message)
        else:
            QMessageBox.warning(self, "Пароль", message)


class MainWindow(QWidget):
    logout_requested = Signal()

    def __init__(self, user_id):
        super().__init__()
        self.user_id = user_id
        user = get_user_by_id(user_id)
        if user is None:
            raise ValueError("Пользователь не найден")

        self.setObjectName("mainWindow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setWindowTitle("HRDesk")
        self.resize(1280, 760)
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(260)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 22, 16, 20)
        side.setSpacing(8)
        logo_box = QLabel()
        logo = QPixmap(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "logo.png"))
        logo = logo.scaled(144, 144, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        logo.setDevicePixelRatio(3)  # чётко и на Retina-экране
        logo_box.setPixmap(logo)
        logo_box.setStyleSheet("background: transparent; border: none; padding: 0;")
        logo_box.setObjectName("sidebarLogoBox")
        logo_box.setFixedSize(48, 48)
        logo_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo_name = QLabel("HRDesk")
        logo_name.setObjectName("sidebarLogo")
        logo_sub = QLabel("Employee Management")
        logo_sub.setObjectName("sidebarSubLogo")
        logo_text = QVBoxLayout()
        logo_text.addWidget(logo_name)
        logo_text.addWidget(logo_sub)
        logo_row = QHBoxLayout()
        logo_row.addWidget(logo_box)
        logo_row.addLayout(logo_text)
        section = QLabel("РАБОЧЕЕ ПРОСТРАНСТВО")
        section.setObjectName("sidebarSection")
        self.menu = QListWidget()
        self.menu.setObjectName("menu")
        self.menu_names = ["Главная", "Сотрудники", "Отделы", "Должности", "Трудовые договоры", "Отпуска", "Отчёты", "AI-анализ", "Обмен данными", "Пользователи"]
        for name in self.menu_names:
            self.menu.addItem(name)
        self.role = user["role"]
        self.user_button = QPushButton(user["name"] + "\n" + ROLE_TITLES.get(self.role, ""))
        self.user_button.setObjectName("userButton")
        logout_button = QPushButton("Выйти")
        logout_button.setObjectName("logoutButton")
        side.addLayout(logo_row)
        side.addSpacing(18)
        side.addWidget(section)
        side.addWidget(self.menu, 1)
        side.addWidget(self.user_button)
        side.addWidget(logout_button)

        top_bar = QFrame()
        top_bar.setObjectName("topBar")
        top_bar.setFixedHeight(52)
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(30, 0, 30, 0)
        place = QLabel("HRDesk  •  Астана, Казахстан")
        place.setObjectName("topBarText")
        date = QLabel(today_text())
        date.setObjectName("topBarText")
        top_layout.addWidget(place)
        top_layout.addStretch()
        top_layout.addWidget(date)

        self.pages_stack = FadeStack()
        self.pages = [
            HomePage(self.open_page),
            EmployeesPage(),
            DepartmentsPage(),
            PositionsPage(),
            ContractsPage(),
            VacationsPage(),
            ReportsPage(),
            AIAnalysisPage(user_id),
            ExchangePage(user_id, self.update_exchange_badge),
            UsersPage(user_id),
            ProfilePage(user_id, self.update_user_name),
        ]
        for page in self.pages:
            self.pages_stack.addWidget(page)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(0)
        right.addWidget(top_bar)
        right.addWidget(self.pages_stack)
        main_layout.addWidget(sidebar)
        main_layout.addLayout(right, 1)
        self.apply_role()
        self.menu.currentRowChanged.connect(self.show_page)
        self.user_button.clicked.connect(self.open_profile)
        logout_button.clicked.connect(self.logout_requested.emit)
        self.menu.setCurrentRow(0)

        # значок непрочитанных в чате: проверяем раз в 20 секунд (другой HR мог отправить данные)
        self.badge_timer = QTimer(self)
        self.badge_timer.timeout.connect(self.update_exchange_badge)
        self.badge_timer.start(20000)
        self.update_exchange_badge()

    def apply_role(self):
        """Скрывает разделы и кнопки, недоступные текущей роли."""
        if self.role != ROLE_ADMIN:
            self.menu.item(USERS_INDEX).setHidden(True)
        if self.role == ROLE_MANAGER:
            self.menu.item(EXCHANGE_INDEX).setHidden(True)
            for page in self.pages:
                if hasattr(page, "set_read_only"):
                    page.set_read_only(True)

    def page_allowed(self, index):
        if index == USERS_INDEX:
            return self.role == ROLE_ADMIN
        if index == EXCHANGE_INDEX:
            return self.role != ROLE_MANAGER
        return True

    def update_exchange_badge(self):
        try:
            unread = messenger.unread_count(self.user_id)
        except Exception:
            return
        title = "Обмен данными" + ("  (" + str(unread) + ")" if unread else "")
        item = self.menu.item(EXCHANGE_INDEX)
        if item is not None and item.text() != title:
            item.setText(title)

    def closeEvent(self, event):
        self.badge_timer.stop()
        super().closeEvent(event)

    def show_page(self, index):
        if index < 0 or index >= len(self.pages) or not self.page_allowed(index):
            return
        page = self.pages[index]
        if hasattr(page, "refresh"):
            page.refresh()
        self.pages_stack.setCurrentIndex(index)

    def open_page(self, index):
        if 0 <= index < len(self.pages) and self.page_allowed(index):
            if index < len(self.menu_names):
                self.menu.setCurrentRow(index)
            else:
                self.menu.setCurrentRow(-1)
                self.show_page(index)

    def open_profile(self):
        self.open_page(PROFILE_INDEX)

    def update_user_name(self, name):
        self.user_button.setText(name + "\n" + ROLE_TITLES.get(self.role, ""))
