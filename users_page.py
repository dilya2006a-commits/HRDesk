"""Страница «Пользователи» (только для администратора): роли, код приглашения, журнал входов."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QTabWidget, QTableWidgetItem, QMessageBox, QInputDialog, QApplication, QHeaderView,
)

import auth
from database import DatabaseError
from ui_helpers import make_page_header, make_table


class UsersPage(QWidget):
    def __init__(self, admin_id):
        super().__init__()
        self.admin_id = admin_id
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(14)
        header, subtitle = make_page_header("АДМИНИСТРИРОВАНИЕ", "Пользователи",
                                            "Учётные записи HR, роли доступа и код приглашения")
        layout.addLayout(header)

        # --- код приглашения
        invite_row = QHBoxLayout()
        invite_title = QLabel("Код приглашения для новых сотрудников:")
        invite_title.setObjectName("panelTitle")
        self.invite_label = QLabel("")
        self.invite_label.setObjectName("codeLabel")
        self.invite_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        copy_button = QPushButton("Копировать")
        copy_button.setObjectName("outlineButton")
        copy_button.clicked.connect(self.copy_code)
        new_button = QPushButton("Сменить код")
        new_button.setObjectName("outlineButton")
        new_button.clicked.connect(self.new_code)
        invite_row.addWidget(invite_title)
        invite_row.addWidget(self.invite_label)
        invite_row.addStretch()
        invite_row.addWidget(copy_button)
        invite_row.addWidget(new_button)
        layout.addLayout(invite_row)

        self.tabs = QTabWidget()
        # --- учётные записи
        users_tab = QWidget()
        users_layout = QVBoxLayout(users_tab)
        users_layout.setContentsMargins(12, 12, 12, 12)
        buttons = QHBoxLayout()
        role_button = QPushButton("Изменить роль")
        role_button.setObjectName("darkButton")
        role_button.clicked.connect(self.change_role)
        reset_button = QPushButton("Сбросить пароль")
        reset_button.setObjectName("outlineButton")
        reset_button.clicked.connect(self.reset_password)
        delete_button = QPushButton("Удалить")
        delete_button.setObjectName("dangerButton")
        delete_button.clicked.connect(self.delete_user)
        for b in (role_button, reset_button):
            buttons.addWidget(b)
        buttons.addStretch()
        buttons.addWidget(delete_button)
        users_layout.addLayout(buttons)
        self.users_table = make_table(["Имя", "Email", "Телефон", "Роль"])
        self.users_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        users_layout.addWidget(self.users_table, 1)
        self.tabs.addTab(users_tab, "Учётные записи")

        # --- журнал входов
        log_tab = QWidget()
        log_layout = QVBoxLayout(log_tab)
        log_layout.setContentsMargins(12, 12, 12, 12)
        self.log_table = make_table(["Время", "Email", "Результат"])
        self.log_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        log_layout.addWidget(self.log_table, 1)
        self.tabs.addTab(log_tab, "Журнал входов")
        layout.addWidget(self.tabs, 1)
        self.refresh()

    def refresh(self, *_):
        try:
            self.invite_label.setText(auth.get_invite_code())
            users = auth.list_users()
        except DatabaseError as error:
            QMessageBox.warning(self, "Ошибка базы данных", str(error))
            return
        self.users_table.setSortingEnabled(False)
        self.users_table.setRowCount(len(users))
        for i, user in enumerate(users):
            values = [user["name"], user["email"], user["phone"] or "—", auth.ROLE_TITLES.get(user["role"], user["role"])]
            for j, value in enumerate(values):
                item = QTableWidgetItem(value)
                if j == 0:
                    item.setData(Qt.ItemDataRole.UserRole, user["id"])
                self.users_table.setItem(i, j, item)
        self.users_table.setSortingEnabled(True)
        logins = auth.recent_logins()
        self.log_table.setSortingEnabled(False)
        self.log_table.setRowCount(len(logins))
        for i, row in enumerate(logins):
            result = "Успешно" if row["success"] else "Неудачная попытка"
            for j, value in enumerate([row["created_at"], row["email"], result]):
                item = QTableWidgetItem(value)
                if j == 2 and not row["success"]:
                    item.setForeground(QColor("#FF7B6E"))
                self.log_table.setItem(i, j, item)
        self.log_table.setSortingEnabled(True)

    def selected_user(self):
        row = self.users_table.currentRow()
        if row < 0:
            QMessageBox.warning(self, "Внимание", "Сначала выберите пользователя")
            return None
        return self.users_table.item(row, 0).data(Qt.ItemDataRole.UserRole), self.users_table.item(row, 0).text()

    def copy_code(self):
        QApplication.clipboard().setText(self.invite_label.text())

    def new_code(self):
        answer = QMessageBox.question(self, "Сменить код", "Старый код перестанет действовать. Продолжить?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        code, message = auth.regenerate_invite_code(self.admin_id)
        if code is None:
            QMessageBox.warning(self, "Код приглашения", message)
        self.refresh()

    def change_role(self):
        selected = self.selected_user()
        if selected is None:
            return
        user_id, name = selected
        titles = list(auth.ROLE_TITLES.values())
        title, ok = QInputDialog.getItem(self, "Роль", "Роль для «" + name + "»:", titles, 0, False)
        if not ok:
            return
        role = [key for key, value in auth.ROLE_TITLES.items() if value == title][0]
        done, message = auth.set_role(self.admin_id, user_id, role)
        if not done:
            QMessageBox.warning(self, "Роль", message)
        self.refresh()

    def reset_password(self):
        selected = self.selected_user()
        if selected is None:
            return
        user_id, name = selected
        answer = QMessageBox.question(self, "Сброс пароля", "Задать временный пароль для «" + name + "»?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        temp, message = auth.admin_reset_password(self.admin_id, user_id)
        if temp is None:
            QMessageBox.warning(self, "Сброс пароля", message)
            return
        QMessageBox.information(self, "Временный пароль",
                                "Временный пароль для «" + name + "»:\n\n" + temp +
                                "\n\nПередайте его сотруднику и попросите сменить в профиле. Показывается один раз.")

    def delete_user(self):
        selected = self.selected_user()
        if selected is None:
            return
        user_id, name = selected
        answer = QMessageBox.question(self, "Удаление", "Удалить учётную запись «" + name + "»?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        done, message = auth.delete_user(self.admin_id, user_id)
        if not done:
            QMessageBox.warning(self, "Удаление", message)
        self.refresh()
