"""AI-анализ кадровых данных HRDesk.

Работает полностью локально: считает показатели, ищет отклонения и риски и формирует
выводы с рекомендациями. Дополнительно (по желанию) сводку можно отправить во внешнюю
языковую модель - см. ai_client.py. В модель уходят только обезличенные агрегаты.
"""
import statistics
from datetime import date, timedelta

from database import run_select
from vacation_logic import parse_date, count_days, vacation_balance

RISK, WARN, INFO, OK = "risk", "warn", "info", "ok"
LEVEL_TITLES = {RISK: "Риск", WARN: "Внимание", INFO: "Информация", OK: "Норма"}
LEVEL_ORDER = {RISK: 0, WARN: 1, INFO: 2, OK: 3}


def _finding(level, area, title, detail="", action=""):
    return {"level": level, "area": area, "title": title, "detail": detail, "action": action}


def _names(items, limit=4):
    items = list(items)
    text = ", ".join(items[:limit])
    if len(items) > limit:
        text += " и ещё " + str(len(items) - limit)
    return text


def _money(value):
    return format(int(round(value)), ",").replace(",", " ") + " ₸"


def load_data():
    employees = run_select("""
        SELECT e.id, e.first_name, e.last_name, e.email, e.phone, e.hire_date, e.salary, e.vacation_days, e.status,
               e.department_id, e.position_id, d.name AS department, p.title AS position
        FROM employees e
        LEFT JOIN departments d ON d.id = e.department_id
        LEFT JOIN positions p ON p.id = e.position_id
        ORDER BY e.id""")
    contracts = run_select("SELECT * FROM contracts")
    vacations = run_select("SELECT * FROM vacations")
    departments = run_select("SELECT * FROM departments")
    return employees, contracts, vacations, departments


def full_name(emp):
    return emp["last_name"] + " " + emp["first_name"]


