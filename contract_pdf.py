"""Трудовой договор: формирование PDF, предпросмотр и печать в одном окне."""
import html
import os
import re
import shutil
import tempfile

from PySide6.QtCore import Qt, QMarginsF, QUrl
from PySide6.QtGui import QTextDocument, QPageSize, QPageLayout, QPdfWriter, QDesktopServices
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QFileDialog, QMessageBox, QTextBrowser,
)

import analytics
from database import run_select
from ui_helpers import MONTHS

try:  # встроенный просмотрщик PDF (есть в обычной установке PySide6)
    from PySide6.QtPdf import QPdfDocument
    from PySide6.QtPdfWidgets import QPdfView
    HAS_PDF_VIEW = True
except ImportError:
    HAS_PDF_VIEW = False

# ---- данные работодателя: измените под свою компанию ----
COMPANY_NAME = "ТОО «HRDesk»"
COMPANY_CITY = "г. Астана"
COMPANY_BIN = "______________"
COMPANY_ADDRESS = "______________________________"
DIRECTOR_TITLE = "Директор"
DIRECTOR_NAME = "______________"


def _long_date(iso_text):
    try:
        y, m, d = iso_text.split("-")
        return "«" + str(int(d)).zfill(2) + "» " + MONTHS[int(m) - 1] + " " + y + " г."
    except (ValueError, AttributeError, IndexError):
        return html.escape(str(iso_text or "____________"))


def _money(value):
    return format(int(value or 0), ",").replace(",", " ") + " ₸"


def load_contract(contract_id):
    rows = run_select("""
        SELECT c.*, e.first_name, e.last_name, e.email, e.phone, e.hire_date, e.salary, e.vacation_days,
               d.name AS department, p.title AS position, p.schedule AS schedule
        FROM contracts c
        JOIN employees e ON e.id = c.employee_id
        LEFT JOIN departments d ON d.id = e.department_id
        LEFT JOIN positions p ON p.id = e.position_id
        WHERE c.id = ?""", (contract_id,))
    return rows[0] if rows else None


def contract_file_name(contract):
    base = "Трудовой договор " + contract["number"] + " " + contract["last_name"]
    return re.sub(r'[\\/:*?"<>|]+', "_", base) + ".pdf"


def build_contract_html(c):
    e = html.escape
    employee = c["last_name"] + " " + c["first_name"]
    position = c["position"] or "______________"
    department = c["department"] or "______________"
    schedule = c["schedule"] or "Пн-Пт, 09:00-18:00"
    term = c["term"] or "Бессрочный"
    if term.strip().lower().startswith("бессрочн"):
        term_text = "Настоящий договор заключён на неопределённый срок и вступает в силу с " + _long_date(c["hire_date"] or c["signed_date"])
    else:
        term_text = "Настоящий договор заключён на срок: " + e(term) + ", и вступает в силу с " + _long_date(c["hire_date"] or c["signed_date"])

    return f"""
<html><body style="font-family:'Times New Roman', 'Liberation Serif', serif; font-size:12pt;">
<p align="center" style="font-size:15pt;"><b>ТРУДОВОЙ ДОГОВОР № {e(c["number"])}</b></p>
<table width="100%" border="0"><tr>
<td align="left">{e(COMPANY_CITY)}</td>
<td align="right">{_long_date(c["signed_date"])}</td>
</tr></table>
<p align="justify">{e(COMPANY_NAME)}, именуемое в дальнейшем «Работодатель», в лице {e(DIRECTOR_TITLE.lower())}а
{e(DIRECTOR_NAME)}, действующего на основании Устава, с одной стороны, и гражданин(ка) <b>{e(employee)}</b>,
именуемый(ая) в дальнейшем «Работник», с другой стороны, заключили настоящий договор о нижеследующем.</p>

<p><b>1. Предмет договора</b></p>
<p align="justify">1.1. Работник принимается на работу в подразделение «{e(department)}» на должность «{e(position)}».<br>
1.2. Работа по настоящему договору является для Работника основным местом работы.<br>
1.3. Место работы: {e(COMPANY_ADDRESS)}.</p>

<p><b>2. Срок договора</b></p>
<p align="justify">2.1. {term_text}<br>
2.2. Дата фактического начала работы: {_long_date(c["hire_date"])}</p>

<p><b>3. Режим труда и отдыха</b></p>
<p align="justify">3.1. Режим рабочего времени: {e(schedule)}.<br>
3.2. Работнику предоставляется ежегодный оплачиваемый трудовой отпуск продолжительностью
<b>{int(c["vacation_days"] or 0)}</b> календарных дней.</p>

<p><b>4. Оплата труда</b></p>
<p align="justify">4.1. Работнику устанавливается должностной оклад в размере <b>{_money(c["salary"])}</b> в месяц до удержания налогов и обязательных платежей.<br>
4.2. Заработная плата выплачивается в сроки, установленные правилами внутреннего трудового распорядка Работодателя, не реже одного раза в месяц.</p>

<p><b>5. Права и обязанности сторон</b></p>
<p align="justify">5.1. Работник обязуется добросовестно исполнять трудовые обязанности, соблюдать правила внутреннего трудового распорядка, требования охраны труда и сохранять конфиденциальную информацию Работодателя.<br>
5.2. Работодатель обязуется предоставить Работнику работу, обусловленную договором, обеспечить безопасные условия труда, своевременно и в полном объёме выплачивать заработную плату.</p>

<p><b>6. Ответственность сторон и разрешение споров</b></p>
<p align="justify">6.1. Стороны несут ответственность за неисполнение или ненадлежащее исполнение обязательств в соответствии с законодательством Республики Казахстан.<br>
6.2. Споры разрешаются путём переговоров, а при недостижении согласия — в порядке, установленном законодательством Республики Казахстан.</p>

<p><b>7. Заключительные положения</b></p>
<p align="justify">7.1. Изменения и дополнения к договору оформляются письменным соглашением сторон.<br>
7.2. Договор составлен в двух экземплярах, имеющих одинаковую юридическую силу, по одному для каждой стороны.</p>

<p><b>8. Реквизиты и подписи сторон</b></p>
<table width="100%" border="0" cellpadding="4"><tr>
<td width="50%" valign="top">
<b>Работодатель</b><br>{e(COMPANY_NAME)}<br>БИН: {e(COMPANY_BIN)}<br>Адрес: {e(COMPANY_ADDRESS)}<br><br>
{e(DIRECTOR_TITLE)}<br><br>
______________ / {e(DIRECTOR_NAME)}<br>М.П.
</td>
<td width="50%" valign="top">
<b>Работник</b><br>{e(employee)}<br>ИИН: ______________<br>Телефон: {e(c["phone"] or "______________")}<br>Email: {e(c["email"] or "______________")}<br><br>
Работник<br><br>
______________ / {e(c["last_name"])} {e(c["first_name"][:1])}.
</td>
</tr></table>
</body></html>
"""


