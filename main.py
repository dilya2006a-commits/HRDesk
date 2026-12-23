import os
import sys
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from certs import setup_certificates
setup_certificates()   # до любых запросов в интернет

from database import create_tables, migrate_legacy_db, backup_database, import_users_from_old_db
from holidays_api import sync_in_background
from data_io import create_exchange_table
from auth import ensure_auth_data
from seed_data import seed_demo_data
from animations import fade_in_window
from style import APP_STYLE, apply_dark_palette
from login_window import LoginWindow
from main_window import MainWindow
from onboarding import OnboardingWindow


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "logo.png")))
    apply_dark_palette(app)
    app.setStyleSheet(APP_STYLE)

    migrate_legacy_db()   # переносим старую базу из папки программы
    create_tables()
    import_users_from_old_db()  # пользователи из прежней базы (AppData) не теряются
    backup_database()     # ежедневная копия в папке backups
    create_exchange_table()
    ensure_auth_data()
    seed_demo_data()
    sync_in_background()  # праздники РК из бесплатного API, без блокировки окна

    windows = {}

    def show_onboarding():
        windows["onboarding"] = OnboardingWindow()
        windows["onboarding"].finished.connect(finish_onboarding)
        windows["onboarding"].show()
        fade_in_window(windows["onboarding"])

    def finish_onboarding():
        # сначала открываем окно входа, потом закрываем знакомство - приложение не завершится между ними
        show_login()
        windows.pop("onboarding").close()

    def show_login():
        windows["login"] = LoginWindow()
        windows["login"].login_success.connect(open_main_window)
        windows["login"].show()

    def open_main_window(user_id):
        windows["main"] = MainWindow(user_id)
        windows["main"].logout_requested.connect(logout)
        windows["main"].show()
        fade_in_window(windows["main"])
        windows["login"].close()

    def logout():
        show_login()
        windows["main"].close()

    show_onboarding()  # знакомство показывается при каждом запуске
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