def analyze(today=None):
    """Возвращает словарь: metrics (числа), findings (список выводов), score (0-100)."""
    today = today or date.today()
    employees, contracts, vacations, departments = load_data()
    findings = []
    metrics = {"employees": len(employees)}

    if not employees:
        findings.append(_finding(INFO, "Данные", "В системе пока нет сотрудников",
                                 "Анализировать нечего.", "Добавьте сотрудников, чтобы начать анализ."))
        return {"metrics": metrics, "findings": findings, "score": 100, "today": today}

    active = [e for e in employees if e["status"] == "Активен"]
    metrics["active"] = len(active)

    # ---------- Состав и качество данных ----------
    inactive = len(employees) - len(active)
    if inactive:
        findings.append(_finding(INFO, "Штат", "Неактивных сотрудников: " + str(inactive),
                                 "Они не участвуют в расчёте отпусков и зарплатного фонда.", ""))

    no_dep = [full_name(e) for e in employees if not e["department_id"]]
    no_pos = [full_name(e) for e in employees if not e["position_id"]]
    no_contact = [full_name(e) for e in employees if not (e["email"] or "").strip() or not (e["phone"] or "").strip()]
    if no_dep or no_pos:
        findings.append(_finding(WARN, "Качество данных", "У сотрудников не заполнен отдел или должность",
                                 _names(set(no_dep + no_pos)), "Заполните карточки — иначе отчёты по отделам будут неточными."))
    if no_contact:
        findings.append(_finding(INFO, "Качество данных", "Нет почты или телефона у: " + str(len(no_contact)),
                                 _names(no_contact), "Контакты нужны для уведомлений и экстренной связи."))

    # отделы
    dep_counts = {}
    for e in employees:
        dep_counts[e["department"] or "Без отдела"] = dep_counts.get(e["department"] or "Без отдела", 0) + 1
    empty_deps = [d["name"] for d in departments if d["name"] not in dep_counts]
    if empty_deps:
        findings.append(_finding(INFO, "Штат", "Отделы без сотрудников: " + _names(empty_deps),
                                 "", "Если отдел не используется, его можно удалить."))
    biggest = max(dep_counts.items(), key=lambda kv: kv[1])
    share = biggest[1] / len(employees)
    metrics["biggest_department"] = biggest[0]
    metrics["biggest_share"] = round(share * 100)
    if share >= 0.5 and len(employees) >= 4:
        findings.append(_finding(WARN, "Штат", "Перекос по отделам: «" + biggest[0] + "» — " + str(round(share * 100)) + "% штата",
                                 "", "Проверьте, нет ли зависимости компании от одного подразделения."))
    single = [name for name, n in dep_counts.items() if n == 1 and name != "Без отдела"]
    if single and len(employees) >= 4:
        findings.append(_finding(WARN, "Штат", "Отделы из одного человека: " + _names(single),
                                 "Во время отпуска или болезни такой отдел остаётся без сотрудников.",
                                 "Определите заместителя на период отсутствия."))

    # стаж
    tenures = []
    newbies = []
    for e in active:
        hired = parse_date(e["hire_date"])
        if hired:
            months = (today.year - hired.year) * 12 + today.month - hired.month
            tenures.append(months)
            if months < 6:
                newbies.append(full_name(e))
    if tenures:
        avg_years = sum(tenures) / len(tenures) / 12
        metrics["avg_tenure_years"] = round(avg_years, 1)
        findings.append(_finding(INFO, "Штат", "Средний стаж в компании — " + str(round(avg_years, 1)) + " г.", "", ""))
    if newbies:
        findings.append(_finding(INFO, "Штат", "Новички (менее 6 месяцев): " + _names(newbies), "",
                                 "Проверьте, что с ними проведена адаптация и оформлен испытательный срок."))

    # ---------- Зарплаты ----------
    paid = [e for e in active if e["salary"]]
    if paid:
        salaries = [e["salary"] for e in paid]
        median = statistics.median(salaries)
        metrics["payroll"] = sum(salaries)
        metrics["avg_salary"] = round(sum(salaries) / len(salaries))
        metrics["median_salary"] = round(median)
        findings.append(_finding(INFO, "Зарплаты",
                                 "Фонд оплаты труда " + _money(sum(salaries)) + ", медиана " + _money(median),
                                 "Диапазон: от " + _money(min(salaries)) + " до " + _money(max(salaries)) + ".", ""))
        # отклонения внутри должности
        by_position = {}
        for e in paid:
            if e["position_id"]:
                by_position.setdefault(e["position_id"], []).append(e)
        gaps = []
        for group in by_position.values():
            if len(group) >= 2:
                avg = sum(x["salary"] for x in group) / len(group)
                for x in group:
                    dev = (x["salary"] - avg) / avg
                    if abs(dev) >= 0.25:
                        gaps.append(full_name(x) + " (" + ("+" if dev > 0 else "") + str(round(dev * 100)) + "% к среднему по должности)")
        if gaps:
            findings.append(_finding(WARN, "Зарплаты", "Разброс зарплат внутри одной должности", _names(gaps),
                                     "Проверьте обоснованность разницы, чтобы избежать претензий по оплате труда."))
        if len(paid) >= 4:
            high = [full_name(e) for e in paid if e["salary"] > 2 * median]
            if high:
                findings.append(_finding(INFO, "Зарплаты", "Зарплата более чем вдвое выше медианы: " + _names(high), "", ""))
    zero_salary = [full_name(e) for e in active if not e["salary"]]
    if zero_salary:
        findings.append(_finding(WARN, "Зарплаты", "Не указана зарплата у: " + _names(zero_salary), "",
                                 "Заполните зарплату — она влияет на фонд оплаты труда в отчётах."))

    # ---------- Договоры ----------
    by_emp = {}
    for c in contracts:
        by_emp.setdefault(c["employee_id"], []).append(c)
    no_contract = [full_name(e) for e in active if not any(c["status"] == "Действует" for c in by_emp.get(e["id"], []))]
    metrics["without_contract"] = len(no_contract)
    if no_contract:
        findings.append(_finding(RISK, "Договоры", "Нет действующего трудового договора: " + _names(no_contract),
                                 "Работа без оформленного договора — прямое нарушение трудового законодательства.",
                                 "Оформите или продлите договор в разделе «Трудовые договоры»."))
    else:
        findings.append(_finding(OK, "Договоры", "У всех активных сотрудников есть действующий договор", "", ""))
    pending_sign = [c for c in contracts if c["status"] == "Ожидает подписания"]
    if pending_sign:
        findings.append(_finding(WARN, "Договоры", "Договоров ожидает подписания: " + str(len(pending_sign)),
                                 "", "Распечатайте договор (кнопка «PDF / Печать») и передайте на подпись."))
    emp_by_id = {e["id"]: e for e in employees}
    early = []
    for c in contracts:
        e = emp_by_id.get(c["employee_id"])
        if e and parse_date(e["hire_date"]) and parse_date(c["signed_date"]) and parse_date(c["signed_date"]) > parse_date(e["hire_date"]):
            early.append(full_name(e) + " (принят " + e["hire_date"] + ", договор " + c["signed_date"] + ")")
    if early:
        findings.append(_finding(RISK, "Договоры", "Договор подписан позже даты приёма на работу", _names(early),
                                 "Сотрудник фактически работал без договора — проверьте даты."))
    numbers = {}
    for c in contracts:
        numbers[c["number"]] = numbers.get(c["number"], 0) + 1
    dupes = [n for n, k in numbers.items() if k > 1]
    if dupes:
        findings.append(_finding(WARN, "Договоры", "Повторяются номера договоров: " + _names(dupes), "",
                                 "Номер договора должен быть уникальным."))

    # ---------- Отпуска ----------
    balance = vacation_balance(today.year)
    balance_by_id = {b["id"]: b for b in balance if emp_by_id[b["id"]]["status"] == "Активен"}
    metrics["vacation_days_taken"] = sum(b["taken"] for b in balance_by_id.values())
    metrics["vacation_days_left"] = sum(max(b["left"], 0) for b in balance_by_id.values())

    overdrawn = [b["name"] + " (" + str(b["taken"]) + " из " + str(b["total"]) + ")" for b in balance_by_id.values() if b["left"] < 0]
    if overdrawn:
        findings.append(_finding(RISK, "Отпуска", "Одобрено больше дней, чем положено", _names(overdrawn),
                                 "Пересмотрите заявки или проверьте, не положен ли дополнительный отпуск."))

    if today.month >= 9:
        hoard = [b for b in balance_by_id.values() if b["total"] > 0 and b["left"] >= 0.75 * b["total"]]
        if hoard:
            findings.append(_finding(WARN, "Отпуска", "Почти не использован отпуск в " + str(today.year) + " году",
                                     _names(b["name"] + " — осталось " + str(b["left"]) + " дн." for b in hoard),
                                     "Запланируйте отпуск до конца года, чтобы дни не накапливались и не создавали обязательств по компенсации."))
    # просроченные заявки в статусе «Ожидает»
    stale, soon = [], []
    for v in vacations:
        if v["status"] != "Ожидает":
            continue
        start = parse_date(v["start_date"])
        e = emp_by_id.get(v["employee_id"])
        if not start or not e:
            continue
        label = full_name(e) + " (с " + v["start_date"] + ")"
        if start < today:
            stale.append(label)
        elif start <= today + timedelta(days=14):
            soon.append(label)
    if stale:
        findings.append(_finding(RISK, "Отпуска", "Заявки без решения, дата начала уже прошла", _names(stale),
                                 "Одобрите или отклоните заявку, иначе статус сотрудника в табеле неясен."))
    if soon:
        findings.append(_finding(WARN, "Отпуска", "Скоро начало, а заявка ещё не рассмотрена", _names(soon),
                                 "Примите решение по заявке в ближайшие дни."))

    # пересечения одобренных отпусков в одном отделе
    approved = []
    for v in vacations:
        e = emp_by_id.get(v["employee_id"])
        s, en = parse_date(v["start_date"]), parse_date(v["end_date"])
        if v["status"] == "Одобрена" and e and s and en and en >= today:
            approved.append((e, s, en))
    overlaps = []
    for i in range(len(approved)):
        for j in range(i + 1, len(approved)):
            a, b = approved[i], approved[j]
            if a[0]["department_id"] and a[0]["department_id"] == b[0]["department_id"] and a[0]["id"] != b[0]["id"]:
                if a[1] <= b[2] and b[1] <= a[2]:
                    overlaps.append(full_name(a[0]) + " и " + full_name(b[0]) + " (" + str(a[0]["department"]) + ")")
    if overlaps:
        findings.append(_finding(WARN, "Отпуска", "Одновременно в отпуске сотрудники одного отдела", _names(overlaps),
                                 "Убедитесь, что работа отдела на это время обеспечена."))

    on_leave_now = [full_name(e) for e, s, en in approved if s <= today <= en]
    metrics["on_vacation_now"] = len(on_leave_now)
    if on_leave_now:
        findings.append(_finding(INFO, "Отпуска", "Сейчас в отпуске: " + _names(on_leave_now), "", ""))

    findings.sort(key=lambda f: LEVEL_ORDER[f["level"]])

    # индекс «здоровья» кадровых данных
    risks = sum(1 for f in findings if f["level"] == RISK)
    warns = sum(1 for f in findings if f["level"] == WARN)
    penalty = min(36, 6 * risks) + min(15, 2.5 * warns)
    score = max(0, round(100 - penalty))
    return {"metrics": metrics, "findings": findings, "score": score, "today": today}


