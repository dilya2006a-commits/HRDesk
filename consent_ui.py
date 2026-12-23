"""Согласия на обработку персональных данных: окно при входе и те же флажки в профиле."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QCheckBox, QPushButton, QFrame

CONSENTS = [
    ("processing", "Согласен на обработку персональных данных",
     "Обязательно. Хранение и обработка данных сотрудников внутри HRDesk."),
    ("sharing", "Разрешаю делиться данными с другими HR",
     "Отправка карточек, договоров и отпусков коллегам в разделе «Обмен данными»."),
    ("ai", "Разрешаю обезличенный AI-анализ",
     "Во внешнюю языковую модель уходит только сводка без ФИО, почт и отдельных зарплат."),
]


def make_consent_rows(layout, values):
    """Добавляет в layout три флажка с пояснениями. Возвращает словарь {ключ: QCheckBox}."""
    boxes = {}
    for key, title, note in CONSENTS:
        box = QCheckBox(title)
        box.setChecked(bool(values.get(key)))
        text = QLabel(note)
        text.setObjectName("formSubtitle")
        text.setWordWrap(True)
        text.setContentsMargins(28, 0, 0, 0)
        layout.addWidget(box)
        layout.addWidget(text)
        layout.addSpacing(6)
        boxes[key] = box
    return boxes


class ConsentDialog(QDialog):
    """Показывается после первого входа. Без согласия на обработку данных продолжить нельзя."""

    def __init__(self, values=None, parent=None):
        super().__init__(parent)
        self.setObjectName("authWindow")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setWindowTitle("Конфиденциальность")
        self.setMinimumWidth(480)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 28, 28, 28)
        card = QFrame()
        card.setObjectName("authCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(30, 28, 30, 24)
        layout.setSpacing(8)
        outer.addWidget(card)

        brand = QLabel("ПЕРСОНАЛЬНЫЕ ДАННЫЕ")
        brand.setObjectName("brand")
        title = QLabel("Ваши данные под контролем")
        title.setObjectName("formTitle")
        title.setWordWrap(True)
        note = QLabel("Выберите, как программа может использовать данные. Изменить выбор можно в профиле.")
        note.setObjectName("formSubtitle")
        note.setWordWrap(True)
        layout.addWidget(brand)
        layout.addWidget(title)
        layout.addWidget(note)
        layout.addSpacing(10)

        self.boxes = make_consent_rows(layout, values or {})
        self.boxes["processing"].toggled.connect(self.update_button)

        self.continue_button = QPushButton("Продолжить")
        self.continue_button.setObjectName("primaryButton")
        self.continue_button.setCursor(Qt.PointingHandCursor)
        self.continue_button.clicked.connect(self.accept)
        cancel = QPushButton("Отмена")
        cancel.setObjectName("linkButton")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.clicked.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(self.continue_button)
        layout.addWidget(cancel, 0, Qt.AlignCenter)
        self.update_button()

    def update_button(self, *_):
        self.continue_button.setEnabled(self.boxes["processing"].isChecked())

    def values(self):
        return {key: box.isChecked() for key, box in self.boxes.items()}
