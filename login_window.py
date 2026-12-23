import ctypes
import ctypes.util
import sys
import threading

from PySide6.QtCore import Qt, Signal, QThread, QTimer
from PySide6.QtWidgets import (
    QWidget, QDialog, QFrame, QLabel, QLineEdit, QPushButton, QProgressBar,
    QVBoxLayout, QHBoxLayout, QMessageBox, QApplication,
)

import auth
import google_auth
from animations import fade_in
from auth import (
    login_user, register_user, request_password_reset, reset_password_with_code,
    users_exist, password_strength, MIN_PASSWORD_LENGTH,
)
from consent_ui import ConsentDialog
from database import DatabaseError

STRENGTH_COLORS = {0: "#FF7B6E", 1: "#FF7B6E", 2: "#F5BE55", 3: "#6EDBA0"}


# ------------------------------------------------------------------ общие элементы оформления
def make_card(max_width=420):
    """Карточка по центру окна. Возвращает (карточка, её layout)."""
    card = QFrame()
    card.setObjectName("authCard")
    card.setMaximumWidth(max_width)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(38, 36, 38, 30)
    layout.setSpacing(8)
    return card, layout


def center_card(window, card):
    outer = QVBoxLayout(window)
    outer.setContentsMargins(30, 30, 30, 30)
    outer.addStretch()
    row = QHBoxLayout()
    row.addStretch()
    row.addWidget(card, 1)
    row.addStretch()
    outer.addLayout(row)
    outer.addStretch()


def make_input(placeholder, is_password=False):
    field = QLineEdit()
    field.setPlaceholderText(placeholder)
    field.setMinimumHeight(42)
    if is_password:
        field.setEchoMode(QLineEdit.Password)
    return field


def make_field(label_text, field, *password_fields):
    """Поле с подписью над ним. Если переданы поля пароля, справа от подписи появляется «Показать»."""
    box = QVBoxLayout()
    box.setSpacing(5)
    top = QHBoxLayout()
    label = QLabel(label_text)
    label.setObjectName("fieldLabel")
    top.addWidget(label)
    top.addStretch()
    if password_fields:
        top.addWidget(make_toggle_link(*password_fields))
    box.addLayout(top)
    box.addWidget(field)
    return box


def make_toggle_link(*fields):
    button = QPushButton("Показать")
    button.setObjectName("linkButton")
    button.setCursor(Qt.PointingHandCursor)
    button.setCheckable(True)

    def toggle(checked):
        mode = QLineEdit.Normal if checked else QLineEdit.Password
        for field in fields:
            field.setEchoMode(mode)
        button.setText("Скрыть" if checked else "Показать")

    button.toggled.connect(toggle)
    return button


def make_button(text, style_name):
    button = QPushButton(text)
    button.setObjectName(style_name)
    button.setCursor(Qt.PointingHandCursor)
    return button


def make_heading(card_layout, brand_text, title_text, subtitle_text):
    brand = QLabel(brand_text)
    brand.setObjectName("brand")
    title = QLabel(title_text)
    title.setObjectName("formTitle")
    subtitle = QLabel(subtitle_text)
    subtitle.setObjectName("formSubtitle")
    subtitle.setWordWrap(True)
    card_layout.addWidget(brand)
    card_layout.addWidget(title)
    card_layout.addWidget(subtitle)
    card_layout.addSpacing(14)