def score_label(score):
    if score >= 85:
        return "Хорошее состояние"
    if score >= 60:
        return "Есть вопросы, требующие внимания"
    return "Нужны срочные действия"


def build_llm_summary(result):
    """Обезличенная сводка для внешней модели: без ФИО, почты, телефонов, отдельных зарплат."""
    employees, contracts, vacations, departments = load_data()
    today = result["today"]
    codes = {e["id"]: "EMP-" + str(e["id"]).zfill(3) for e in employees}
    lines = ["Дата анализа: " + today.isoformat(), "Показатели:"]
    for key, value in result["metrics"].items():
        lines.append("- " + key + ": " + str(value))
    lines.append("Сотрудников по отделам:")
    dep = {}
    for e in employees:
        dep[e["department"] or "Без отдела"] = dep.get(e["department"] or "Без отдела", 0) + 1
    for name, n in dep.items():
        lines.append("- " + name + ": " + str(n))
    lines.append("Баланс отпусков (код: положено/взято/ожидает/осталось):")
    for b in vacation_balance(today.year):
        lines.append("- " + codes[b["id"]] + ": " + str(b["total"]) + "/" + str(b["taken"]) + "/" + str(b["pending"]) + "/" + str(b["left"]))
    lines.append("Автоматически найденные замечания (имена заменены кодами):")
    name_map = {full_name(e): codes[e["id"]] for e in employees}
    for f in result["findings"]:
        if f["level"] in (RISK, WARN):
            text = f["title"] + ". " + f["detail"]
            for name, code in name_map.items():
                text = text.replace(name, code)
            lines.append("- [" + LEVEL_TITLES[f["level"]] + "] " + text)
    return "\n".join(lines)


