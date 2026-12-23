import os
import shutil
import sqlite3
import sys
from datetime import datetime

APP_NAME = "HRDesk"
DB_FILE_NAME = "hrdesk.db"
BACKUP_KEEP = 14  # сколько ежедневных копий хранить

# Старое место базы - рядом с программой. Если папку с программой перенесли, заменили или
# распаковали заново, данные терялись. Теперь база лежит в папке данных пользователя.
_PROGRAM_DIR = os.path.dirname(os.path.abspath(__file__))
LEGACY_DB_PATH = os.path.join(_PROGRAM_DIR, DB_FILE_NAME)


def _user_data_dir():
    if sys.platform.startswith("win"):
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), APP_NAME)


def get_data_dir():
    """База лежит в папке данных пользователя (на Windows: %APPDATA%\\HRDesk), а не в папке проекта:
    так зарегистрированные пользователи не пропадают, сколько бы раз ни распаковывали новую версию.
    Другое место можно задать переменной окружения HRDESK_DATA_DIR."""
    custom = os.environ.get("HRDESK_DATA_DIR", "").strip()
    folder = os.path.abspath(os.path.expanduser(custom)) if custom else _user_data_dir()
    try:
        os.makedirs(folder, exist_ok=True)
        if not os.access(folder, os.W_OK):
            raise OSError("папка недоступна для записи")
    except OSError:
        folder = _PROGRAM_DIR
    return folder


DATA_DIR = get_data_dir()
DB_PATH = os.path.join(DATA_DIR, DB_FILE_NAME)


def migrate_legacy_db():
    """Один раз переносит базу из папки программы в папку данных (копия, оригинал не трогаем)."""
    if os.path.abspath(DB_PATH) == os.path.abspath(LEGACY_DB_PATH):
        return False
    if os.path.exists(DB_PATH) or not os.path.exists(LEGACY_DB_PATH):
        return False
    shutil.copy2(LEGACY_DB_PATH, DB_PATH)
    return True


def import_users_from_old_db():
    """Если рядом с программой лежит hrdesk.db (например, из свежего архива) с пользователями, которых нет
    в постоянной базе, добавляем их. Уже существующие пользователи не затрагиваются.
    Возвращает, сколько пользователей добавлено."""
    old_path = LEGACY_DB_PATH
    if not os.path.exists(old_path) or os.path.abspath(old_path) == os.path.abspath(DB_PATH):
        return 0
    added = 0
    try:
        old = sqlite3.connect("file:" + old_path.replace("\\", "/") + "?mode=ro", uri=True)
        old.row_factory = sqlite3.Row
        current = sqlite3.connect(DB_PATH, timeout=10)
        try:
            new_columns = [c[1] for c in current.execute("PRAGMA table_info(users)")]
            old_columns = [c[1] for c in old.execute("PRAGMA table_info(users)")]
            columns = [c for c in old_columns if c in new_columns and c != "id"]
            if "email" not in columns:
                return 0
            known = {row[0].lower() for row in current.execute("SELECT email FROM users")}
            for row in old.execute("SELECT * FROM users"):
                if (row["email"] or "").lower() in known:
                    continue
                current.execute("INSERT INTO users (" + ", ".join(columns) + ") VALUES (" +
                                ", ".join("?" * len(columns)) + ")", [row[c] for c in columns])
                added += 1
            current.commit()
        finally:
            old.close()
            current.close()
    except sqlite3.Error:
        return 0  # перенос пользователей не должен мешать запуску
    return added


def backup_database():
    """Ежедневная копия базы (по одной в день, хранятся последние BACKUP_KEEP). Возвращает путь или None."""
    if not os.path.exists(DB_PATH):
        return None
    folder = os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "backups")
    try:
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, "hrdesk_" + datetime.now().strftime("%Y-%m-%d") + ".db")
        if os.path.exists(target):
            return None
        source = sqlite3.connect(DB_PATH)
        copy = sqlite3.connect(target)
        try:
            source.backup(copy)  # безопасно даже если база сейчас открыта
        finally:
            copy.close()
            source.close()
        old = sorted(f for f in os.listdir(folder) if f.startswith("hrdesk_") and f.endswith(".db"))
        for name in old[:-BACKUP_KEEP]:
            os.remove(os.path.join(folder, name))
        return target
    except (OSError, sqlite3.Error):
        return None  # резервная копия не должна мешать запуску


def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        conn.execute("PRAGMA journal_mode = WAL")  # устойчиво к внезапному закрытию программы
        conn.execute("PRAGMA synchronous = NORMAL")
    except sqlite3.Error:
        pass  # например, сетевая папка - остаётся обычный режим
    return conn


