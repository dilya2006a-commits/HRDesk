from database import run_select, run_change
from demo_staff import seed_more_staff


def seed_demo_data():
    count = run_select("SELECT COUNT(*) AS total FROM employees")[0]["total"]
    if count > 0:
        seed_more_staff()
        return

    departments = [
        ("Управление персоналом", "HR"),
        ("Продажи", "SAL"),
        ("Информационные технологии", "IT"),
        ("Маркетинг", "MKT"),
        ("Финансы", "FIN"),
    ]
    for item in departments:
        run_change("INSERT OR IGNORE INTO departments (name, code) VALUES (?, ?)", item)

    positions = [
        ("HR-менеджер", 1), ("Рекрутер", 1),
        ("Менеджер по продажам", 2), ("Разработчик", 3),
        ("Маркетолог", 4), ("Бухгалтер", 5),
    ]
    for title, department_id in positions:
        run_change("INSERT INTO positions (title, department_id, schedule, vacation_days) VALUES (?, ?, ?, ?)",
                   (title, department_id, "Пн-Пт, 09:00-18:00", 24))

    employees = [
        ("Алина", "Садыкова", "alina.sadykova@hrdesk.kz", "+7 701 111 11 11", 1, 1, "2024-02-12", 320000, 24, "Активен"),
        ("Данияр", "Ахметов", "daniyar.akhmetov@hrdesk.kz", "+7 702 222 22 22", 2, 3, "2023-08-01", 350000, 24, "Активен"),
        ("Мадина", "Омарова", "madina.omarova@hrdesk.kz", "+7 707 333 33 33", 3, 4, "2025-01-15", 480000, 24, "Активен"),
        ("Арман", "Беков", "arman.bekov@hrdesk.kz", "+7 705 444 44 44", 4, 5, "2024-06-10", 300000, 24, "Активен"),
        ("Айгерим", "Нурланова", "aigerim.nurlanova@hrdesk.kz", "+7 777 555 55 55", 5, 6, "2022-11-21", 390000, 24, "Активен"),
        ("Ержан", "Касымов", "erzhan.kassymov@hrdesk.kz", "+7 747 666 66 66", 1, 2, "2025-03-03", 280000, 24, "Активен"),
    ]
    for employee in employees:
        run_change("""INSERT INTO employees
            (first_name, last_name, email, phone, department_id, position_id,
             hire_date, salary, vacation_days, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", employee)

    employee_rows = run_select("SELECT id, hire_date FROM employees ORDER BY id")
    for index, employee in enumerate(employee_rows):
        run_change("INSERT INTO contracts (employee_id, number, signed_date, term, status) VALUES (?, ?, ?, ?, ?)",
                   (employee["id"], "HR-2026-" + str(index + 1).zfill(3), employee["hire_date"], "Бессрочный", "Действует"))

    if employee_rows:
        run_change("INSERT INTO vacations (employee_id, start_date, end_date, status) VALUES (?, ?, ?, ?)",
                   (employee_rows[0]["id"], "2026-12-01", "2026-12-10", "Ожидает"))
        run_change("INSERT INTO vacations (employee_id, start_date, end_date, status) VALUES (?, ?, ?, ?)",
                   (employee_rows[1]["id"], "2026-11-20", "2026-11-25", "Одобрена"))
    seed_more_staff()