def headline(result):
    """Одно предложение-вывод для верха страницы анализа."""
    risks = [f for f in result["findings"] if f["level"] == RISK]
    warns = [f for f in result["findings"] if f["level"] == WARN]
    if not risks and not warns:
        return "Критичных замечаний нет — кадровые данные в хорошем состоянии."
    text = "Найдено рисков: " + str(len(risks)) + ", предупреждений: " + str(len(warns)) + "."
    if risks:
        text += " Главное: " + risks[0]["title"].split(":")[0].rstrip(".") + "."
    return text


# ------------------------------------------------------------------ индекс внимания по сотрудникам
def employee_scores(today=None):
    """Для каждого активного сотрудника считает индекс внимания 0-100 и причины.

    Это прозрачный расчёт по правилам (не обученная модель): каждый фактор даёт баллы и показывается в таблице.
    """
    today = today or date.today()
    employees, contracts, vacations, departments = load_data()
    balance = {b["id"]: b for b in vacation_balance(today.year)}
    contracts_by_emp = {}
    for c in contracts:
        contracts_by_emp.setdefault(c["employee_id"], []).append(c)
    pending_stale = set()
    for v in vacations:
        start = parse_date(v["start_date"])
        if v["status"] == "Ожидает" and start and start < today:
            pending_stale.add(v["employee_id"])

    by_position = {}
    for e in employees:
        if e["status"] == "Активен" and e["salary"] and e["position_id"]:
            by_position.setdefault(e["position_id"], []).append(e["salary"])

    result = []
    for e in employees:
        if e["status"] != "Активен":
            continue
        points, factors = 0, []
        own = contracts_by_emp.get(e["id"], [])
        if not any(c["status"] == "Действует" for c in own):
            points += 35
            factors.append("нет действующего договора")
        elif parse_date(e["hire_date"]) and any(
                parse_date(c["signed_date"]) and parse_date(c["signed_date"]) > parse_date(e["hire_date"]) for c in own):
            points += 15
            factors.append("договор позже даты приёма")

        b = balance.get(e["id"])
        if b and b["total"] > 0:
            if b["left"] < 0:
                points += 25
                factors.append("отпуск сверх нормы на " + str(-b["left"]) + " дн.")
            elif today.month >= 9 and b["left"] / b["total"] >= 0.75:
                points += 20
                factors.append("не использовано " + str(b["left"]) + " дн. отпуска")
            elif today.month >= 9 and b["left"] / b["total"] >= 0.5:
                points += 10
                factors.append("осталось " + str(b["left"]) + " дн. отпуска")
        if e["id"] in pending_stale:
            points += 10
            factors.append("заявка на отпуск без решения")

        group = by_position.get(e["position_id"], [])
        if len(group) >= 2 and e["salary"]:
            avg = sum(group) / len(group)
            dev = (e["salary"] - avg) / avg
            if dev <= -0.2:
                points += 20
                factors.append("зарплата на " + str(round(-dev * 100)) + "% ниже средней по должности")
            elif dev >= 0.4:
                points += 8
                factors.append("зарплата на " + str(round(dev * 100)) + "% выше средней по должности")
        hired = parse_date(e["hire_date"])
        if hired and (today - hired).days < 180:
            points += 10
            factors.append("новичок, идёт адаптация")
        if not (e["email"] or "").strip() or not (e["phone"] or "").strip():
            points += 5
            factors.append("неполные контакты")

        points = min(100, points)
        level = RISK if points >= 50 else WARN if points >= 25 else OK
        result.append({"id": e["id"], "name": full_name(e), "department": e["department"] or "—",
                       "position": e["position"] or "—", "score": points, "level": level, "factors": factors})
    result.sort(key=lambda r: (-r["score"], r["name"]))
    return result


