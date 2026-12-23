# Тёмная тема HRDesk: глубокий графитово-зелёный фон и салатовый акцент.
# Все цвета собраны здесь - меняйте их в одном месте.
BG = "#0D1411"          # фон окон
BG2 = "#111A16"         # верхняя строка, поля
SURFACE = "#17221D"     # панели и карточки
SURFACE2 = "#1E2C26"    # приподнятые элементы, заголовки таблиц
BORDER = "#2B3C34"
TEXT = "#E9EFEB"
MUTED = "#93A79C"
ACCENT = "#C6F36B"      # фирменный салатовый
ACCENT_HOVER = "#D5F98C"
ACCENT_TEXT = "#0D1411"  # текст на салатовом
RED = "#FF7B6E"
AMBER = "#F5BE55"
GREEN = "#6EDBA0"

# старые имена оставлены для совместимости
DARK_GREEN = SURFACE
LIME = ACCENT
LIGHT_BG = BG
WHITE = SURFACE
TEXT_COLOR = TEXT
ERROR_COLOR = RED


def apply_dark_palette(app):
    """Палитра для встроенных элементов Qt (стрелки, галочки, диалоги), чтобы они тоже были тёмными."""
    from PySide6.QtGui import QPalette, QColor

    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: BG,
        QPalette.ColorRole.WindowText: TEXT,
        QPalette.ColorRole.Base: BG2,
        QPalette.ColorRole.AlternateBase: SURFACE,
        QPalette.ColorRole.Text: TEXT,
        QPalette.ColorRole.Button: SURFACE2,
        QPalette.ColorRole.ButtonText: TEXT,
        QPalette.ColorRole.ToolTipBase: SURFACE2,
        QPalette.ColorRole.ToolTipText: TEXT,
        QPalette.ColorRole.Highlight: ACCENT,
        QPalette.ColorRole.HighlightedText: ACCENT_TEXT,
        QPalette.ColorRole.PlaceholderText: MUTED,
        QPalette.ColorRole.Link: ACCENT,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#5E7066"))
    app.setPalette(palette)


