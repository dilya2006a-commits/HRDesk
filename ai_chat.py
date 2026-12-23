"""Окна AI-помощника: чат в стиле ChatGPT и анализ резюме кандидата.

Логика вынесена отдельно (chat_store.py, resume_tools.py, analytics.py, ai_client.py), здесь только оформление."""
import html
import os

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout, QScrollArea, QPlainTextEdit,
    QMessageBox, QApplication, QComboBox, QProgressBar, QFileDialog, QSizePolicy,
    QListWidget, QListWidgetItem, QInputDialog, QCompleter,
)

import ai_client
import analytics
import chat_store
import resume_tools
from database import run_select
from style import SURFACE, SURFACE2, BORDER, TEXT, MUTED, ACCENT, ACCENT_TEXT, RED, AMBER, GREEN

STYLE = """
QFrame#chatSidebar { background-color: @SURFACE@; border: 1px solid @BORDER@; border-radius: 14px; }
QListWidget#chatList { background: transparent; border: none; outline: none; }
QListWidget#chatList::item { color: @TEXT@; padding: 8px 10px; border-radius: 8px; }
QListWidget#chatList::item:hover { background-color: @SURFACE2@; }
QListWidget#chatList::item:selected { background-color: @SURFACE2@; color: @ACCENT@; }
QPushButton#vacancyArrow { background-color: @SURFACE2@; border: 1px solid @BORDER@; border-radius: 10px;
    color: @TEXT@; font-size: 16px; min-width: 42px; min-height: 36px; }
QPushButton#vacancyArrow:hover { border-color: @ACCENT@; color: @ACCENT@; }
QScrollArea#chatScroll, QScrollArea#resumeScroll { border: none; background: transparent; }
QWidget#chatMessages, QWidget#resumeContent { background: transparent; }
QFrame#chatUser { background-color: @SURFACE2@; border-radius: 16px; }
QFrame#chatUser QLabel { background: transparent; color: @TEXT@; font-size: 14px; }
QLabel#chatAssistantText { background: transparent; color: @TEXT@; font-size: 14px; }
QLabel#chatAvatar { background-color: @ACCENT@; color: @ACCENT_TEXT@; border-radius: 16px; font-weight: bold; font-size: 11px; }
QLabel#chatTyping { background: transparent; color: @MUTED@; font-size: 14px; }
QLabel#chatTitle { background: transparent; color: @TEXT@; font-size: 30px; font-weight: bold; }
QLabel#chatHint { background: transparent; color: @MUTED@; font-size: 12px; }
QFrame#chatInputBar { background-color: @SURFACE@; border: 1px solid @BORDER@; border-radius: 22px; }
QPlainTextEdit#chatInput { background: transparent; border: none; color: @TEXT@; font-size: 14px; }
QPushButton#chatSend { background-color: @ACCENT@; color: @ACCENT_TEXT@; border: none; border-radius: 19px;
    font-size: 18px; font-weight: bold; min-width: 38px; max-width: 38px; min-height: 38px; max-height: 38px; }
QPushButton#chatSend:disabled { background-color: @SURFACE2@; color: @MUTED@; }
QPushButton#chatChip { background-color: @SURFACE@; border: 1px solid @BORDER@; border-radius: 14px;
    padding: 12px 16px; color: @TEXT@; text-align: left; }
QPushButton#chatChip:hover { border-color: @ACCENT@; }
QPushButton#chatCopy { background: transparent; border: none; color: @MUTED@; font-size: 12px; padding: 2px 6px; }
QPushButton#chatCopy:hover { color: @ACCENT@; }
QFrame#resumePanel { background-color: @SURFACE@; border: 1px solid @BORDER@; border-radius: 16px; }
QFrame#resumePanel QLabel { background: transparent; color: @TEXT@; }
QLabel#resumeHeading { font-size: 18px; font-weight: bold; }
QLabel#resumeSection { font-size: 15px; font-weight: bold; }
QLabel#resumeFileIcon { background-color: @SURFACE2@; border-radius: 8px; color: @ACCENT@; font-weight: bold; }
QLabel#resumeMuted { color: @MUTED@; font-size: 12px; }
QFrame#resumeDivider { background-color: @BORDER@; max-height: 1px; min-height: 1px; border: none; }
QFrame#resumeRecommend { background-color: @SURFACE2@; border-radius: 12px; }
QFrame#resumeRecommend QLabel { background: transparent; color: @TEXT@; }
"""
for _name, _value in (("SURFACE2", SURFACE2), ("SURFACE", SURFACE), ("BORDER", BORDER), ("TEXT", TEXT), ("MUTED", MUTED),
                      ("ACCENT_TEXT", ACCENT_TEXT), ("ACCENT", ACCENT)):
    STYLE = STYLE.replace("@" + _name + "@", _value)