def department_stats(today=None):
    """Сводка по отделам для «тепловой карты»."""
    today = today or date.today()
    employees, contracts, vacations, departments = load_data()
    scores = {r["id"]: r for r in employee_scores(today)}
    balance = {b["id"]: b for b in vacation_balance(today.year)}
    active_contract = {c["employee_id"] for c in contracts if c["status"] == "Действует"}
    on_leave = set()
    for v in vacations:
        s, en = parse_date(v["start_date"]), parse_date(v["end_date"])
        if v["status"] == "Одобрена" and s and en and s <= today <= en:
            on_leave.add(v["employee_id"])
    groups = {}
    for e in employees:
        if e["status"] == "Активен":
            groups.setdefault(e["department"] or "Без отдела", []).append(e)
    rows = []
    for name, members in groups.items():
        salaries = [m["salary"] for m in members if m["salary"]]
        lefts = [balance[m["id"]]["left"] for m in members if m["id"] in balance]
        points = [scores[m["id"]]["score"] for m in members if m["id"] in scores]
        rows.append({
            "name": name, "count": len(members),
            "avg_salary": round(sum(salaries) / len(salaries)) if salaries else 0,
            "avg_left": round(sum(lefts) / len(lefts), 1) if lefts else 0,
            "no_contract": sum(1 for m in members if m["id"] not in active_contract),
            "on_leave": sum(1 for m in members if m["id"] in on_leave),
            "attention": round(sum(points) / len(points)) if points else 0,
        })
    rows.sort(key=lambda r: -r["attention"])
    return rows


# ------------------------------------------------------------------ подбор дат отпуска
def _overlap_days(start, end, other_start, other_end):
    return max(0, (min(end, other_end) - max(start, other_start)).days + 1)