def bring_to_front(window):
    """Возвращает окно программы поверх браузера после входа через Google."""
    window.setWindowState((window.windowState() & ~Qt.WindowMinimized) | Qt.WindowActive)
    window.show()
    window.raise_()
    window.activateWindow()
    if sys.platform == "darwin":
        # на macOS мало поднять окно: нужно сделать активным само приложение
        try:
            objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
            objc.objc_getClass.restype = ctypes.c_void_p
            objc.objc_getClass.argtypes = [ctypes.c_char_p]
            objc.sel_registerName.restype = ctypes.c_void_p
            objc.sel_registerName.argtypes = [ctypes.c_char_p]
            address = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
            get = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(address)
            activate = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool)(address)
            app = get(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
            activate(app, objc.sel_registerName(b"activateIgnoringOtherApps:"), True)
        except (OSError, AttributeError, TypeError):
            pass
    QApplication.alert(window)   # если система не дала переключиться, значок в Dock подпрыгнет


# ------------------------------------------------------------------ вход
class LoginWindow(QWidget):
    # сигнал отправляется, когда вход выполнен (передаём id пользователя)
    login_success = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("authWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("HRDesk — Вход")
        self.resize(900, 620)
        self.register_window = None

        self.card, form = make_card()
        make_heading(form, "HRDESK", "Вход", "Войдите, чтобы продолжить")

        self.email_input = make_input("name@company.kz")
        self.password_input = make_input("Пароль", True)
        self.error_label = QLabel("")
        self.error_label.setObjectName("errorLabel")
        self.error_label.setWordWrap(True)

        login_button = make_button("Войти", "primaryButton")
        self.google_button = make_button("Войти через Google", "outlineButton")
        self.google_cancel = None   # не None, пока ждём ответа из браузера
        self.google_result = []
        self.google_timer = QTimer(self)
        self.google_timer.setInterval(200)
        self.google_timer.timeout.connect(self.check_google)
        register_button = make_button("Создать аккаунт", "linkButton")
        forgot_button = make_button("Забыли пароль?", "linkButton")

        form.addLayout(make_field("Электронная почта", self.email_input))
        form.addSpacing(4)
        form.addLayout(make_field("Пароль", self.password_input, self.password_input))
        form.addWidget(self.error_label)
        form.addSpacing(4)
        form.addWidget(login_button)
        form.addWidget(self.google_button)
        links = QHBoxLayout()
        links.addWidget(register_button)
        links.addStretch()
        links.addWidget(forgot_button)
        form.addLayout(links)
        center_card(self, self.card)

        login_button.clicked.connect(self.login)
        self.google_button.clicked.connect(self.toggle_google)
        forgot_button.clicked.connect(self.open_forgot_password)
        register_button.clicked.connect(self.open_register)
        self.password_input.returnPressed.connect(self.login)
        self.email_input.returnPressed.connect(self.login)

    def showEvent(self, event):
        super().showEvent(event)
        fade_in(self.card, 420)

    def login(self):
        try:
            user, message = login_user(self.email_input.text(), self.password_input.text())
        except DatabaseError as error:
            self.error_label.setText(str(error))
            return
        if user is None:
            self.error_label.setText(message)
            return
        self.finish_login(user)

    # ---------------------------------------------- вход через Google
    def toggle_google(self):
        if self.google_cancel is not None:
            self.stop_google()
            self.error_label.setText("")
            return
        cancel, result = threading.Event(), []

        def work():
            try:
                result.append((google_auth.get_google_email(cancel), None))
            except google_auth.GoogleAuthError as error:
                result.append((None, str(error)))
            except Exception as error:  # сбой в фоне не должен оставлять окно в ожидании
                result.append((None, "Не удалось войти через Google: " + str(error)))

        self.google_cancel, self.google_result = cancel, result
        self.google_button.setText("Отменить вход через Google")
        self.error_label.setText("Продолжите вход в браузере…")
        threading.Thread(target=work, daemon=True).start()
        self.google_timer.start()

    def stop_google(self):
        if self.google_cancel is None:
            return
        self.google_cancel.set()
        self.google_cancel = None
        self.google_timer.stop()
        self.google_button.setText("Войти через Google")

    def check_google(self):
        if not self.google_result:
            return
        email, error = self.google_result[0]
        self.stop_google()
        bring_to_front(self)
        if error:
            self.error_label.setText(error)
            return
        try:
            user, message = auth.login_google_user(email)
        except DatabaseError as db_error:
            self.error_label.setText(str(db_error))
            return
        if user is None:
            self.error_label.setText(message)
            return
        self.finish_login(user)

    def finish_login(self, user):
        self.stop_google()
        # первый вход: нужно согласие на обработку персональных данных
        if auth.needs_consent(user):
            dialog = ConsentDialog(auth.get_consents(user["id"]), self)
            if not dialog.exec():
                self.error_label.setText("Без согласия на обработку персональных данных вход невозможен")
                return
            values = dialog.values()
            auth.set_consents(user["id"], values["processing"], values["sharing"], values["ai"])

        self.error_label.setText("")
        self.password_input.clear()
        self.login_success.emit(user["id"])

    def open_register(self):
        self.stop_google()
        self.error_label.setText("")
        self.register_window = RegisterWindow(self)
        self.register_window.show()
        self.hide()

    def open_forgot_password(self):
        dialog = ForgotPasswordDialog(self.email_input.text())
        dialog.exec()


# ------------------------------------------------------------------ регистрация
class RegisterWindow(QWidget):
    def __init__(self, login_window):
        super().__init__()
        self.login_window = login_window
        self.setObjectName("authWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("HRDesk — Регистрация")
        self.resize(900, 700)

        first_user = not users_exist()
        self.card, form = make_card()
        form.setSpacing(6)
        subtitle = "Вы первый пользователь — получите роль администратора" if first_user else "Создайте учётную запись HR"
        make_heading(form, "HRDESK", "Регистрация", subtitle)

        self.name_input = make_input("Имя и фамилия")
        self.email_input = make_input("name@company.kz")
        self.password_input = make_input("Минимум " + str(MIN_PASSWORD_LENGTH) + " символов", True)
        self.password2_input = make_input("Повторите пароль", True)

        self.strength_bar = QProgressBar()
        self.strength_bar.setRange(0, 3)
        self.strength_bar.setTextVisible(False)
        self.strength_label = QLabel("Буквы и цифры, от " + str(MIN_PASSWORD_LENGTH) + " символов")
        self.strength_label.setObjectName("formSubtitle")

        self.error_label = QLabel("")
        self.error_label.setObjectName("errorLabel")
        self.error_label.setWordWrap(True)

        register_button = make_button("Создать аккаунт", "primaryButton")
        back_button = make_button("Уже есть аккаунт? Войти", "linkButton")

        form.addLayout(make_field("Имя", self.name_input))
        form.addLayout(make_field("Электронная почта", self.email_input))
        form.addLayout(make_field("Пароль", self.password_input, self.password_input, self.password2_input))
        form.addWidget(self.strength_bar)
        form.addWidget(self.strength_label)
        form.addLayout(make_field("Подтверждение пароля", self.password2_input))
        form.addWidget(self.error_label)
        form.addSpacing(4)
        form.addWidget(register_button)
        form.addWidget(back_button, 0, Qt.AlignCenter)
        center_card(self, self.card)

        self.password_input.textChanged.connect(self.update_strength)
        register_button.clicked.connect(self.register)
        back_button.clicked.connect(self.go_back)

    def showEvent(self, event):
        super().showEvent(event)
        fade_in(self.card, 420)

    def update_strength(self, text):
        if not text:
            self.strength_bar.setValue(0)
            self.strength_label.setText("Буквы и цифры, от " + str(MIN_PASSWORD_LENGTH) + " символов")
            return
        level, label = password_strength(text)
        self.strength_bar.setValue(max(level, 1))
        self.strength_bar.setStyleSheet("QProgressBar::chunk { background-color: " + STRENGTH_COLORS[level] + "; }")
        self.strength_label.setText("Надёжность: " + label)

    def register(self):
        try:
            ok, message = register_user(
                self.name_input.text(), self.email_input.text(),
                self.password_input.text(), self.password2_input.text(),
            )
        except DatabaseError as error:
            self.error_label.setText(str(error))
            return
        if not ok:
            self.error_label.setText(message)
            return

        QMessageBox.information(self, "Регистрация", message)
        self.login_window.email_input.setText(self.email_input.text().strip().lower())
        self.go_back()

    def go_back(self):
        # сначала показываем окно входа, потом закрываем это окно
        self.login_window.show()
        self.close()


# ------------------------------------------------------------------ восстановление пароля
class ResetRequestWorker(QThread):
    """Запрос кода и отправка письма в фоне, чтобы окно не зависало, пока работает почтовый сервер."""
    finished_with = Signal(object)

    def __init__(self, email):
        super().__init__()
        self.email = email

    def run(self):
        try:
            result = request_password_reset(self.email)
        except Exception as error:  # ошибка базы или сети не должна ронять программу
            result = (False, "Не удалось запросить код: " + str(error))
        self.finished_with.emit(result)


class ForgotPasswordDialog(QDialog):
    def __init__(self, email=""):
        super().__init__()
        self.setObjectName("authWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("Восстановление пароля")
        self.setMinimumWidth(480)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 24, 24, 24)
        card, layout = make_card(600)
        outer.addWidget(card)
        make_heading(layout, "HRDESK", "Новый пароль", "Мы отправим код восстановления на вашу почту.")

        self.email_input = make_input("name@company.kz")
        self.email_input.setText(email)
        get_code_button = make_button("Получить код", "outlineButton")

        self.code_label = QLabel("")
        self.code_label.setObjectName("codeLabel")
        self.code_label.setWordWrap(True)
        self.code_label.hide()

        self.code_input = make_input("Код восстановления")
        self.new_password_input = make_input("Новый пароль", True)
        self.new_password2_input = make_input("Повторите пароль", True)

        self.error_label = QLabel("")
        self.error_label.setObjectName("errorLabel")
        self.error_label.setWordWrap(True)
        change_button = make_button("Сменить пароль", "primaryButton")

        layout.addLayout(make_field("Электронная почта", self.email_input))
        layout.addWidget(get_code_button)
        layout.addWidget(self.code_label)
        layout.addLayout(make_field("Код восстановления", self.code_input))
        layout.addLayout(make_field("Новый пароль", self.new_password_input, self.new_password_input, self.new_password2_input))
        layout.addLayout(make_field("Повторите пароль", self.new_password2_input))
        layout.addWidget(self.error_label)
        layout.addSpacing(4)
        layout.addWidget(change_button)

        self.get_code_button = get_code_button
        get_code_button.clicked.connect(self.get_code)
        change_button.clicked.connect(self.change_password)

    def get_code(self):
        self.error_label.setText("")
        self.get_code_button.setEnabled(False)
        self.code_label.setText("Отправляю код…")
        self.code_label.show()
        self.worker = ResetRequestWorker(self.email_input.text())
        self.worker.finished_with.connect(self.on_code_result)
        self.worker.start()

    def on_code_result(self, result):
        ok, message = result
        self.get_code_button.setEnabled(True)
        if not ok:
            self.code_label.hide()
            self.error_label.setText(message)
            return
        self.error_label.setText("")
        self.code_label.setText(message + " Введите полученный код ниже.")
        self.code_label.show()

    def change_password(self):
        try:
            ok, message = reset_password_with_code(
                self.email_input.text(),
                self.code_input.text(),
                self.new_password_input.text(),
                self.new_password2_input.text(),
            )
        except DatabaseError as error:
            self.error_label.setText(str(error))
            return
        if not ok:
            self.error_label.setText(message)
            return

        QMessageBox.information(self, "Восстановление пароля", message)
        self.accept()