def create_tables():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            reset_code TEXT,
            reset_expires TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS departments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            code TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS positions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            department_id INTEGER,
            schedule TEXT NOT NULL DEFAULT 'Пн-Пт, 09:00-18:00',
            vacation_days INTEGER NOT NULL DEFAULT 24,
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS employees (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT NOT NULL,
            last_name TEXT NOT NULL,
            email TEXT,
            phone TEXT,
            department_id INTEGER,
            position_id INTEGER,
            hire_date TEXT,
            salary INTEGER NOT NULL DEFAULT 0,
            vacation_days INTEGER NOT NULL DEFAULT 24,
            status TEXT NOT NULL DEFAULT 'Активен',
            FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL,
            FOREIGN KEY (position_id) REFERENCES positions(id) ON DELETE SET NULL
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS contracts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL,
            number TEXT NOT NULL,
            signed_date TEXT NOT NULL,
            term TEXT NOT NULL DEFAULT 'Бессрочный',
            status TEXT NOT NULL DEFAULT 'Действует',
            FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vacations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            employee_id INTEGER NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Ожидает',
            FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expert_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy TEXT NOT NULL,
            candidate TEXT NOT NULL,
            average_score REAL NOT NULL,
            place INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expert_sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            vacancy TEXT NOT NULL,
            expert1 TEXT NOT NULL,
            expert2 TEXT NOT NULL,
            expert3 TEXT NOT NULL,
            winner TEXT,
            recommendation TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS expert_scores (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id INTEGER NOT NULL,
            candidate TEXT NOT NULL,
            criterion TEXT NOT NULL,
            weight INTEGER NOT NULL,
            expert_name TEXT NOT NULL,
            score INTEGER NOT NULL CHECK(score BETWEEN 1 AND 10),
            FOREIGN KEY (session_id) REFERENCES expert_sessions(id) ON DELETE CASCADE
        )
    """)

    # безопасность входа: попытки, журнал входов, настройки программы (код приглашения и т.д.)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS login_attempts (
            email TEXT PRIMARY KEY,
            failed INTEGER NOT NULL DEFAULT 0,
            locked_until TEXT
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS login_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            email TEXT NOT NULL,
            success INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
    """)

    # файлы к трудовым договорам (скан PDF, Word, фото) - хранятся прямо в базе, поэтому
    # сохраняются вместе с ней и уходят в пакетах обмена данными
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS contract_files (
            contract_id INTEGER PRIMARY KEY,
            file_name TEXT NOT NULL,
            file_data BLOB NOT NULL,
            size INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (contract_id) REFERENCES contracts(id) ON DELETE CASCADE
        )
    """)

    # история переписки с AI-помощником (по пользователям; сохраняется между запусками)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_chat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 0,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # список чатов AI-помощника (история, как в ChatGPT)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_chats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL DEFAULT 0,
            title TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )
    """)

    # кэш государственных праздников из внешнего API (работает и без интернета)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS public_holidays (
            date TEXT NOT NULL,
            country TEXT NOT NULL,
            name TEXT NOT NULL,
            local_name TEXT,
            PRIMARY KEY (date, country)
        )
    """)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS holidays_sync (
            country TEXT NOT NULL,
            year INTEGER NOT NULL,
            synced_at TEXT NOT NULL,
            PRIMARY KEY (country, year)
        )
    """)

    # Обновляем старую базу, если она была создана предыдущей версией проекта.
    migrations = {
        "ai_chat": [("chat_id", "INTEGER")],
        "users": [
            ("role", "TEXT NOT NULL DEFAULT 'hr'"), ("phone", "TEXT"),
            ("consent_processing", "INTEGER NOT NULL DEFAULT 0"),  # согласие на обработку персональных данных
            ("consent_sharing", "INTEGER NOT NULL DEFAULT 0"),     # согласие делиться данными с другими HR
            ("consent_ai", "INTEGER NOT NULL DEFAULT 0"),          # согласие на отправку обезличенной сводки во внешний AI
            ("consent_at", "TEXT"),
            ("reset_failed", "INTEGER NOT NULL DEFAULT 0"),        # неверные вводы кода восстановления
        ],
        "expert_sessions": [("winner", "TEXT"), ("recommendation", "TEXT")],
        "departments": [("code", "TEXT")],
        "positions": [
            ("department_id", "INTEGER"),
            ("schedule", "TEXT NOT NULL DEFAULT 'Пн-Пт, 09:00-18:00'"),
            ("vacation_days", "INTEGER NOT NULL DEFAULT 24"),
        ],
        "employees": [
            ("hire_date", "TEXT"),
            ("salary", "INTEGER NOT NULL DEFAULT 0"),
            ("vacation_days", "INTEGER NOT NULL DEFAULT 24"),
            ("status", "TEXT NOT NULL DEFAULT 'Активен'"),
        ],
    }
    for table_name in migrations:
        existing = []
        for column in cursor.execute("PRAGMA table_info(" + table_name + ")").fetchall():
            existing.append(column[1])
        for column_name, column_type in migrations[table_name]:
            if column_name not in existing:
                cursor.execute("ALTER TABLE " + table_name + " ADD COLUMN " + column_name + " " + column_type)

    conn.commit()
    conn.close()


class DatabaseError(Exception):
    """Понятная ошибка базы данных, которую можно показать пользователю в окне."""


def run_select(sql, params=()):
    # возвращает список строк (SELECT)
    conn = get_connection()
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error as error:
        raise DatabaseError("Не удалось прочитать данные из базы: " + str(error)) from error
    finally:
        conn.close()
    return rows


def run_change(sql, params=()):
    # INSERT, UPDATE, DELETE; возвращает id последней добавленной записи
    conn = get_connection()
    try:
        cursor = conn.execute(sql, params)
        conn.commit()
        last_id = cursor.lastrowid
    except sqlite3.Error as error:
        conn.rollback()
        raise DatabaseError("Не удалось сохранить данные в базе: " + str(error)) from error
    finally:
        conn.close()
    return last_id