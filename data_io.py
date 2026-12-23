"""Импорт (CSV / Excel) и обмен данными между HR (пакеты JSON)."""
import csv
import json
import os
from datetime import datetime

from database import get_connection, run_select, run_change
import contract_files
from vacation_logic import parse_date

PACKAGE_FORMAT = "hrdesk-package"
PACKAGE_VERSION = 1
PACKAGE_EXTENSION = ".hrdesk"

# человеческие заголовки колонок -> имена полей (поддерживаем русские и английские)
FIELD_ALIASES = {
    "employees": {
        "first_name": ["имя", "first_name", "first name", "firstname"],
        "last_name": ["фамилия", "last_name", "last name", "lastname"],
        "email": ["email", "почта", "e-mail", "эл. почта"],
        "phone": ["телефон", "phone"],
        "department": ["отдел", "department", "подразделение"],
        "position": ["должность", "position"],
        "hire_date": ["дата приёма", "дата приема", "hire_date", "hire date"],
        "salary": ["зарплата", "salary", "оклад"],
        "vacation_days": ["дни отпуска", "отпуск", "vacation_days", "vacation days"],
        "status": ["статус", "status"],
    },
    "contracts": {
        "employee": ["сотрудник", "employee", "фио"],
        "email": ["email", "почта"],
        "number": ["номер", "номер договора", "number"],
        "signed_date": ["дата подписания", "signed_date", "дата"],
        "term": ["срок", "term"],
        "status": ["статус", "status"],
    },
    "vacations": {
        "employee": ["сотрудник", "employee", "фио"],
        "email": ["email", "почта"],
        "start_date": ["начало", "дата начала", "start_date", "start"],
        "end_date": ["окончание", "дата окончания", "end_date", "end"],
        "status": ["статус", "status"],
    },
}

KIND_TITLES = {"employees": "Сотрудники", "contracts": "Договоры", "vacations": "Отпуска"}


# ---------------------------------------------------------------- чтение файлов
def read_table_file(path):
    """Читает .csv / .xlsx и возвращает (заголовки, список списков)."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm"):
        try:
            from openpyxl import load_workbook
        except ImportError:
            raise ValueError("Для импорта Excel установите openpyxl: pip install openpyxl")
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        rows = []
        for row in ws.iter_rows(values_only=True):
            rows.append(["" if cell is None else cell for cell in row])
        wb.close()
    elif ext in (".csv", ".txt"):
        with open(path, "rb") as f:
            raw = f.read()
        for encoding in ("utf-8-sig", "cp1251"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                text = None
        if text is None:
            raise ValueError("Не удалось определить кодировку файла")
        try:
            dialect = csv.Sniffer().sniff(text[:2000], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(text.splitlines(), dialect))
    else:
        raise ValueError("Поддерживаются файлы .csv и .xlsx")
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise ValueError("Файл пустой")
    return [str(c).strip() for c in rows[0]], rows[1:]


def _map_columns(kind, headers):
    mapping = {}
    lowered = [h.lower().strip() for h in headers]
    for field, names in FIELD_ALIASES[kind].items():
        for index, header in enumerate(lowered):
            if header in names:
                mapping[field] = index
                break
    return mapping


def _cell(row, mapping, field):
    index = mapping.get(field)
    if index is None or index >= len(row):
        return ""
    value = row[index]
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def normalize_date(text):
    """Приводит 13.01.2025 / 2025-01-13 к ГГГГ-ММ-ДД. Пустая строка, если не удалось."""
    text = str(text).strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return ""


# ---------------------------------------------------------------- поиск / создание справочников
def _get_or_create_department(conn, name):
    name = (name or "").strip()
    if not name:
        return None
    row = conn.execute("SELECT id FROM departments WHERE lower(name) = lower(?)", (name,)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO departments (name) VALUES (?)", (name,)).lastrowid


def _get_or_create_position(conn, title, department_id):
    title = (title or "").strip()
    if not title:
        return None
    row = conn.execute("SELECT id FROM positions WHERE lower(title) = lower(?)", (title,)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO positions (title, department_id) VALUES (?, ?)", (title, department_id)).lastrowid


def _find_employee(conn, email, full_name):
    email = (email or "").strip().lower()
    if email:
        row = conn.execute("SELECT id FROM employees WHERE lower(email) = ?", (email,)).fetchone()
        if row:
            return row["id"]
    parts = (full_name or "").split()
    if len(parts) >= 2:
        for a, b in ((parts[0], parts[1]), (parts[1], parts[0])):
            row = conn.execute(
                "SELECT id FROM employees WHERE lower(last_name) = lower(?) AND lower(first_name) = lower(?)", (a, b)
            ).fetchone()
            if row:
                return row["id"]
    return None


# ---------------------------------------------------------------- импорт записей
def _import_employee(conn, rec, stats):
    first = rec.get("first_name", "").strip()
    last = rec.get("last_name", "").strip()
    if not first or not last:
        stats["errors"].append("Сотрудник без имени или фамилии пропущен")
        return
    if _find_employee(conn, rec.get("email", ""), last + " " + first) is not None:
        stats["skipped"] += 1
        return
    hire = normalize_date(rec.get("hire_date", ""))
    if rec.get("hire_date") and not hire:
        stats["errors"].append(last + " " + first + ": неверная дата приёма «" + str(rec.get("hire_date")) + "»")
        return
    try:
        salary = int(float(str(rec.get("salary") or 0).replace(" ", "").replace(",", ".") or 0))
        vac = int(float(str(rec.get("vacation_days") or 24).replace(",", ".")))
    except ValueError:
        stats["errors"].append(last + " " + first + ": неверное число в зарплате или днях отпуска")
        return
    department_id = _get_or_create_department(conn, rec.get("department"))
    position_id = _get_or_create_position(conn, rec.get("position"), department_id)
    status = rec.get("status") or "Активен"
    if status not in ("Активен", "Неактивен"):
        status = "Активен"
    conn.execute(
        """INSERT INTO employees (first_name, last_name, email, phone, department_id, position_id,
           hire_date, salary, vacation_days, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (first, last, rec.get("email", ""), rec.get("phone", ""), department_id, position_id,
         hire or None, salary, vac, status),
    )
    stats["added"] += 1