APP_STYLE = """
QWidget {
    font-family: Inter, "Segoe UI", Arial, sans-serif;
    font-size: 14px;
    color: #E9EFEB;
}

QDialog, QMessageBox, QInputDialog {
    background-color: #111A16;
}
QMessageBox QLabel, QInputDialog QLabel { color: #E9EFEB; background: transparent; }

QToolTip {
    background-color: #1E2C26; color: #E9EFEB; border: 1px solid #2B3C34; padding: 6px;
}

/* ---------- окна входа и регистрации ---------- */

QWidget#authWindow, QDialog#authWindow {
    background-color: qradialgradient(cx:0.25, cy:0.15, radius:1.1, fx:0.25, fy:0.15, stop:0 #1D3329, stop:0.55 #0F1814, stop:1 #090E0C);
}

QFrame#authCard {
    background-color: #121C17;
    border: 1px solid #2B3C34;
    border-radius: 20px;
}
QFrame#authCard QLabel, QFrame#authCard QCheckBox { background: transparent; }

QLabel#brand {
    color: #C6F36B; font-size: 13px; font-weight: bold; background: transparent;
}
QLabel#formTitle {
    font-size: 28px; font-weight: bold; color: #F4F8F5; background: transparent;
}
QLabel#formSubtitle { font-size: 13px; color: #93A79C; background: transparent; }
QLabel#fieldLabel { font-size: 12px; font-weight: bold; color: #93A79C; background: transparent; }
QLabel#errorLabel { color: #FF7B6E; background: transparent; }
QLabel#codeLabel {
    background-color: #1E2C26; border: 1px dashed #C6F36B; border-radius: 8px;
    padding: 8px 12px; color: #C6F36B; font-weight: bold;
}
QFrame#authCard QLabel#infoNote, QLabel#infoNote {
    background-color: rgba(198, 243, 107, 10%); border: 1px solid rgba(198, 243, 107, 30%);
    border-radius: 8px; padding: 8px 10px; color: #DCEFB5;
}

/* ---------- поля ввода ---------- */

QLineEdit, QComboBox, QDateEdit, QSpinBox, QTextEdit, QPlainTextEdit {
    background-color: #0F1814;
    border: 1px solid #2B3C34;
    border-radius: 10px;
    padding: 8px 12px;
    color: #E9EFEB;
    selection-background-color: #C6F36B;
    selection-color: #0D1411;
}
QLineEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus, QTextEdit:focus {
    border: 1px solid #C6F36B;
}
QLineEdit:disabled { color: #5E7066; }

QSpinBox { padding-right: 30px; min-height: 24px; }
QSpinBox::up-button, QSpinBox::down-button {
    subcontrol-origin: border; width: 26px; background-color: #1E2C26; border-left: 1px solid #2B3C34;
}
QSpinBox::up-button { subcontrol-position: right top; border-top-right-radius: 9px; }
QSpinBox::down-button { subcontrol-position: right bottom; border-bottom-right-radius: 9px; }
QSpinBox::up-button:hover, QSpinBox::down-button:hover { background-color: #2E4A3C; }

QComboBox::drop-down { border: none; width: 26px; }
QComboBox QAbstractItemView {
    background-color: #17221D; color: #E9EFEB; border: 1px solid #2B3C34;
    selection-background-color: #C6F36B; selection-color: #0D1411; outline: none;
}

QCheckBox { spacing: 10px; background: transparent; }
QCheckBox::indicator {
    width: 18px; height: 18px; border: 2px solid #5F7A6C; border-radius: 5px; background-color: #0F1814;
}
QCheckBox::indicator:hover { border-color: #C6F36B; }
QCheckBox::indicator:checked { background-color: #C6F36B; border-color: #C6F36B; image: url(CHECK_ICON_PATH); }
QCheckBox::indicator:checked:hover { background-color: #D5F98C; border-color: #D5F98C; image: url(CHECK_ICON_PATH); }

/* ---------- кнопки ---------- */

QPushButton#primaryButton {
    background-color: #C6F36B; color: #0D1411; font-weight: bold;
    border: none; border-radius: 10px; padding: 13px;
}
QPushButton#primaryButton:hover { background-color: #D5F98C; }
QPushButton#primaryButton:disabled { background-color: #2B3C34; color: #6F8278; }

QPushButton#linkButton {
    background-color: transparent; color: #C6F36B; font-weight: bold; border: none; padding: 4px;
}
QPushButton#linkButton:hover { color: #E3FBAE; text-decoration: underline; }

QPushButton#darkButton {
    background-color: #C6F36B; color: #0D1411; font-weight: bold;
    border: none; border-radius: 10px; padding: 10px 18px;
}
QPushButton#darkButton:hover { background-color: #D5F98C; }
QPushButton#darkButton:disabled { background-color: #2B3C34; color: #6F8278; }

QPushButton#outlineButton {
    background-color: transparent; color: #E9EFEB;
    border: 1px solid #3A5045; border-radius: 10px; padding: 10px 16px;
}
QPushButton#outlineButton:hover { background-color: #1E2C26; border-color: #C6F36B; }
QPushButton#outlineButton:disabled { color: #5E7066; border-color: #2B3C34; }

QPushButton#dangerButton {
    background-color: transparent; color: #FF7B6E;
    border: 1px solid #6B3A35; border-radius: 10px; padding: 10px 16px;
}
QPushButton#dangerButton:hover { background-color: rgba(255, 123, 110, 12%); }

QPushButton#chipButton {
    background-color: #17221D; color: #93A79C; border: 1px solid #2B3C34;
    border-radius: 15px; padding: 7px 16px;
}
QPushButton#chipButton:hover { border-color: #C6F36B; color: #E9EFEB; }
QPushButton#chipButton:checked { background-color: rgba(198, 243, 107, 16%); border-color: #C6F36B; color: #C6F36B; font-weight: bold; }

/* ---------- главное окно: боковая панель ---------- */

QWidget#mainWindow { background-color: #0D1411; }

QFrame#sidebar {
    background-color: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #13211A, stop:1 #0A100D);
    border-right: 1px solid #1F2D26;
}

QLabel#sidebarLogoBox {
    background-color: #C6F36B; color: #0D1411; font-size: 22px; font-weight: bold; border-radius: 10px;
}
QLabel#sidebarLogo { color: #FFFFFF; font-size: 20px; font-weight: bold; background: transparent; }
QLabel#sidebarSubLogo { color: #7E968A; font-size: 12px; background: transparent; }
QLabel#sidebarSection { color: #6F8A7C; font-size: 11px; font-weight: bold; background: transparent; }

QListWidget#menu { background-color: transparent; border: none; outline: none; }
QListWidget#menu::item {
    color: #C5D3CB; padding: 12px 16px; border-radius: 10px; margin-bottom: 3px;
}
QListWidget#menu::item:hover { background-color: rgba(255, 255, 255, 6%); color: #FFFFFF; }
QListWidget#menu::item:selected {
    background-color: rgba(198, 243, 107, 15%); color: #C6F36B; font-weight: bold;
}

QPushButton#userButton {
    background-color: rgba(255, 255, 255, 5%); color: #FFFFFF;
    border: 1px solid #22332A; border-radius: 12px; padding: 10px 12px; text-align: left;
}
QPushButton#userButton:hover { background-color: rgba(255, 255, 255, 9%); border-color: #C6F36B; }

QPushButton#logoutButton {
    background-color: transparent; color: #C5D3CB; border: 1px solid #2B3C34; border-radius: 10px; padding: 10px;
}
QPushButton#logoutButton:hover { border-color: #FF7B6E; color: #FF7B6E; }

/* ---------- верхняя строка и заголовки страниц ---------- */

QFrame#topBar { background-color: #0F1814; border-bottom: 1px solid #1F2D26; }
QLabel#topBarText { color: #93A79C; font-size: 13px; background: transparent; }
QLabel#eyebrow { color: #C6F36B; font-size: 12px; font-weight: bold; background: transparent; }
QLabel#pageTitle { font-size: 30px; font-weight: bold; color: #F4F8F5; background: transparent; }
QLabel#pageSubtitle { color: #93A79C; font-size: 14px; background: transparent; }

/* ---------- панели и карточки ---------- */

QFrame#panel { background-color: #17221D; border: 1px solid #263830; border-radius: 16px; }
QFrame#panel QLabel { background: transparent; }
QLabel#panelTitle { font-size: 18px; font-weight: bold; color: #F4F8F5; background: transparent; }
QLabel#panelSubtitle { color: #93A79C; font-size: 13px; background: transparent; }

QFrame#statCard { background-color: #17221D; border: 1px solid #263830; border-radius: 16px; }
QFrame#statCardDark {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #28483A, stop:1 #17302A);
    border: 1px solid #35584A; border-radius: 16px;
}
QLabel#statTitle, QLabel#statNote, QLabel#statTitleDark, QLabel#statNoteDark, QLabel#statNumber, QLabel#statNumberDark { background: transparent; }
QLabel#statTitle { color: #93A79C; font-size: 13px; }
QLabel#statNumber { color: #F4F8F5; font-size: 32px; font-weight: bold; }
QLabel#statNote { color: #7E968A; font-size: 12px; }
QLabel#statTitleDark { color: #C5D9CD; font-size: 13px; }
QLabel#statNumberDark { color: #C6F36B; font-size: 32px; font-weight: bold; }
QLabel#statNoteDark { color: #A9C2B4; font-size: 12px; }

/* ---------- таблицы и вкладки ---------- */

QTableWidget {
    background-color: #131D18; alternate-background-color: #17221D;
    border: 1px solid #263830; border-radius: 12px; color: #E9EFEB; font-size: 14px;
    selection-background-color: rgba(198, 243, 107, 16%); selection-color: #FFFFFF; gridline-color: #22322A;
}
QTableWidget::item { padding: 8px; border-bottom: 1px solid #1F2D26; }
QTableWidget::item:selected { background-color: rgba(198, 243, 107, 16%); color: #FFFFFF; }
QTableWidget::item:hover { background-color: rgba(255, 255, 255, 4%); }
QHeaderView::section {
    background-color: #1A2721; color: #93A79C; font-size: 12px; font-weight: bold;
    border: none; border-bottom: 1px solid #2B3C34; padding: 10px 8px; text-align: left;
}
QTableCornerButton::section { background-color: #1A2721; border: none; }

QTabWidget::pane { background-color: #131D18; border: 1px solid #263830; border-radius: 12px; top: -1px; }
QTabBar::tab {
    background-color: transparent; color: #93A79C; border: none; padding: 11px 18px; margin-right: 4px;
}
QTabBar::tab:hover { color: #E9EFEB; }
QTabBar::tab:selected { color: #C6F36B; font-weight: bold; border-bottom: 2px solid #C6F36B; }

QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: #2E4238; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #3E5A4C; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 2px; }
QScrollBar::handle:horizontal { background: #2E4238; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QProgressBar { background-color: #0F1814; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; text-align: center; }
QProgressBar::chunk { background-color: #C6F36B; border-radius: 3px; }

/* ---------- экспертная оценка ---------- */
QLabel#expertInfo {
    background-color: rgba(198, 243, 107, 8%); color: #D4E4C5; border: 1px solid rgba(198, 243, 107, 25%);
    border-radius: 10px; padding: 12px; font-size: 13px;
}
QFrame#expertPanel { background-color: #17221D; border: 1px solid #263830; border-radius: 10px; }
QLabel#expertMuted { color: #93A79C; font-size: 12px; padding: 4px; background: transparent; }

QTableWidget#expertInputTable { background-color: #131D18; color: #E9EFEB; }

/* ---------- AI-анализ ---------- */
QFrame#aiHero {
    background-color: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1E3A2E, stop:0.6 #14271F, stop:1 #101B16);
    border: 1px solid #2F4A3D; border-radius: 20px;
}
QFrame#aiHero QLabel { background: transparent; }
QLabel#aiHeroTitle { font-size: 24px; font-weight: bold; color: #F4F8F5; }
QLabel#aiHeroStatus { font-size: 14px; font-weight: bold; color: #C6F36B; }
QLabel#aiHeroText { font-size: 14px; color: #C5D9CD; }
QLabel#aiScan { font-size: 12px; color: #C6F36B; background: transparent; }

QFrame#aiRisk { background-color: rgba(255, 123, 110, 9%); border: 1px solid rgba(255, 123, 110, 35%); border-left: 4px solid #FF7B6E; border-radius: 12px; }
QFrame#aiWarn { background-color: rgba(245, 190, 85, 8%); border: 1px solid rgba(245, 190, 85, 32%); border-left: 4px solid #F5BE55; border-radius: 12px; }
QFrame#aiInfo { background-color: rgba(147, 167, 156, 8%); border: 1px solid #2B3C34; border-left: 4px solid #7E968A; border-radius: 12px; }
QFrame#aiOk   { background-color: rgba(110, 219, 160, 8%); border: 1px solid rgba(110, 219, 160, 30%); border-left: 4px solid #6EDBA0; border-radius: 12px; }
QLabel#aiTag { font-size: 11px; font-weight: bold; color: #93A79C; background: transparent; }
QLabel#aiTitle { font-size: 14px; font-weight: bold; color: #F4F8F5; background: transparent; }
QLabel#aiText { font-size: 13px; color: #B8C8BF; background: transparent; }
QLabel#aiAction { font-size: 13px; color: #C6F36B; font-weight: bold; background: transparent; }

QLabel#aiBanner {
    background-color: rgba(198, 243, 107, 9%); color: #DCEFB5; border: 1px solid rgba(198, 243, 107, 28%);
    border-radius: 10px; padding: 10px 14px; font-size: 13px;
}
QLabel#aiBannerWarn {
    background-color: rgba(245, 190, 85, 10%); color: #F8DCA0; border: 1px solid rgba(245, 190, 85, 40%);
    border-radius: 10px; padding: 10px 14px; font-size: 13px;
}
QFrame#optionCard { background-color: #17221D; border: 1px solid #2B3C34; border-radius: 14px; }
QFrame#optionCard:hover { border-color: #C6F36B; }
QFrame#optionCard QLabel { background: transparent; }
"""


# Путь к картинке галочки подставляем в стиль (Qt требует прямые слэши).
import os as _os
_CHECK_ICON = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "assets", "check.png").replace("\\", "/")
APP_STYLE = APP_STYLE.replace("CHECK_ICON_PATH", _CHECK_ICON)