def suggest_vacation_windows(employee_id, days, today=None, horizon=200, top=3):
    """Подбирает даты отпуска, при которых меньше всего коллег по отделу отсутствует одновременно.

    Возвращает {"error": текст} либо {"left": остаток дней, "enough": хватает ли дней, "colleagues": N, "options": [...]}.
    """
    today = today or date.today()
    rows = run_select("SELECT id, first_name, last_name, department_id FROM employees WHERE id = ?", (employee_id,))
    if not rows:
        return {"error": "Сотрудник не найден"}
    if days < 1:
        return {"error": "Количество дней должно быть больше нуля"}
    emp = rows[0]
    balance = vacation_balance(today.year, employee_id)
    left = balance[0]["left"] if balance else 0

    colleagues = []
    colleague_count = 0
    if emp["department_id"]:
        colleague_count = run_select(
            "SELECT COUNT(*) FROM employees WHERE department_id = ? AND id != ? AND status = 'Активен'",
            (emp["department_id"], employee_id))[0][0]
        for v in run_select("""SELECT v.start_date, v.end_date, e.last_name, e.first_name FROM vacations v
                JOIN employees e ON e.id = v.employee_id
                WHERE e.department_id = ? AND e.id != ? AND e.status = 'Активен' AND v.status != 'Отклонена'""",
                            (emp["department_id"], employee_id)):
            s, en = parse_date(v["start_date"]), parse_date(v["end_date"])
            if s and en:
                colleagues.append((s, en, v["last_name"] + " " + v["first_name"]))
    own = []
    for v in run_select("SELECT start_date, end_date FROM vacations WHERE employee_id = ? AND status != 'Отклонена'", (employee_id,)):
        s, en = parse_date(v["start_date"]), parse_date(v["end_date"])
        if s and en:
            own.append((s, en))

    candidates = []
    first_start = today + timedelta(days=14)
    for offset in range(horizon):
        start = first_start + timedelta(days=offset)
        end = start + timedelta(days=days - 1)
        if any(_overlap_days(start, end, s, en) for s, en in own):
            continue
        overlap_total, people = 0, {}
        for s, en, name in colleagues:
            o = _overlap_days(start, end, s, en)
            if o:
                overlap_total += o
                people[name] = people.get(name, 0) + o
        score = overlap_total * 10 + (0 if start.weekday() == 0 else 3) + offset * 0.02
        candidates.append((score, start, end, overlap_total, people))
    candidates.sort(key=lambda c: c[0])

    options = []
    for score, start, end, overlap_total, people in candidates:
        if any(abs((start - o["start"]).days) < 10 for o in options):
            continue
        options.append({"start": start, "end": end, "days": days, "overlap_days": overlap_total,
                        "people": sorted(people.keys()), "free": overlap_total == 0})
        if len(options) >= top:
            break
    return {"left": left, "enough": days <= left, "colleagues": colleague_count, "options": options,
            "name": emp["last_name"] + " " + emp["first_name"]}


# ------------------------------------------------------------------ проверка договора перед печатью
def check_contract(c):
    """Список замечаний к договору (строка из load_contract). Пустой список - всё в порядке."""
    issues = []
    if not c["position"]:
        issues.append("не указана должность")
    if not c["department"]:
        issues.append("не указан отдел")
    if not c["salary"] or c["salary"] <= 0:
        issues.append("не указана зарплата")
    if not c["hire_date"]:
        issues.append("не указана дата приёма")
    elif parse_date(c["signed_date"]) and parse_date(c["signed_date"]) > parse_date(c["hire_date"]):
        issues.append("договор датирован позже даты приёма")
    if (c["vacation_days"] or 0) < 24:
        issues.append("отпуск меньше 24 календарных дней — уточните у юриста")
    if not (c["email"] or "").strip() or not (c["phone"] or "").strip():
        issues.append("нет почты или телефона работника")
    if c["status"] == "Истёк":
        issues.append("договор помечен как истёкший")
    return issues


def restore_names(text):
    """Подставляет ФИО вместо кодов EMP-xxx в ответе модели. Делается только на этом компьютере:
    во внешний сервис имена не отправляются, а коды заменяются уже после получения ответа."""
    import re

    def replace(match):
        rows = run_select("SELECT first_name, last_name FROM employees WHERE id = ?", (int(match.group(1)),))
        if not rows:
            return match.group(0)
        return rows[0]["last_name"] + " " + rows[0]["first_name"]
    return re.sub(r"EMP-(\d{3,})", replace, text)


def anonymize_text(text):
    """Заменяет в тексте вопроса ФИО сотрудников на коды EMP-xxx перед отправкой во внешнюю модель
    (обратная замена - restore_names). Узнаёт «Фамилия Имя», «Имя Фамилия» и фамилию в разных падежах."""
    import re

    def stem(word):
        # отрезаем последнюю букву, чтобы ловить падежи: Садыкова / Садыковой / Садыкову
        return re.escape(word[:-1] if len(word) >= 4 else word)

    rows = run_select("SELECT id, first_name, last_name FROM employees")
    rules = []
    for row in rows:
        code = "EMP-" + str(row["id"]).zfill(3)
        first = (row["first_name"] or "").strip()
        last = (row["last_name"] or "").strip()
        if first and last:
            rules.append((r"\b" + stem(last) + r"\w{0,3}\s+" + stem(first) + r"\w{0,3}\b", code))
            rules.append((r"\b" + stem(first) + r"\w{0,3}\s+" + stem(last) + r"\w{0,3}\b", code))
        if len(last) >= 4:
            rules.append((r"\b" + stem(last) + r"\w{0,3}\b", code))
    rules.sort(key=lambda rule: -len(rule[0]))  # длинные совпадения раньше коротких
    for pattern, code in rules:
        text = re.sub(pattern, code, text, flags=re.IGNORECASE)
    return text