def _import_contract(conn, rec, stats):
    emp_id = _find_employee(conn, rec.get("email", ""), rec.get("employee", ""))
    number = str(rec.get("number", "")).strip()
    if emp_id is None:
        stats["errors"].append("Договор " + (number or "?") + ": сотрудник «" + str(rec.get("employee") or rec.get("email")) + "» не найден")
        return
    if not number:
        stats["errors"].append("Договор без номера пропущен")
        return
    existing = conn.execute("SELECT id FROM contracts WHERE number = ?", (number,)).fetchone()
    if existing:
        # договор уже есть; если у нас к нему нет файла, а в пакете он приложен - добавляем только файл
        if rec.get("file_b64") and not conn.execute("SELECT 1 FROM contract_files WHERE contract_id = ?", (existing[0],)).fetchone():
            _store_package_file(conn, existing[0], number, rec, stats)
        stats["skipped"] += 1
        return
    signed = normalize_date(rec.get("signed_date", ""))
    if not signed:
        stats["errors"].append("Договор " + number + ": неверная дата подписания")
        return
    status = rec.get("status") or "Действует"
    if status not in ("Действует", "Истёк", "Ожидает подписания"):
        status = "Действует"
    cursor = conn.execute(
        "INSERT INTO contracts (employee_id, number, signed_date, term, status) VALUES (?, ?, ?, ?, ?)",
        (emp_id, number, signed, rec.get("term") or "Бессрочный", status),
    )
    stats["added"] += 1
    if rec.get("file_b64"):
        _store_package_file(conn, cursor.lastrowid, number, rec, stats)


def _store_package_file(conn, contract_id, number, rec, stats):
    try:
        contract_files.store(conn, contract_id, rec.get("file_name"), contract_files.from_b64(rec["file_b64"]))
        stats["files"] = stats.get("files", 0) + 1
    except contract_files.ContractFileError as error:
        stats["errors"].append("Файл договора " + number + ": " + str(error))


def _import_vacation(conn, rec, stats):
    emp_id = _find_employee(conn, rec.get("email", ""), rec.get("employee", ""))
    if emp_id is None:
        stats["errors"].append("Отпуск: сотрудник «" + str(rec.get("employee") or rec.get("email")) + "» не найден")
        return
    start = normalize_date(rec.get("start_date", ""))
    end = normalize_date(rec.get("end_date", ""))
    if not start or not end or parse_date(end) < parse_date(start):
        stats["errors"].append("Отпуск «" + str(rec.get("employee")) + "»: неверные даты")
        return
    if conn.execute("SELECT 1 FROM vacations WHERE employee_id = ? AND start_date = ? AND end_date = ?",
                    (emp_id, start, end)).fetchone():
        stats["skipped"] += 1
        return
    status = rec.get("status") or "Ожидает"
    if status not in ("Ожидает", "Одобрена", "Отклонена"):
        status = "Ожидает"
    conn.execute("INSERT INTO vacations (employee_id, start_date, end_date, status) VALUES (?, ?, ?, ?)",
                 (emp_id, start, end, status))
    stats["added"] += 1


