"""Расширенные демо-данные: ещё ~55 сотрудников с договорами и отпусками.

Добавляются один раз (флаг в app_settings), только если в базе мало сотрудников.
Даты отпусков считаются от сегодняшнего дня, поэтому на странице отпусков и в AI-анализе всегда есть
и прошедшие, и текущие, и будущие отпуска.
"""
import random
from datetime import date, timedelta

from auth import get_setting, set_setting
from database import get_connection

FLAG = "demo_staff_v1"
TARGET_MIN_EMPLOYEES = 30

DEPARTMENTS = [
    ("Логистика", "LOG"), ("Юридический отдел", "LAW"),
    ("Служба поддержки", "SUP"), ("Административный отдел", "ADM"),
]

# (должность, отдел, базовая зарплата)
POSITIONS = [
    ("Руководитель отдела продаж", "Продажи", 620000),
    ("Менеджер по продажам", "Продажи", 350000),
    ("Руководитель ИТ", "Информационные технологии", 900000),
    ("Разработчик", "Информационные технологии", 480000),
    ("QA-инженер", "Информационные технологии", 380000),
    ("Системный администратор", "Информационные технологии", 330000),
    ("SMM-специалист", "Маркетинг", 270000),
    ("Дизайнер", "Маркетинг", 320000),
    ("Маркетолог", "Маркетинг", 300000),
    ("Финансовый аналитик", "Финансы", 420000),
    ("Бухгалтер", "Финансы", 390000),
    ("Рекрутер", "Управление персоналом", 280000),
    ("Логист", "Логистика", 310000),
    ("Специалист по закупкам", "Логистика", 330000),
    ("Юрист", "Юридический отдел", 450000),
    ("Оператор поддержки", "Служба поддержки", 230000),
    ("Старший оператор", "Служба поддержки", 290000),
    ("Офис-менеджер", "Административный отдел", 240000),
]

# сколько сотрудников в каком отделе (по должностям)
HEADCOUNT = {
    "Руководитель отдела продаж": 1, "Менеджер по продажам": 6,
    "Руководитель ИТ": 1, "Разработчик": 6, "QA-инженер": 3, "Системный администратор": 2,
    "SMM-специалист": 2, "Дизайнер": 2, "Маркетолог": 2,
    "Финансовый аналитик": 2, "Бухгалтер": 3, "Рекрутер": 2,
    "Логист": 4, "Специалист по закупкам": 2, "Юрист": 2,
    "Оператор поддержки": 6, "Старший оператор": 2, "Офис-менеджер": 2,
}

MALE = ["Тимур", "Нурсултан", "Азамат", "Аскар", "Булат", "Ерлан", "Руслан", "Бауыржан", "Максат", "Алибек",
        "Дидар", "Санжар", "Олжас", "Рустам", "Кайрат", "Серик", "Дамир", "Ильяс", "Артём", "Андрей",
        "Сергей", "Виктор", "Павел", "Игорь", "Антон", "Денис", "Марат", "Талгат"]
FEMALE = ["Айжан", "Асель", "Диана", "Жанар", "Камила", "Лаура", "Малика", "Назгуль", "Салтанат", "Сабина",
          "Томирис", "Гульнара", "Динара", "Эльвира", "Ирина", "Ольга", "Наталья", "Анастасия", "Мария",
          "Екатерина", "Юлия", "Алия", "Зарина", "Аружан", "Дана", "Инна", "Меруерт", "Карина"]
SURNAMES = ["Абдрахманов", "Жумабаев", "Мухамедов", "Сатыбалдин", "Турсунов", "Ибрагимов", "Валиев", "Смагулов",
            "Ержанов", "Оспанов", "Байжанов", "Темирханов", "Алиев", "Каримов", "Нургалиев", "Рахимов",
            "Искаков", "Сулейменов", "Баймуратов", "Иванов", "Петров", "Смирнов", "Кузнецов", "Попов",
            "Соколов", "Морозов", "Волков", "Захаров", "Орлов", "Тулегенов", "Касенов", "Мусин"]

TRANSLIT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюя", [
    "a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u",
    "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"]))


def translit(text):
    return "".join(TRANSLIT.get(ch, ch) for ch in text.lower())


def female_surname(surname):
    if surname.endswith(("ов", "ев", "ин")):
        return surname + "а"
    return surname


def round5(value):
    return int(round(value / 5000.0) * 5000)


