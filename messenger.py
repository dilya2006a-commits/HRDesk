"""Чат между пользователями HRDesk (как в мессенджере): тексты, файлы и пакеты данных."""
import os
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QScrollArea, QFileDialog, QMessageBox, QMenu,
)

import auth
import data_io
from database import run_select, run_change

MAX_FILE = 20 * 1024 * 1024


# ---------------------------------------------------------------- логика
def create_table():
    run_change("""CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        recipient_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        text TEXT NOT NULL DEFAULT '',
        file_name TEXT,
        file_data BLOB,
        is_read INTEGER NOT NULL DEFAULT 0,
        hidden_sender INTEGER NOT NULL DEFAULT 0,
        hidden_recipient INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')))""")
    _move_old_mail()


def _move_old_mail():
    """Переносит сообщения из прежних «Входящих» и «Отправленных» в чат, один раз."""
    if not run_select("SELECT 1 FROM sqlite_master WHERE name = 'exchange_messages'"):
        return
    for r in run_select("SELECT * FROM exchange_messages ORDER BY id"):
        run_change("INSERT INTO messages (sender_id, recipient_id, text, file_name, file_data, is_read, created_at) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (r["sender_id"], r["recipient_id"], r["subject"], "hrdesk_%d%s" % (r["id"], data_io.PACKAGE_EXTENSION),
                    r["payload"].encode("utf-8"), 0 if r["status"] == "Новое" else 1, r["created_at"]))
        run_change("DELETE FROM exchange_messages WHERE id = ?", (r["id"],))


# сообщения переписки «я - собеседник», которые я не удалил у себя
_MINE = """((sender_id = :me AND recipient_id = :other AND hidden_sender = 0)
         OR (sender_id = :other AND recipient_id = :me AND hidden_recipient = 0))"""


def send(me, other, text="", file_name=None, file_data=None):
    create_table()
    run_change("INSERT INTO messages (sender_id, recipient_id, text, file_name, file_data) VALUES (?, ?, ?, ?, ?)",
               (me, other, text, file_name, file_data))


def history(me, other):
    create_table()
    return run_select("SELECT id, sender_id, text, file_name, length(file_data) AS size, is_read, created_at "
                      "FROM messages WHERE " + _MINE + " ORDER BY id", {"me": me, "other": other})


def mark_read(me, other):
    run_change("UPDATE messages SET is_read = 1 WHERE recipient_id = ? AND sender_id = ? AND is_read = 0", (me, other))


def unread_count(me):
    create_table()
    return run_select("SELECT COUNT(*) FROM messages WHERE recipient_id = ? AND is_read = 0 "
                      "AND hidden_recipient = 0", (me,))[0][0]


def file_bytes(me, message_id):
    rows = run_select("SELECT file_data FROM messages WHERE id = ? AND (sender_id = ? OR recipient_id = ?)",
                      (message_id, me, me))
    if not rows:
        raise ValueError("Сообщение уже удалено")
    return bytes(rows[0][0])


def _purge():
    run_change("DELETE FROM messages WHERE hidden_sender = 1 AND hidden_recipient = 1")


def delete_message(me, message_id, for_all=False):
    if for_all:  # удалить у обоих можно только своё сообщение
        run_change("DELETE FROM messages WHERE id = ? AND sender_id = ?", (message_id, me))
        return
    run_change("UPDATE messages SET hidden_sender = 1 WHERE id = ? AND sender_id = ?", (message_id, me))
    run_change("UPDATE messages SET hidden_recipient = 1, is_read = 1 WHERE id = ? AND recipient_id = ?",
               (message_id, me))
    _purge()


def delete_chat(me, other):
    """Очищает переписку только у меня, у собеседника она остаётся."""
    run_change("UPDATE messages SET hidden_sender = 1 WHERE sender_id = ? AND recipient_id = ?", (me, other))
    run_change("UPDATE messages SET hidden_recipient = 1, is_read = 1 WHERE recipient_id = ? AND sender_id = ?",
               (me, other))
    _purge()


def size_text(size):
    return "%.1f МБ" % (size / 1048576) if size >= 1048576 else "%d КБ" % max(1, size // 1024)


# ---------------------------------------------------------------- окно чата
def _button(text, name, slot):
    button = QPushButton(text)
    button.setObjectName(name)
    button.clicked.connect(slot)
    return button


def _plain(text):
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)  # чужой текст не должен читаться как HTML
    label.setWordWrap(True)
    label.setStyleSheet("background: transparent; border: none;")
    return label