def make_document(html_text):
    doc = QTextDocument()
    doc.setHtml(html_text)
    return doc


def write_pdf(html_text, path):
    """Сохраняет договор в PDF (A4, поля 20 мм)."""
    writer = QPdfWriter(path)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(20, 18, 20, 18), QPageLayout.Unit.Millimeter)
    writer.setTitle("Трудовой договор")
    make_document(html_text).print_(writer)


class ContractPreviewDialog(QDialog):
    """Окно договора: показывает PDF, из него же можно сохранить и распечатать."""

    def __init__(self, contract, parent=None):
        super().__init__(parent)
        self.contract = contract
        self.html_text = build_contract_html(contract)
        self.tmp_dir = tempfile.mkdtemp(prefix="hrdesk_")
        self.tmp_pdf = os.path.join(self.tmp_dir, contract_file_name(contract))
        self.pdf_document = None

        self.setWindowTitle("Договор " + contract["number"])
        self.resize(900, 780)
        layout = QVBoxLayout(self)

        info = QLabel(contract["last_name"] + " " + contract["first_name"] + "  •  договор № " + contract["number"])
        info.setObjectName("panelTitle")
        layout.addWidget(info)

        issues = analytics.check_contract(contract)
        banner = QLabel(("AI-проверка договора: найдено замечаний — " + str(len(issues)) + ". " + "; ".join(issues).capitalize() + "."
                         ) if issues else "AI-проверка договора: замечаний нет, данные заполнены полностью.")
        banner.setObjectName("aiBannerWarn" if issues else "aiBanner")
        banner.setWordWrap(True)
        layout.addWidget(banner)

        try:
            write_pdf(self.html_text, self.tmp_pdf)
        except Exception as error:
            QMessageBox.warning(self, "PDF", "Не удалось сформировать PDF: " + str(error))

        if HAS_PDF_VIEW and os.path.exists(self.tmp_pdf):
            self.pdf_document = QPdfDocument(self)
            self.pdf_document.load(self.tmp_pdf)
            view = QPdfView()
            view.setDocument(self.pdf_document)
            view.setPageMode(QPdfView.PageMode.MultiPage)
            view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
            layout.addWidget(view, 1)
        else:
            view = QTextBrowser()
            view.setHtml(self.html_text)
            layout.addWidget(view, 1)

        buttons = QHBoxLayout()
        print_button = QPushButton("Печать")
        save_button = QPushButton("Сохранить PDF")
        open_button = QPushButton("Открыть в программе просмотра")
        close_button = QPushButton("Закрыть")
        print_button.setObjectName("darkButton")
        save_button.setObjectName("outlineButton")
        open_button.setObjectName("outlineButton")
        close_button.setObjectName("outlineButton")
        print_button.clicked.connect(self.print_contract)
        save_button.clicked.connect(self.save_pdf)
        open_button.clicked.connect(self.open_external)
        close_button.clicked.connect(self.accept)
        buttons.addWidget(print_button)
        buttons.addWidget(save_button)
        buttons.addWidget(open_button)
        buttons.addStretch()
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

    def print_contract(self):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setPageMargins(QMarginsF(20, 18, 20, 18), QPageLayout.Unit.Millimeter)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("Печать договора " + self.contract["number"])
        if dialog.exec():
            make_document(self.html_text).print_(printer)

    def save_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить договор", contract_file_name(self.contract), "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        try:
            shutil.copyfile(self.tmp_pdf, path)
            QMessageBox.information(self, "HRDesk", "Договор сохранён:\n" + path)
        except OSError as error:
            QMessageBox.warning(self, "Ошибка", "Не удалось сохранить файл: " + str(error))

    def open_external(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.tmp_pdf))

    def done(self, result):
        # освобождаем PDF, иначе на Windows временный файл останется заблокированным
        if self.pdf_document is not None:
            self.pdf_document.close()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)
        super().done(result)