def seed_more_staff():
    if get_setting(FLAG):
        return
    conn = get_connection()
    try:
        total = conn.execute("SELECT COUNT(*) FROM employees").fetchone()[0]
        if total >= TARGET_MIN_EMPLOYEES:
            set_setting(FLAG, "1")
            return
        _add_staff(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    set_setting(FLAG, "1")


def _add_staff(conn):
    rng = random.Random(2026)
    today = date.today()

    # --- отделы и должности
    for name, code in DEPARTMENTS:
        conn.execute("INSERT OR IGNORE INTO departments (name, code) VALUES (?, ?)", (name, code))
    department_id = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM departments")}
    position_id = {}
    for title, dep, _ in POSITIONS:
        row = conn.execute("SELECT id FROM positions WHERE title = ?", (title,)).fetchone()
        if row:
            position_id[title] = row["id"]
        else:
            position_id[title] = conn.execute(
                "INSERT INTO positions (title, department_id, schedule, vacation_days) VALUES (?, ?, ?, ?)",
                (title, department_id[dep], "Пн-Пт, 09:00-18:00", 24)).lastrowid

    used_names = {(r["first_name"], r["last_name"]) for r in conn.execute("SELECT first_name, last_name FROM employees")}
    used_emails = {r["email"] for r in conn.execute("SELECT email FROM employees")}
    next_contract = conn.execute("SELECT COUNT(*) FROM contracts").fetchone()[0] + 1

    people = []   # (id, department_name, hire_date)
    slots = []
    for title, dep, base in POSITIONS:
        for _ in range(HEADCOUNT[title]):
            slots.append((title, dep, base))
    rng.shuffle(slots)

    for index, (title, dep, base) in enumerate(slots):
        female = rng.random() < 0.5
        for _ in range(100):
            first = rng.choice(FEMALE if female else MALE)
            last = rng.choice(SURNAMES)
            last = female_surname(last) if female else last
            if (first, last) not in used_names:
                break
        used_names.add((first, last))
        email = translit(first) + "." + translit(last) + "@hrdesk.kz"
        while email in used_emails:
            email = email.replace("@", str(rng.randint(2, 9)) + "@")
        used_emails.add(email)
        phone = "+7 7%02d %03d %02d %02d" % (rng.randint(0, 9) * 10 + rng.randint(0, 9), rng.randint(100, 999),
                                             rng.randint(10, 99), rng.randint(10, 99))

        # приём: большинство - давно, несколько новичков
        if index % 9 == 0:
            hire = today - timedelta(days=rng.randint(20, 150))
        else:
            hire = date(2019, 3, 1) + timedelta(days=rng.randint(0, (today - date(2019, 3, 1)).days - 200))
        salary = round5(base * rng.uniform(0.9, 1.15))
        if index == 7:
            salary = round5(base * 0.62)      # заметно ниже коллег по должности
        if index == 21:
            salary = round5(base * 1.6)       # заметно выше коллег
        status = "Неактивен" if index in (13, 38, 50) else "Активен"
        if index in (17, 44):
            phone = ""                        # неполные контакты для проверки качества данных

        employee_id = conn.execute(
            """INSERT INTO employees (first_name, last_name, email, phone, department_id, position_id,
               hire_date, salary, vacation_days, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (first, last, email, phone, department_id[dep], position_id[title], hire.isoformat(), salary, 24, status),
        ).lastrowid
        people.append((employee_id, dep, hire, status, index))

        # --- договор
        if index in (30, 46):
            continue                           # сотрудники без договора
        contract_status, term, signed = "Действует", "Бессрочный", hire
        if index in (5, 25, 40):
            contract_status = "Ожидает подписания"
        elif index == 33:
            contract_status, term = "Истёк", "1 год"
            signed = hire
        elif index in (11, 29, 36):
            term = "1 год"
        elif index == 3:
            signed = hire + timedelta(days=20)  # договор подписан позже приёма
        conn.execute("INSERT INTO contracts (employee_id, number, signed_date, term, status) VALUES (?, ?, ?, ?, ?)",
                     (employee_id, "HR-2026-" + str(next_contract).zfill(3), signed.isoformat(), term, contract_status))
        next_contract += 1

    # --- отпуска
    def add_vacation(emp_id, start, days, status):
        conn.execute("INSERT INTO vacations (employee_id, start_date, end_date, status) VALUES (?, ?, ?, ?)",
                     (emp_id, start.isoformat(), (start + timedelta(days=days - 1)).isoformat(), status))

    active = [p for p in people if p[3] == "Активен" and (today - p[2]).days > 200]
    rng.shuffle(active)
    # прошедшие летние отпуска
    for emp_id, dep, hire, status, index in active[:16]:
        add_vacation(emp_id, today - timedelta(days=rng.randint(100, 170)), rng.choice([10, 14, 14, 21]), "Одобрена")
    # сейчас в отпуске
    for emp_id, dep, hire, status, index in active[16:19]:
        add_vacation(emp_id, today - timedelta(days=4), 14, "Одобрена")
    # одобренные на будущее (две из одного отдела пересекаются)
    future = active[19:26]
    for n, (emp_id, dep, hire, status, index) in enumerate(future):
        add_vacation(emp_id, today + timedelta(days=22 + n * 6), 14, "Одобрена")
    same_dep = [p for p in active[26:] if p[1] == future[0][1]]
    if same_dep:
        add_vacation(same_dep[0][0], today + timedelta(days=24), 10, "Одобрена")
    # ожидают решения
    for n, (emp_id, dep, hire, status, index) in enumerate(active[26:32]):
        add_vacation(emp_id, today + timedelta(days=9 + n * 12), 12, "Ожидает")
    # заявка без решения, начало уже прошло
    add_vacation(active[32][0], today - timedelta(days=6), 7, "Ожидает")
    # отклонённая
    add_vacation(active[33][0], today + timedelta(days=40), 10, "Отклонена")
    # одобрено больше положенного (24 дня)
    add_vacation(active[34][0], today - timedelta(days=90), 14, "Одобрена")
    add_vacation(active[34][0], today - timedelta(days=40), 14, "Одобрена")