class MessengerWidget(QWidget):
    def __init__(self, user_id, changed_callback=None):
        super().__init__()
        create_table()
        self.me = user_id
        self.other = None
        self.changed_callback = changed_callback
        self.shown = None

        root = QHBoxLayout(self)
        left = QVBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Поиск по имени или почте")
        self.search.textChanged.connect(self.refresh)
        self.contacts = QListWidget()
        self.contacts.currentItemChanged.connect(self.open_chat)
        left.addWidget(self.search)
        left.addWidget(self.contacts, 1)
        box = QWidget()
        box.setLayout(left)
        box.setFixedWidth(250)
        root.addWidget(box)

        right = QVBoxLayout()
        top = QHBoxLayout()
        self.title = QLabel("Выберите собеседника слева")
        self.title.setObjectName("panelTitle")
        self.delete_button = _button("Удалить чат", "dangerButton", self.remove_chat)
        top.addWidget(self.title, 1)
        top.addWidget(self.delete_button)
        right.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.verticalScrollBar().rangeChanged.connect(
            lambda _, maximum: self.scroll.verticalScrollBar().setValue(maximum))
        right.addWidget(self.scroll, 1)

        bottom = QHBoxLayout()
        self.file_button = _button("📎 Файл", "outlineButton", self.attach)
        self.data_button = _button("Данные HRDesk", "outlineButton", self.data_menu)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Сообщение")
        self.input.returnPressed.connect(self.send_text)
        self.send_button = _button("➤", "darkButton", self.send_text)
        for w in (self.file_button, self.data_button, self.input, self.send_button):
            bottom.addWidget(w, 1 if w is self.input else 0)
        right.addLayout(bottom)
        root.addLayout(right, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.isVisible() and self.refresh())
        self.timer.start(3000)
        self.refresh()

    # --- список собеседников ---
    def refresh(self, *_):
        needle = self.search.text().strip().lower()
        rows = run_select("""SELECT u.id, u.name, u.email,
              (SELECT COUNT(*) FROM messages m WHERE m.sender_id = u.id AND m.recipient_id = :me
                 AND m.is_read = 0 AND m.hidden_recipient = 0) AS unread,
              (SELECT MAX(id) FROM messages m WHERE (m.sender_id = :me AND m.recipient_id = u.id AND m.hidden_sender = 0)
                 OR (m.sender_id = u.id AND m.recipient_id = :me AND m.hidden_recipient = 0)) AS last
            FROM users u WHERE u.id != :me AND u.role != :manager ORDER BY last DESC, u.name""", {"me": self.me, "manager": auth.ROLE_MANAGER})
        self.contacts.blockSignals(True)
        self.contacts.clear()
        for r in rows:
            if needle not in (r["name"] + " " + r["email"]).lower():
                continue
            badge = "  ● %d" % r["unread"] if r["unread"] else ""
            item = QListWidgetItem(r["name"] + badge + "\n" + r["email"])
            item.setData(Qt.ItemDataRole.UserRole, (r["id"], r["name"]))
            self.contacts.addItem(item)
            if r["id"] == self.other:
                self.contacts.setCurrentItem(item)
        self.contacts.blockSignals(False)
        self.show_messages()

    def open_chat(self, item, *_):
        if item is None:
            return
        self.other, name = item.data(Qt.ItemDataRole.UserRole)
        self.title.setText(name)
        self.input.clear()
        QTimer.singleShot(0, self.refresh)

    # --- переписка ---
    def show_messages(self):
        for w in (self.delete_button, self.file_button, self.data_button, self.input, self.send_button):
            w.setEnabled(self.other is not None)
        if self.other is None:
            return
        if self.isVisible():
            mark_read(self.me, self.other)
            if self.changed_callback:
                self.changed_callback()
        rows = history(self.me, self.other)
        state = (self.other, [(r["id"], r["is_read"]) for r in rows])
        if state == self.shown:
            return
        self.shown = state
        page = QWidget()
        column = QVBoxLayout(page)
        column.addStretch()
        day = None
        for r in rows:
            if r["created_at"][:10] != day:
                day = r["created_at"][:10]
                date = QLabel(datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m.%Y"))
                column.addWidget(date, 0, Qt.AlignmentFlag.AlignHCenter)
            column.addWidget(self.bubble(r), 0,
                             Qt.AlignmentFlag.AlignRight if r["sender_id"] == self.me else Qt.AlignmentFlag.AlignLeft)
        if not rows:
            column.addWidget(QLabel("Сообщений пока нет"), 0, Qt.AlignmentFlag.AlignHCenter)
        self.scroll.setWidget(page)

    def bubble(self, r):
        mine = r["sender_id"] == self.me
        frame = QFrame()
        frame.setObjectName("bubble")
        frame.setStyleSheet("QFrame#bubble { background: %s; border-radius: 12px; }" %
                            ("#2F4A2A" if mine else "#1E2C26"))
        frame.setMaximumWidth(420)
        layout = QVBoxLayout(frame)
        if r["file_name"]:
            name = _plain("📄 " + r["file_name"] + "\n" + size_text(r["size"]))
            name.setMinimumWidth(260)
            layout.addWidget(name)
            layout.addWidget(_button("Сохранить как…", "outlineButton", lambda _=False, m=r: self.save(m)))
            if not mine and r["file_name"].lower().endswith(data_io.PACKAGE_EXTENSION):
                layout.addWidget(_button("Загрузить в мою базу", "darkButton",
                                         lambda _=False, m=r: self.load(m)))
        if r["text"]:
            text = _plain(r["text"])
            text.setMinimumWidth(min(360, text.fontMetrics().horizontalAdvance(r["text"]) + 12))
            layout.addWidget(text)
        ticks = ("  ✓✓" if r["is_read"] else "  ✓") if mine else ""
        time = _plain(r["created_at"][11:16] + ticks)
        time.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(time)
        frame.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        frame.customContextMenuRequested.connect(lambda pos, f=frame, m=r: self.message_menu(f.mapToGlobal(pos), m))
        return frame

    def message_menu(self, point, r):
        menu = QMenu(self)
        copy = menu.addAction("Копировать текст") if r["text"] else None
        for_me = menu.addAction("Удалить у меня")
        for_all = menu.addAction("Удалить у всех") if r["sender_id"] == self.me else None
        chosen = menu.exec(point)
        if chosen is None:
            return
        if chosen == copy:
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(r["text"])
            return
        delete_message(self.me, r["id"], chosen == for_all)
        self.refresh()

    def remove_chat(self):
        if QMessageBox.question(self, "Удалить чат", "Удалить всю переписку с «" + self.title.text() +
                                "» у вас? У собеседника она останется.") == QMessageBox.StandardButton.Yes:
            delete_chat(self.me, self.other)
            self.refresh()

    # --- отправка и получение ---
    def post(self, text="", file_name=None, file_data=None):
        send(self.me, self.other, text, file_name, file_data)
        self.refresh()

    def send_text(self):
        text = self.input.text().strip()
        if text and self.other is not None:
            self.input.clear()
            self.post(text)

    def attach(self):
        other = self.other
        path, _ = QFileDialog.getOpenFileName(self, "Выберите файл")
        if not path:
            return
        try:
            if os.path.getsize(path) > MAX_FILE:
                QMessageBox.warning(self, "Чат", "Файл больше 20 МБ.")
                return
            with open(path, "rb") as f:
                data = f.read()
        except OSError as error:
            QMessageBox.warning(self, "Чат", "Не удалось прочитать файл: " + str(error))
            return
        self.other = other
        self.post(file_name=os.path.basename(path), file_data=data)

    def data_menu(self):
        if not auth.get_consents(self.me)["sharing"]:
            QMessageBox.information(self, "Чат", "В профиле выключено «Разрешаю делиться данными с другими HR».")
            return
        menu = QMenu(self)
        choices = {menu.addAction("Сотрудники"): ["employees"],
                   menu.addAction("Сотрудники и договоры"): ["employees", "contracts"],
                   menu.addAction("Сотрудники и отпуска"): ["employees", "vacations"],
                   menu.addAction("Всё"): ["employees", "contracts", "vacations"]}
        chosen = menu.exec(self.data_button.mapToGlobal(self.data_button.rect().topLeft()))
        if chosen is None:
            return
        user = auth.get_user_by_id(self.me)
        package = data_io.build_package(choices[chosen], user["name"], user["email"])
        summary = data_io.package_summary(package)
        if QMessageBox.question(self, "Отправка", "Отправить " + summary + "?\nВ данных есть персональные сведения "
                                "(в том числе зарплаты).") != QMessageBox.StandardButton.Yes:
            return
        name = "hrdesk_" + datetime.now().strftime("%Y%m%d_%H%M") + data_io.PACKAGE_EXTENSION
        self.post(summary, name, data_io.package_to_text(package).encode("utf-8"))

    def save(self, r):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить файл", r["file_name"])
        if not path:
            return
        try:
            data = file_bytes(self.me, r["id"])
            with open(path, "wb") as f:
                f.write(data)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Чат", "Не удалось сохранить: " + str(error))

    def load(self, r):
        if QMessageBox.question(self, "Чат", "Загрузить данные из файла в вашу базу?") != QMessageBox.StandardButton.Yes:
            return
        try:
            package = data_io.parse_package(file_bytes(self.me, r["id"]).decode("utf-8"))
            stats = data_io.apply_package(package)
        except Exception as error:
            QMessageBox.warning(self, "Чат", "Не удалось загрузить: " + str(error))
            return
        QMessageBox.information(self, "Данные загружены", data_io.stats_text(stats))