_IMPORTERS = {"employees": _import_employee, "contracts": _import_contract, "vacations": _import_vacation}


def import_records(kind, records):
    """records - список словарей с ключами из FIELD_ALIASES[kind]. Всё в одной транзакции."""
    stats = {"added": 0, "skipped": 0, "errors": []}
    conn = get_connection()
    try:
        for rec in records:
            _IMPORTERS[kind](conn, rec, stats)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return stats


def import_file(kind, path):
    headers, rows = read_table_file(path)
    mapping = _map_columns(kind, headers)
    required = {"employees": ["first_name", "last_name"], "contracts": ["number", "signed_date"],
                "vacations": ["start_date", "end_date"]}[kind]
    missing = [f for f in required if f not in mapping]
    if missing:
        raise ValueError("В файле не найдены колонки: " + ", ".join(FIELD_ALIASES[kind][f][0] for f in missing)
                         + ".\nНайденные заголовки: " + ", ".join(headers))
    records = []
    for row in rows:
        records.append({field: _cell(row, mapping, field) for field in FIELD_ALIASES[kind]})
    return import_records(kind, records)


def save_template(kind, path):
    headers = [names[0].capitalize() if names[0] != "email" else "Email" for names in FIELD_ALIASES[kind].values()]
    examples = {
        "employees": ["Иван", "Петров", "ivan@mail.kz", "+7 700 000 00 00", "Продажи", "Менеджер по продажам",
                      "2026-01-15", "300000", "24", "Активен"],
        "contracts": ["Петров Иван", "ivan@mail.kz", "HR-2026-050", "2026-01-15", "Бессрочный", "Действует"],
        "vacations": ["Петров Иван", "ivan@mail.kz", "2026-12-01", "2026-12-10", "Ожидает"],
    }
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(headers)
        writer.writerow(examples[kind])