SUGGESTIONS = [
    "Кто работает без трудового договора?",
    "Кому в первую очередь предложить отпуск?",
    "В каком отделе больше всего рисков?",
    "Какие заявки на отпуск просрочены?",
]


def _clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        elif item.layout() is not None:
            _clear_layout(item.layout())


def _markdown(text):
    # одиночные переводы строк в чате должны быть переносами, а не пробелами
    return text.replace("\n", "  \n")


# ================================================================== чат
class ChatWorker(QThread):
    """Запрос к модели в фоне, чтобы окно не зависало."""
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, question, context, history):
        super().__init__()
        self.question = question
        self.context = context
        self.history = history

    def run(self):
        try:
            self.done.emit(ai_client.ask_question(self.question, self.context, self.history))
        except Exception as error:
            self.failed.emit(str(error))


class ChatInput(QPlainTextEdit):
    """Многострочное поле: Enter отправляет, Shift+Enter - новая строка. Растёт до 5 строк."""
    submitted = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("chatInput")
        self.setPlaceholderText("Напишите вопрос AI-помощнику…")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.textChanged.connect(self.fit_height)
        self.fit_height()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not (
                event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit()
            return
        super().keyPressEvent(event)

    def fit_height(self):
        lines = max(1, min(5, int(self.document().size().height())))
        self.setFixedHeight(lines * self.fontMetrics().lineSpacing() + 18)


class ChatWidget(QWidget):
    """Чат: пузыри сообщений, поле ввода внизу, история сохраняется в базе, ответ «печатается»."""

    def __init__(self, user_id, context_provider, ready_check):
        super().__init__()
        self.user_id = user_id
        self.context_provider = context_provider  # () -> текст обезличенной сводки
        self.ready_check = ready_check            # () -> можно ли отправлять (согласие, ключ); сам показывает причину
        self.worker = None
        self.busy = False
        self.has_messages = False
        self.typing_row = None
        self.reveal_state = None
        self.last_user_id = None
        self.chat_id = None  # None - новый чат, в базе он появится после первого вопроса
        self.bubbles = []
        self.setMinimumHeight(260)
        self.setStyleSheet(STYLE)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(10)
        self.sidebar = self.build_sidebar()
        outer.addWidget(self.sidebar)
        root = QVBoxLayout()
        outer.addLayout(root, 1)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        top = QHBoxLayout()
        toggle = QPushButton("☰")
        toggle.setObjectName("outlineButton")
        toggle.setToolTip("Показать или скрыть историю чатов")
        toggle.clicked.connect(lambda: self.sidebar.setVisible(self.sidebar.isHidden()))
        top.addWidget(toggle)
        hint = QLabel("Отвечает по обезличенной сводке: во внешний сервис уходят коды EMP-xxx, имена подставляются "
                      "только на вашем компьютере.")
        hint.setObjectName("chatHint")
        hint.setWordWrap(True)
        top.addWidget(hint, 1)
        root.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("chatScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        self.messages = QWidget()
        self.messages.setObjectName("chatMessages")
        self.messages_layout = QVBoxLayout(self.messages)
        self.messages_layout.setContentsMargins(6, 6, 6, 6)
        self.messages_layout.setSpacing(14)
        self.messages_layout.addStretch(1)
        self.scroll.setWidget(self.messages)
        root.addWidget(self.scroll, 1)

        self.empty = self.build_empty_state()
        self.messages_layout.insertWidget(0, self.empty)

        bar = QFrame()
        bar.setObjectName("chatInputBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(16, 6, 8, 6)
        self.input = ChatInput()
        self.input.submitted.connect(self.send)
        self.send_button = QPushButton("↑")
        self.send_button.setObjectName("chatSend")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.clicked.connect(self.send)
        bar_layout.addWidget(self.input, 1)
        bar_layout.addWidget(self.send_button, 0, Qt.AlignmentFlag.AlignBottom)
        root.addWidget(bar)
        note = QLabel("Enter — отправить, Shift+Enter — новая строка. AI может ошибаться: важные данные проверяйте.")
        note.setObjectName("chatHint")
        note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(note)

        self.typing_timer = QTimer(self)
        self.typing_timer.timeout.connect(self.typing_tick)
        self.typing_step = 0
        self.reveal_timer = QTimer(self)
        self.reveal_timer.timeout.connect(self.reveal_tick)

        chats = chat_store.list_chats(self.user_id)
        if chats:  # открываем последний разговор
            self.chat_id = chats[0]["id"]
            self.load_history()
        self.refresh_chats()

    def build_sidebar(self):
        panel = QFrame()
        panel.setObjectName("chatSidebar")
        panel.setFixedWidth(220)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)
        new_button = QPushButton("+ Новый чат")
        new_button.setObjectName("outlineButton")
        new_button.clicked.connect(self.new_chat)
        layout.addWidget(new_button)
        self.chat_list = QListWidget()
        self.chat_list.setObjectName("chatList")
        self.chat_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.chat_list.itemClicked.connect(self.open_chat)
        layout.addWidget(self.chat_list, 1)
        for text, handler in (("Переименовать", self.rename_chat), ("Удалить чат", self.delete_chat)):
            button = QPushButton(text)
            button.setObjectName("chatCopy")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(handler)
            layout.addWidget(button)
        return panel

    def refresh_chats(self):
        self.chat_list.clear()
        for chat in chat_store.list_chats(self.user_id):
            item = QListWidgetItem(chat["title"])
            item.setData(Qt.ItemDataRole.UserRole, chat["id"])
            item.setToolTip(chat["title"] + "\n" + chat["updated_at"][:16])
            self.chat_list.addItem(item)
            if chat["id"] == self.chat_id:
                self.chat_list.setCurrentItem(item)

    def open_chat(self, item):
        chat_id = item.data(Qt.ItemDataRole.UserRole)
        if self.busy or chat_id == self.chat_id:
            return
        self.clear_messages()
        self.chat_id = chat_id
        self.load_history()
        self.input.setFocus()

    def rename_chat(self):
        item = self.chat_list.currentItem()
        if item is None or self.busy:
            return
        title, ok = QInputDialog.getText(self, "Переименовать чат", "Название:", text=item.text())
        if ok and title.strip():
            chat_store.rename_chat(item.data(Qt.ItemDataRole.UserRole), title)
            self.refresh_chats()

    def delete_chat(self):
        item = self.chat_list.currentItem()
        if item is None or self.busy:
            return
        answer = QMessageBox.question(self, "Удалить чат", "Удалить чат «" + item.text() + "»?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        chat_store.delete_chat(item.data(Qt.ItemDataRole.UserRole))
        self.new_chat()

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self.input.setFocus)  # открыли раздел - можно сразу печатать

    # ----- пустой экран с подсказками -----
    def build_empty_state(self):
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setSpacing(14)
        layout.addStretch(1)
        title = QLabel("Чем могу помочь?")
        title.setObjectName("chatTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        grid = QGridLayout()
        grid.setSpacing(10)
        for index, text in enumerate(SUGGESTIONS):
            chip = QPushButton(text)
            chip.setObjectName("chatChip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda checked=False, t=text: self.ask(t))
            grid.addWidget(chip, index // 2, index % 2)
        layout.addLayout(grid)
        layout.addStretch(1)
        return box

    # ----- сообщения -----
    def insert_row(self, row):
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, row)
        self.empty.hide()
        self.has_messages = True
        self.apply_widths()
        self.scroll_to_bottom()

    def add_user_bubble(self, text):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        frame = QFrame()
        frame.setObjectName("chatUser")
        inner = QVBoxLayout(frame)
        inner.setContentsMargins(16, 10, 16, 10)
        label = QLabel(text)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        inner.addWidget(label)
        layout.addWidget(frame)
        self.bubbles.append((frame, 0.75))
        self.insert_row(row)

    def make_avatar(self):
        avatar = QLabel("AI")
        avatar.setObjectName("chatAvatar")
        avatar.setFixedSize(32, 32)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        return avatar

    def add_assistant_bubble(self, shown_text, animate=False):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.make_avatar(), 0, Qt.AlignmentFlag.AlignTop)
        column = QWidget()
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 4, 0, 0)
        column_layout.setSpacing(2)
        label = QLabel("" if animate else _markdown(shown_text))
        label.setObjectName("chatAssistantText")
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.MarkdownText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        column_layout.addWidget(label)
        copy_button = QPushButton("Копировать")
        copy_button.setObjectName("chatCopy")
        copy_button.setCursor(Qt.CursorShape.PointingHandCursor)
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(shown_text))
        column_layout.addWidget(copy_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(column, 1)
        self.bubbles.append((column, 0.9))
        self.insert_row(row)
        return label

    def add_error_bubble(self, message):
        label = self.add_assistant_bubble("Не удалось получить ответ: " + message)
        label.setStyleSheet("color: " + RED + ";")

    def apply_widths(self):
        width = max(320, self.scroll.viewport().width())
        for frame, share in self.bubbles:
            frame.setMaximumWidth(int(width * share))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.apply_widths()

    def scroll_to_bottom(self):
        bar = self.scroll.verticalScrollBar()
        QTimer.singleShot(0, lambda: bar.setValue(bar.maximum()))

    # ----- «печатает…» и посимвольный вывод ответа -----
    def show_typing(self):
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.addWidget(self.make_avatar(), 0, Qt.AlignmentFlag.AlignTop)
        self.typing_label = QLabel("●")
        self.typing_label.setObjectName("chatTyping")
        layout.addWidget(self.typing_label, 1)
        self.typing_row = row
        self.typing_step = 0
        self.insert_row(row)
        self.typing_timer.start(380)

    def typing_tick(self):
        self.typing_step = (self.typing_step + 1) % 3
        self.typing_label.setText(" ".join(["●"] * (self.typing_step + 1)))

    def hide_typing(self):
        self.typing_timer.stop()
        if self.typing_row is not None:
            self.typing_row.deleteLater()
            self.typing_row = None

    def start_reveal(self, label, text):
        self.finish_reveal()
        step = max(4, len(text) // 140)
        self.reveal_state = {"label": label, "text": text, "pos": 0, "step": step}
        self.reveal_timer.start(18)

    def reveal_tick(self):
        state = self.reveal_state
        if state is None:
            self.reveal_timer.stop()
            return
        state["pos"] = min(len(state["text"]), state["pos"] + state["step"])
        state["label"].setText(_markdown(state["text"][:state["pos"]]))
        self.scroll_to_bottom()
        if state["pos"] >= len(state["text"]):
            self.finish_reveal()

    def finish_reveal(self):
        state = self.reveal_state
        self.reveal_timer.stop()
        if state is not None:
            state["label"].setText(_markdown(state["text"]))
            self.reveal_state = None

    # ----- отправка -----
    def ask(self, text):
        self.input.setPlainText(text)
        self.send()

    def set_busy(self, busy):
        self.busy = busy
        self.send_button.setEnabled(not busy)
        self.sidebar.setEnabled(not busy)  # пока ждём ответ, чат не переключаем

    def send(self):
        text = self.input.toPlainText().strip()
        if not text or self.busy:
            return
        if not self.ready_check():
            return
        self.finish_reveal()
        history = [] if self.chat_id is None else chat_store.history_for_model(self.user_id, chat_id=self.chat_id)
        for turn in history:  # вопросы пользователя могли содержать имена - обезличиваем и в истории
            if turn["role"] == "user":
                turn["content"] = analytics.anonymize_text(turn["content"])
        self.input.clear()
        if self.chat_id is None:
            self.chat_id = chat_store.create_chat(self.user_id, text)
        self.last_user_id = chat_store.add_message(self.user_id, "user", text, self.chat_id)
        self.refresh_chats()
        self.add_user_bubble(text)
        self.show_typing()
        self.set_busy(True)
        context = self.context_provider()
        self.worker = ChatWorker(analytics.anonymize_text(text), context, history)
        self.worker.done.connect(self.on_answer)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_answer(self, answer):
        self.hide_typing()
        chat_store.add_message(self.user_id, "assistant", answer, self.chat_id)  # в базе - с кодами, как у модели
        shown = analytics.restore_names(answer)                     # на экране - с именами
        label = self.add_assistant_bubble(shown, animate=True)
        self.start_reveal(label, shown)
        self.set_busy(False)
        self.input.setFocus()

    def on_failed(self, message):
        self.hide_typing()
        if self.last_user_id is not None:
            chat_store.delete_message(self.last_user_id)  # вопрос без ответа не тянем в историю
            self.last_user_id = None
        if self.chat_id is not None and not chat_store.load_messages(self.user_id, chat_id=self.chat_id):
            chat_store.delete_chat(self.chat_id)  # пустой чат в истории не оставляем
            self.chat_id = None
        self.refresh_chats()
        self.add_error_bubble(message)
        self.set_busy(False)

    # ----- история и новый чат -----
    def load_history(self):
        for message in chat_store.load_messages(self.user_id, chat_id=self.chat_id):
            if message["role"] == "user":
                self.add_user_bubble(message["content"])
            else:
                self.add_assistant_bubble(analytics.restore_names(message["content"]))
        if self.has_messages:
            self.scroll_to_bottom()

    def new_chat(self):
        if self.busy:
            return
        self.clear_messages()
        self.chat_id = None
        self.refresh_chats()
        self.input.setFocus()

    def clear_messages(self):
        self.finish_reveal()
        # убираем все сообщения, кроме пустого экрана и растяжки
        for index in reversed(range(self.messages_layout.count())):
            item = self.messages_layout.itemAt(index)
            widget = item.widget()
            if widget is not None and widget is not self.empty:
                self.messages_layout.takeAt(index)
                widget.deleteLater()
        self.bubbles = []
        self.has_messages = False
        self.empty.show()


# ================================================================== анализ резюме
class ResumeWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, vacancy, requirements, text):
        super().__init__()
        self.vacancy = vacancy
        self.requirements = requirements
        self.text = text

    def run(self):
        try:
            self.done.emit(resume_tools.analyze_resume(self.vacancy, self.requirements, self.text))
        except Exception as error:
            self.failed.emit(str(error))


class ResumeWidget(QWidget):
    """Загрузка резюме -> выбор вакансии -> процент совпадения, сильные и слабые стороны,
    рекомендация HR и вопросы для собеседования."""

    def __init__(self, user_id, ready_check):
        super().__init__()
        self.user_id = user_id
        self.ready_check = ready_check
        self.worker = None
        self.resume_text = None
        self.file_name = ""
        self.result = None
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        page = QVBoxLayout(self)
        page.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("resumeScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setObjectName("resumeContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)
        scroll.setWidget(content)
        page.addWidget(scroll)

        # --- 1. резюме
        upload = QFrame()
        upload.setObjectName("resumePanel")
        up = QVBoxLayout(upload)
        up.setContentsMargins(18, 16, 18, 16)
        up.setSpacing(10)
        heading = QLabel("Загрузите резюме кандидата")
        heading.setObjectName("resumeHeading")
        up.addWidget(heading)
        row = QHBoxLayout()
        icon = QLabel("PDF")
        icon.setObjectName("resumeFileIcon")
        icon.setFixedSize(46, 46)
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        names = QVBoxLayout()
        self.file_label = QLabel("Файл не выбран")
        self.file_label.setObjectName("resumeSection")
        self.file_hint = QLabel("PDF / DOCX / TXT, до 10 МБ. Можно перетащить файл в это окно.")
        self.file_hint.setObjectName("resumeMuted")
        self.file_hint.setWordWrap(True)
        names.addWidget(self.file_label)
        names.addWidget(self.file_hint)
        pick = QPushButton("Выбрать файл…")
        pick.setObjectName("outlineButton")
        pick.clicked.connect(self.pick_file)
        row.addWidget(icon)
        row.addLayout(names, 1)
        row.addWidget(pick)
        up.addLayout(row)
        layout.addWidget(upload)

        # --- 2. вакансия
        vacancy_panel = QFrame()
        vacancy_panel.setObjectName("resumePanel")
        vp = QVBoxLayout(vacancy_panel)
        vp.setContentsMargins(18, 16, 18, 16)
        vp.setSpacing(8)
        label = QLabel("Выберите вакансию")
        label.setObjectName("resumeHeading")
        vp.addWidget(label)
        self.vacancy_box = QComboBox()
        self.vacancy_box.setEditable(True)
        self.vacancy_box.lineEdit().setPlaceholderText("Выберите из списка должностей или впишите свою")
        self.vacancy_box.setMinimumHeight(38)
        self.vacancy_box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        completer = self.vacancy_box.completer()  # поиск по любой части названия
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        picker = QHBoxLayout()
        picker.setSpacing(8)
        list_button = QPushButton("▼")
        list_button.setObjectName("vacancyArrow")
        list_button.setToolTip("Весь список вакансий")
        list_button.setCursor(Qt.CursorShape.PointingHandCursor)
        list_button.clicked.connect(lambda checked=False: self.vacancy_box.showPopup())
        picker.addWidget(self.vacancy_box, 1)
        picker.addWidget(list_button)
        vp.addLayout(picker)
        req_label = QLabel("Требования к вакансии (необязательно)")
        req_label.setObjectName("resumeMuted")
        vp.addWidget(req_label)
        self.requirements = QPlainTextEdit()
        self.requirements.setPlaceholderText("Обязанности, нужный опыт, навыки, образование — чем точнее, тем лучше оценка")
        self.requirements.setFixedHeight(84)
        vp.addWidget(self.requirements)
        button_row = QHBoxLayout()
        self.analyze_button = QPushButton("Проанализировать резюме")
        self.analyze_button.setObjectName("darkButton")
        self.analyze_button.clicked.connect(self.analyze)
        self.status = QLabel("")
        self.status.setObjectName("resumeMuted")
        self.status.setWordWrap(True)
        button_row.addWidget(self.analyze_button)
        button_row.addWidget(self.status, 1)
        vp.addLayout(button_row)
        layout.addWidget(vacancy_panel)

        # --- 3. результат (появляется после анализа)
        self.result_panel = QFrame()
        self.result_panel.setObjectName("resumePanel")
        rp = QVBoxLayout(self.result_panel)
        rp.setContentsMargins(18, 16, 18, 16)
        rp.setSpacing(10)
        title = QLabel("Результат анализа")
        title.setObjectName("resumeHeading")
        rp.addWidget(title)
        score_row = QHBoxLayout()
        self.percent_label = QLabel("")
        self.badge_label = QLabel("")
        score_row.addWidget(self.percent_label)
        score_row.addStretch(1)
        score_row.addWidget(self.badge_label)
        rp.addLayout(score_row)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(12)
        rp.addWidget(self.progress)
        self.summary_label = QLabel("")
        self.summary_label.setWordWrap(True)
        rp.addWidget(self.summary_label)
        rp.addWidget(self.divider())
        results_title = QLabel("Результаты:")
        results_title.setObjectName("resumeSection")
        rp.addWidget(results_title)
        self.points_layout = QVBoxLayout()
        self.points_layout.setSpacing(6)
        rp.addLayout(self.points_layout)
        rp.addWidget(self.divider())
        rec_title = QLabel("Рекомендация HR")
        rec_title.setObjectName("resumeSection")
        rp.addWidget(rec_title)
        self.recommend_frame = QFrame()
        self.recommend_frame.setObjectName("resumeRecommend")
        rf = QVBoxLayout(self.recommend_frame)
        rf.setContentsMargins(14, 12, 14, 12)
        self.verdict_label = QLabel("")
        self.recommend_label = QLabel("")
        self.recommend_label.setWordWrap(True)
        rf.addWidget(self.verdict_label)
        rf.addWidget(self.recommend_label)
        rp.addWidget(self.recommend_frame)
        rp.addWidget(self.divider())
        questions_title = QLabel("Вопросы для собеседования")
        questions_title.setObjectName("resumeSection")
        rp.addWidget(questions_title)
        self.questions_layout = QVBoxLayout()
        self.questions_layout.setSpacing(6)
        rp.addLayout(self.questions_layout)
        actions = QHBoxLayout()
        copy_button = QPushButton("Копировать вопросы")
        copy_button.setObjectName("outlineButton")
        copy_button.clicked.connect(self.copy_questions)
        save_button = QPushButton("Сохранить отчёт")
        save_button.setObjectName("outlineButton")
        save_button.clicked.connect(self.save_report)
        actions.addWidget(copy_button)
        actions.addWidget(save_button)
        actions.addStretch(1)
        rp.addLayout(actions)
        disclaimer = QLabel("Оценка подготовлена AI по тексту резюме и является подсказкой. "
                            "Решение о кандидате принимает HR-специалист.")
        disclaimer.setObjectName("resumeMuted")
        disclaimer.setWordWrap(True)
        rp.addWidget(disclaimer)
        self.result_panel.hide()
        layout.addWidget(self.result_panel)
        layout.addStretch(1)

        self.reload_vacancies()

    def divider(self):
        line = QFrame()
        line.setObjectName("resumeDivider")
        return line

    def reload_vacancies(self):
        current = self.vacancy_box.currentText()
        self.vacancy_box.clear()
        try:
            for row in run_select("SELECT DISTINCT title FROM positions ORDER BY title"):
                self.vacancy_box.addItem(row["title"])
        except Exception:
            pass
        self.vacancy_box.setCurrentIndex(-1)
        self.vacancy_box.setEditText(current)

    def showEvent(self, event):
        super().showEvent(event)
        self.reload_vacancies()  # должности могли измениться на другой странице

    # ----- файл -----
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            self.load_file(urls[0].toLocalFile())

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Резюме кандидата", "", resume_tools.FILE_FILTER)
        if path:
            self.load_file(path)

    def load_file(self, path):
        try:
            text = resume_tools.extract_text(path)
        except resume_tools.ResumeError as error:
            self.resume_text = None
            self.file_name = ""
            self.file_label.setText("Файл не выбран")
            self.file_hint.setText(str(error))
            self.file_hint.setStyleSheet("color: " + RED + ";")
            return
        self.resume_text = text
        self.file_name = os.path.basename(path)
        self.file_label.setText(self.file_name)
        self.file_hint.setText("Текст прочитан: " + str(len(text)) + " символов. Теперь выберите вакансию.")
        self.file_hint.setStyleSheet("")

    # ----- анализ -----
    def analyze(self):
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.resume_text:
            QMessageBox.information(self, "Резюме", "Сначала загрузите резюме кандидата (PDF, DOCX или TXT).")
            return
        vacancy = self.vacancy_box.currentText().strip()
        if not vacancy:
            QMessageBox.information(self, "Резюме", "Выберите вакансию или впишите её название.")
            return
        if not self.ready_check():
            return
        answer = QMessageBox.question(
            self, "Отправка резюме",
            "Текст резюме будет отправлен во внешнюю языковую модель. Почта, телефоны и ссылки скрываются, "
            "но имя кандидата и места работы в тексте остаются.\n\nУбедитесь, что у кандидата есть согласие "
            "на обработку данных. Продолжить?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.analyze_button.setEnabled(False)
        self.status.setStyleSheet("")
        self.status.setText("Анализирую резюме… обычно 10–30 секунд")
        self.worker = ResumeWorker(vacancy, self.requirements.toPlainText(), self.resume_text)
        self.worker.done.connect(self.on_done)
        self.worker.failed.connect(self.on_failed)
        self.worker.start()

    def on_failed(self, message):
        self.analyze_button.setEnabled(True)
        self.status.setStyleSheet("color: " + RED + ";")
        self.status.setText(message)

    def on_done(self, result):
        self.analyze_button.setEnabled(True)
        self.status.setText("")
        self.result = result
        self.render_result(result)

    def point_label(self, icon, color, text):
        label = QLabel("<span style='color:" + color + ";font-weight:bold'>" + icon + "</span>&nbsp; " + html.escape(text))
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    def render_result(self, result):
        badge, color = resume_tools.level_of(result["match"])
        self.percent_label.setText(str(result["match"]) + "%")
        self.percent_label.setStyleSheet("font-size: 44px; font-weight: bold; color: " + color + ";")
        self.badge_label.setText(badge)
        self.badge_label.setStyleSheet("background-color: rgba(255,255,255,0.06); color: " + color +
                                       "; font-weight: bold; border-radius: 12px; padding: 5px 14px;")
        self.progress.setValue(result["match"])
        self.progress.setStyleSheet("QProgressBar { background-color: " + SURFACE2 + "; border: none; border-radius: 6px; }"
                                    "QProgressBar::chunk { background-color: " + color + "; border-radius: 6px; }")
        self.summary_label.setText(result["summary"])
        self.summary_label.setVisible(bool(result["summary"]))

        _clear_layout(self.points_layout)
        for text in result["strengths"]:
            self.points_layout.addWidget(self.point_label("✓", GREEN, text))
        for text in result["gaps"]:
            self.points_layout.addWidget(self.point_label("⚠", AMBER, text))

        verdict_color = GREEN if result["verdict"] == "Подходит" else AMBER if result["verdict"] == "Частично подходит" else RED
        self.verdict_label.setText(result["verdict"])
        self.verdict_label.setStyleSheet("font-size: 16px; font-weight: bold; color: " + verdict_color + ";")
        self.recommend_label.setText(result["recommendation"] or "—")

        _clear_layout(self.questions_layout)
        for number, question in enumerate(result["questions"], 1):
            label = QLabel(str(number) + ". " + question)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.questions_layout.addWidget(label)
        self.result_panel.show()

    # ----- действия с результатом -----
    def copy_questions(self):
        if self.result and self.result["questions"]:
            QApplication.clipboard().setText("\n".join(str(i + 1) + ". " + q for i, q in enumerate(self.result["questions"])))
            self.status.setStyleSheet("")
            self.status.setText("Вопросы скопированы")

    def save_report(self):
        if not self.result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить отчёт", "otchet_rezyume.txt", "Текстовый файл (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(resume_tools.report_text(self.result, self.vacancy_box.currentText().strip(), self.file_name))
        except OSError as error:
            QMessageBox.warning(self, "Отчёт", "Не удалось сохранить файл: " + str(error))
            return
        QMessageBox.information(self, "HRDesk", "Отчёт сохранён:\n" + path)
