from datetime import date

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame, QLabel, QVBoxLayout, QTableWidget, QTableWidgetItem,
    QHeaderView, QAbstractItemView,
)

MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]

# цвета статусов в таблицах
STATUS_COLORS = {
    "Активен": "#6EDBA0",
    "Действует": "#6EDBA0",
    "Одобрена": "#6EDBA0",
    "Ожидает": "#F5BE55",
    "Ожидает подписания": "#F5BE55",
    "Неактивен": "#F5BE55",
    "Истёк": "#FF7B6E",
    "Отклонена": "#FF7B6E",
}


def format_date(iso_text):
    # "2025-01-13" -> "13.01.2025"
    if iso_text is None or iso_text == "":
        return ""
    parts = iso_text.split("-")
    if len(parts) != 3:
        return iso_text
    return parts[2] + "." + parts[1] + "." + parts[0]


def today_text():
    today = date.today()
    return str(today.day) + " " + MONTHS[today.month - 1] + " " + str(today.year) + " г."


def employee_code(employee_id):
    return "EMP-" + str(employee_id).zfill(3)


def text_or_dash(value):
    if value is None or value == "":
        return "—"
    return str(value)


def make_page_header(eyebrow, title, subtitle):
    # маленькая надпись, большой заголовок и описание страницы
    layout = QVBoxLayout()
    layout.setSpacing(4)

    eyebrow_label = QLabel(eyebrow)
    eyebrow_label.setObjectName("eyebrow")
    title_label = QLabel(title)
    title_label.setObjectName("pageTitle")
    subtitle_label = QLabel(subtitle)
    subtitle_label.setObjectName("pageSubtitle")

    layout.addWidget(eyebrow_label)
    layout.addWidget(title_label)
    layout.addWidget(subtitle_label)
    return layout, subtitle_label


def make_stat_card(title, note, dark=False):
    # карточка с числом; dark=True делает её тёмно-зелёной
    card = QFrame()
    title_label = QLabel(title)
    number_label = QLabel("0")
    note_label = QLabel(note)

    if dark:
        card.setObjectName("statCardDark")
        title_label.setObjectName("statTitleDark")
        number_label.setObjectName("statNumberDark")
        note_label.setObjectName("statNoteDark")
    else:
        card.setObjectName("statCard")
        title_label.setObjectName("statTitle")
        number_label.setObjectName("statNumber")
        note_label.setObjectName("statNote")

    layout = QVBoxLayout(card)
    layout.setContentsMargins(18, 16, 18, 16)
    layout.setSpacing(4)
    layout.addWidget(title_label)
    layout.addWidget(number_label)
    layout.addWidget(note_label)
    return card, number_label


def make_table(headers):
    table = QTableWidget()
    table.setColumnCount(len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(56)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setSelectionMode(QAbstractItemView.SingleSelection)
    table.setShowGrid(False)
    table.setSortingEnabled(True)  # клик по заголовку столбца сортирует таблицу
    return table


def fill_table(table, rows):
    # rows - список строк, каждая строка - список текстов для ячеек
    was_sorting = table.isSortingEnabled()
    table.setSortingEnabled(False)  # отключаем на время заполнения, иначе строки перемешаются
    table.setRowCount(len(rows))
    for row_number in range(len(rows)):
        for column_number in range(len(rows[row_number])):
            text = str(rows[row_number][column_number])
            item = QTableWidgetItem(text)
            if text in STATUS_COLORS:
                item.setForeground(QColor(STATUS_COLORS[text]))
            table.setItem(row_number, column_number, item)
    table.setSortingEnabled(was_sorting)