"""Расчёт отпускных дней: сколько положено, сколько взято, сколько осталось."""
from datetime import date, datetime

from database import run_select
from holidays_api import holidays_between


def parse_date(text):
    try:
        return datetime.strptime(str(text).strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def count_days(start_text, end_text, year=None):
    """Число календарных дней отпуска (включительно). Если указан год - считаем только дни этого года."""
    start = parse_date(start_text)
    end = parse_date(end_text)
    if start is None or end is None or end < start:
        return 0
    if year is not None:
        start = max(start, date(year, 1, 1))
        end = min(end, date(year, 12, 31))
        if end < start:
            return 0
    return (end - start).days + 1


def count_vacation_days(start_text, end_text, year=None):
    """Дни отпуска без государственных праздников РК (они в отпуск не засчитываются).

    Праздники берутся из сохранённого кэша (holidays_api); если их ещё нет - то же, что count_days.
    """
    total = count_days(start_text, end_text, year)
    if total == 0:
        return 0
    start = parse_date(start_text)
    end = parse_date(end_text)
    if year is not None:
        start = max(start, date(year, 1, 1))
        end = min(end, date(year, 12, 31))
    try:
        free = len(set(holidays_between(start, end)))
    except Exception:
        free = 0  # нет таблицы/базы - считаем как раньше
    return max(total - free, 0)


def vacation_balance(year=None, employee_id=None):
    """Список словарей по сотрудникам: положено / взято (одобрено) / ожидает / осталось."""
    if year is None:
        year = date.today().year
    sql = "SELECT id, first_name, last_name, vacation_days FROM employees"
    params = ()
    if employee_id is not None:
        sql += " WHERE id = ?"
        params = (employee_id,)
    sql += " ORDER BY last_name, first_name"
    result = []
    for emp in run_select(sql, params):
        taken = 0
        pending = 0
        today = date.today()
        used = 0
        for v in run_select("SELECT start_date, end_date, status FROM vacations WHERE employee_id = ?", (emp["id"],)):
            days = count_vacation_days(v["start_date"], v["end_date"], year)
            if v["status"] == "Одобрена":
                taken += days
                end = parse_date(v["end_date"])
                start = parse_date(v["start_date"])
                if start and end and start <= today:
                    # уже начавшиеся или прошедшие отпуска
                    used += count_vacation_days(v["start_date"], min(end, today).isoformat(), year)
            elif v["status"] == "Ожидает":
                pending += days
        total = emp["vacation_days"] or 0
        result.append({
            "id": emp["id"],
            "name": emp["last_name"] + " " + emp["first_name"],
            "total": total,
            "taken": taken,
            "used": used,
            "pending": pending,
            "left": total - taken,
            "year": year,
        })
    return result


def approved_days(employee_id, year, exclude_id=None):
    """Сумма одобренных дней отпуска сотрудника за год (можно исключить одну заявку - при редактировании)."""
    total = 0
    for v in run_select("SELECT id, start_date, end_date FROM vacations WHERE employee_id = ? AND status = 'Одобрена'",
                        (employee_id,)):
        if exclude_id is not None and v["id"] == exclude_id:
            continue
        total += count_vacation_days(v["start_date"], v["end_date"], year)
    return total
