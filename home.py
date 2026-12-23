from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout

import analytics
from animations import count_up
from database import run_select
from ui_helpers import make_page_header, make_stat_card, make_table, fill_table, format_date, text_or_dash


def count_rows(sql, params=()):
    rows = run_select(sql, params)
    return rows[0][0]


class HomePage(QWidget):
    def __init__(self, go_to_page):
        super().__init__()
        self.go_to_page = go_to_page

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 24, 30, 24)
        layout.setSpacing(18)

        header_layout, subtitle = make_page_header(
            "ОБЗОР СИСТЕМЫ",
            "Добро пожаловать в HRDesk",
            "Сотрудники, трудовые договоры и отпускные документы в едином защищённом пространстве",
        )
        layout.addLayout(header_layout)

        # четыре карточки с числами
        cards_layout = QHBoxLayout()
        cards_layout.setSpacing(14)
        card1, self.employees_number = make_stat_card("Всего сотрудников", "Кадровых записей")
        card2, self.contracts_number = make_stat_card("Действующих договоров", "Привязано к сотрудникам")
        card3, self.vacation_number = make_stat_card("Сейчас в отпуске", "Одобренные отсутствия")
        card4, self.pending_number = make_stat_card("Ожидают одобрения", "Заявок на отпуск")
        cards_layout.addWidget(card1)
        cards_layout.addWidget(card2)
        cards_layout.addWidget(card3)
        cards_layout.addWidget(card4)
        layout.addLayout(cards_layout)

        bottom_layout = QHBoxLayout()
        bottom_layout.setSpacing(14)

        # левая панель: недавние сотрудники
        recent_panel = QFrame()
        recent_panel.setObjectName("panel")
        recent_layout = QVBoxLayout(recent_panel)
        recent_layout.setContentsMargins(20, 18, 20, 18)
        recent_layout.setSpacing(10)

        recent_titles = QVBoxLayout()
        recent_titles.setSpacing(2)
        recent_title = QLabel("Недавние сотрудники")
        recent_title.setObjectName("panelTitle")
        recent_subtitle = QLabel("Последние принятые сотрудники")
        recent_subtitle.setObjectName("panelSubtitle")
        recent_titles.addWidget(recent_title)
        recent_titles.addWidget(recent_subtitle)

        all_button = QPushButton("Все сотрудники  ›")
        all_button.setObjectName("linkButton")
        all_button.setCursor(Qt.PointingHandCursor)
        all_button.clicked.connect(self.open_employees)

        recent_top = QHBoxLayout()
        recent_top.addLayout(recent_titles)
        recent_top.addStretch()
        recent_top.addWidget(all_button)

        self.recent_table = make_table(["Сотрудник", "Должность", "Отдел", "Дата приёма", "Статус"])

        recent_layout.addLayout(recent_top)
        recent_layout.addWidget(self.recent_table)

        # правая панель: быстрый доступ
        quick_panel = QFrame()
        quick_panel.setObjectName("panel")
        quick_panel.setFixedWidth(300)
        quick_layout = QVBoxLayout(quick_panel)
        quick_layout.setContentsMargins(20, 18, 20, 18)
        quick_layout.setSpacing(10)

        quick_title = QLabel("Быстрый доступ")
        quick_title.setObjectName("panelTitle")
        quick_subtitle = QLabel("Основные процессы системы")
        quick_subtitle.setObjectName("panelSubtitle")

        contracts_button = QPushButton("Трудовые договоры")
        vacations_button = QPushButton("Управление отпусками")
        reports_button = QPushButton("Отчёты и аналитика")
        for button in (contracts_button, vacations_button, reports_button):
            button.setObjectName("outlineButton")
            button.setCursor(Qt.PointingHandCursor)
        contracts_button.clicked.connect(self.open_contracts)
        vacations_button.clicked.connect(self.open_vacations)
        reports_button.clicked.connect(self.open_reports)

        quick_layout.addWidget(quick_title)
        quick_layout.addWidget(quick_subtitle)
        quick_layout.addSpacing(6)
        quick_layout.addWidget(contracts_button)
        quick_layout.addWidget(vacations_button)
        quick_layout.addWidget(reports_button)

        # AI-наблюдения: самое важное из автоматического анализа
        quick_layout.addSpacing(10)
        ai_title = QLabel("AI-наблюдения")
        ai_title.setObjectName("panelTitle")
        self.ai_label = QLabel("")
        self.ai_label.setWordWrap(True)
        self.ai_label.setObjectName("panelSubtitle")
        ai_button = QPushButton("Открыть AI-анализ  ›")
        ai_button.setObjectName("linkButton")
        ai_button.setCursor(Qt.PointingHandCursor)
        ai_button.clicked.connect(self.open_ai)
        quick_layout.addWidget(ai_title)
        quick_layout.addWidget(self.ai_label)
        quick_layout.addWidget(ai_button, 0, Qt.AlignLeft)
        quick_layout.addStretch()

        bottom_layout.addWidget(recent_panel, 1)
        bottom_layout.addWidget(quick_panel)
        layout.addLayout(bottom_layout, 1)

    # номера страниц: 1 Сотрудники, 4 Договоры, 5 Отпуска, 6 Отчёты
    def open_employees(self):
        self.go_to_page(1)

    def open_contracts(self):
        self.go_to_page(4)

    def open_vacations(self):
        self.go_to_page(5)

    def open_reports(self):
        self.go_to_page(6)

    def open_ai(self):
        self.go_to_page(7)

    def refresh(self):
        # все данные берём из базы при каждом открытии страницы
        today = date.today().isoformat()

        employees = count_rows("SELECT COUNT(*) FROM employees")
        contracts = count_rows("SELECT COUNT(*) FROM contracts WHERE status = 'Действует'")
        on_vacation = count_rows(
            "SELECT COUNT(*) FROM vacations WHERE status = 'Одобрена' AND start_date <= ? AND end_date >= ?",
            (today, today),
        )
        pending = count_rows("SELECT COUNT(*) FROM vacations WHERE status = 'Ожидает'")

        count_up(self.employees_number, employees)
        count_up(self.contracts_number, contracts)
        count_up(self.vacation_number, on_vacation)
        count_up(self.pending_number, pending)

        rows = run_select("""
            SELECT e.first_name, e.last_name, e.email, e.hire_date, e.status,
                   p.title AS position_title, d.name AS department_name
            FROM employees e
            LEFT JOIN positions p ON e.position_id = p.id
            LEFT JOIN departments d ON e.department_id = d.id
            ORDER BY e.id DESC
            LIMIT 5
        """)

        table_rows = []
        for row in rows:
            name = row["first_name"] + " " + row["last_name"] + "\n" + text_or_dash(row["email"])
            table_rows.append([
                name,
                text_or_dash(row["position_title"]),
                text_or_dash(row["department_name"]),
                format_date(row["hire_date"]),
                text_or_dash(row["status"]),
            ])
        fill_table(self.recent_table, table_rows)
        self.refresh_ai()

    def refresh_ai(self):
        try:
            result = analytics.analyze()
        except Exception:
            self.ai_label.setText("Анализ временно недоступен.")
            return
        important = [f for f in result["findings"] if f["level"] in (analytics.RISK, analytics.WARN)]
        index_line = "Индекс порядка: " + str(result["score"]) + " / 100"
        if not important:
            self.ai_label.setText(index_line + "\nЗамечаний нет.")
            return
        lines = [index_line]
        for f in important[:3]:
            mark = "● " if f["level"] == analytics.RISK else "○ "
            lines.append(mark + f["title"])
        if len(important) > 3:
            lines.append("и ещё замечаний: " + str(len(important) - 3))
        self.ai_label.setText("\n".join(lines))