# ---------------------------------------------------------------- экспорт в CSV
def export_csv(path, headers, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(headers)
        for row in rows:
            writer.writerow(["" if v is None else v for v in row])


# ---------------------------------------------------------------- пакеты для обмена между HR
def build_package(kinds, sender_name, sender_email):
    """Собирает данные в словарь. Связи хранятся по email/ФИО, а не по id, чтобы пакет работал в чужой базе."""
    package = {
        "format": PACKAGE_FORMAT,
        "version": PACKAGE_VERSION,
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "sender": {"name": sender_name, "email": sender_email},
        "data": {},
    }
    if "employees" in kinds:
        package["data"]["employees"] = [
            {"first_name": r["first_name"], "last_name": r["last_name"], "email": r["email"] or "",
             "phone": r["phone"] or "", "department": r["dep"] or "", "position": r["pos"] or "",
             "hire_date": r["hire_date"] or "", "salary": r["salary"], "vacation_days": r["vacation_days"],
             "status": r["status"]}
            for r in run_select("""SELECT e.*, d.name AS dep, p.title AS pos FROM employees e
                LEFT JOIN departments d ON d.id = e.department_id
                LEFT JOIN positions p ON p.id = e.position_id ORDER BY e.id""")
        ]
    if "contracts" in kinds:
        package["data"]["contracts"] = [
            _contract_record(r)
            for r in run_select("""SELECT c.*, e.first_name, e.last_name, e.email, f.file_name, f.file_data
                FROM contracts c JOIN employees e ON e.id = c.employee_id
                LEFT JOIN contract_files f ON f.contract_id = c.id ORDER BY c.id""")
        ]
    if "vacations" in kinds:
        package["data"]["vacations"] = [
            {"employee": r["last_name"] + " " + r["first_name"], "email": r["email"] or "",
             "start_date": r["start_date"], "end_date": r["end_date"], "status": r["status"]}
            for r in run_select("""SELECT v.*, e.first_name, e.last_name, e.email FROM vacations v
                JOIN employees e ON e.id = v.employee_id ORDER BY v.id""")
        ]
    return package


def _contract_record(r):
    record = {"employee": r["last_name"] + " " + r["first_name"], "email": r["email"] or "", "number": r["number"],
              "signed_date": r["signed_date"], "term": r["term"], "status": r["status"]}
    if r["file_name"]:  # скан договора едет вместе с записью (в виде base64)
        record["file_name"] = r["file_name"]
        record["file_b64"] = contract_files.to_b64(bytes(r["file_data"]))
    return record


def package_to_text(package):
    return json.dumps(package, ensure_ascii=False, indent=2)


def package_summary(package):
    parts = []
    for kind in ("employees", "contracts", "vacations"):
        if kind in package.get("data", {}):
            parts.append(KIND_TITLES[kind] + ": " + str(len(package["data"][kind])))
            if kind == "contracts":
                files = sum(1 for c in package["data"][kind] if c.get("file_b64"))
                if files:
                    parts[-1] += " (файлов: " + str(files) + ")"
    return ", ".join(parts) if parts else "пусто"


def parse_package(text):
    try:
        package = json.loads(text)
    except (ValueError, TypeError):
        raise ValueError("Файл повреждён или не является пакетом HRDesk")
    if not isinstance(package, dict) or package.get("format") != PACKAGE_FORMAT:
        raise ValueError("Это не пакет данных HRDesk")
    if not isinstance(package.get("data"), dict):
        raise ValueError("В пакете нет данных")
    return package


def apply_package(package):
    """Загружает пакет в базу. Порядок важен: сначала сотрудники, потом договоры и отпуска."""
    total = {"added": 0, "skipped": 0, "errors": []}
    for kind in ("employees", "contracts", "vacations"):
        records = package["data"].get(kind)
        if not records:
            continue
        stats = import_records(kind, records)
        total["added"] += stats["added"]
        total["skipped"] += stats["skipped"]
        total["errors"].extend(stats["errors"])
        total["files"] = total.get("files", 0) + stats.get("files", 0)
    return total


def stats_text(stats):
    text = "Добавлено: " + str(stats["added"]) + "\nПропущено (уже есть): " + str(stats["skipped"])
    if stats.get("files"):
        text += "\nФайлов договоров загружено: " + str(stats["files"])
    if stats["errors"]:
        text += "\nОшибок: " + str(len(stats["errors"])) + "\n\n" + "\n".join(stats["errors"][:10])
        if len(stats["errors"]) > 10:
            text += "\n… и ещё " + str(len(stats["errors"]) - 10)
    return text


# ---------------------------------------------------------------- внутренняя почта между HR-аккаунтами
def create_exchange_table():
    run_change("""CREATE TABLE IF NOT EXISTS exchange_messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        sender_id INTEGER NOT NULL,
        recipient_id INTEGER NOT NULL,
        subject TEXT NOT NULL,
        summary TEXT,
        payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Новое',
        created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
        FOREIGN KEY (sender_id) REFERENCES users(id) ON DELETE CASCADE,
        FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE
    )""")


def send_to_hr(sender_id, recipient_id, subject, package):
    create_exchange_table()
    return run_change(
        "INSERT INTO exchange_messages (sender_id, recipient_id, subject, summary, payload) VALUES (?, ?, ?, ?, ?)",
        (sender_id, recipient_id, subject, package_summary(package), package_to_text(package)),
    )


def inbox(user_id):
    create_exchange_table()
    return run_select("""SELECT m.id, m.subject, m.summary, m.status, m.created_at, u.name AS sender_name, u.email AS sender_email
        FROM exchange_messages m JOIN users u ON u.id = m.sender_id
        WHERE m.recipient_id = ? ORDER BY m.id DESC""", (user_id,))


def outbox(user_id):
    create_exchange_table()
    return run_select("""SELECT m.id, m.subject, m.summary, m.status, m.created_at, u.name AS recipient_name, u.email AS recipient_email
        FROM exchange_messages m JOIN users u ON u.id = m.recipient_id
        WHERE m.sender_id = ? ORDER BY m.id DESC""", (user_id,))


def unread_count(user_id):
    create_exchange_table()
    return run_select("SELECT COUNT(*) FROM exchange_messages WHERE recipient_id = ? AND status = 'Новое'", (user_id,))[0][0]


def accept_message(message_id, user_id):
    rows = run_select("SELECT * FROM exchange_messages WHERE id = ? AND recipient_id = ?", (message_id, user_id))
    if not rows:
        raise ValueError("Сообщение не найдено")
    if rows[0]["status"] != "Новое":
        raise ValueError("Это сообщение уже обработано")
    stats = apply_package(parse_package(rows[0]["payload"]))
    run_change("UPDATE exchange_messages SET status = 'Принято' WHERE id = ?", (message_id,))
    return stats


def reject_message(message_id, user_id):
    run_change("UPDATE exchange_messages SET status = 'Отклонено' WHERE id = ? AND recipient_id = ? AND status = 'Новое'",
               (message_id, user_id))
