"""Государственные праздники Казахстана из бесплатного открытого API Nager.Date (ключ не нужен).

https://date.nager.at/api/v3/PublicHolidays/{год}/KZ

Праздничные дни не входят в число дней ежегодного отпуска, поэтому они вычитаются при расчёте.
Ответ сохраняется в базе (таблица public_holidays), так что без интернета работает последняя
загруженная версия. Сетевые запросы идут только в фоне при запуске - окна они не блокируют.
"""
import json
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta

from database import run_select, run_change, get_connection

API_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
COUNTRY = "KZ"
REFRESH_DAYS = 30  # как часто обновлять уже загруженный год


def fetch_holidays(year, country=COUNTRY, timeout=10):
    """Запрашивает праздники года. Бросает RuntimeError с понятным сообщением."""
    request = urllib.request.Request(API_URL.format(year=year, country=country),
                                     headers={"accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError("Сервис праздников вернул ошибку " + str(error.code))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise RuntimeError("Нет соединения с интернетом или сервис праздников недоступен")
    if not isinstance(data, list):
        raise RuntimeError("Неожиданный ответ сервиса праздников")
    return data


def save_holidays(year, items, country=COUNTRY):
    """Заменяет сохранённые праздники года и помечает год как обновлённый. Возвращает число праздников."""
    conn = get_connection()
    try:
        conn.execute("DELETE FROM public_holidays WHERE country = ? AND substr(date, 1, 4) = ?",
                     (country, str(year)))
        count = 0
        for item in items:
            day = str(item.get("date", ""))[:10]
            if len(day) != 10:
                continue
            conn.execute("INSERT OR REPLACE INTO public_holidays (date, country, name, local_name) VALUES (?, ?, ?, ?)",
                         (day, country, item.get("name") or "", item.get("localName") or ""))
            count += 1
        conn.execute("INSERT OR REPLACE INTO holidays_sync (country, year, synced_at) VALUES (?, ?, ?)",
                     (country, year, datetime.now().isoformat(timespec="seconds")))
        conn.commit()
        return count
    finally:
        conn.close()


def _needs_refresh(year, country):
    rows = run_select("SELECT synced_at FROM holidays_sync WHERE country = ? AND year = ?", (country, year))
    if not rows:
        return True
    try:
        return datetime.now() - datetime.fromisoformat(rows[0]["synced_at"]) > timedelta(days=REFRESH_DAYS)
    except ValueError:
        return True


def sync_holidays(years=None, country=COUNTRY):
    """Обновляет кэш праздников. Возвращает {год: число} по загруженным годам; ошибки сети не бросает."""
    if years is None:
        this_year = date.today().year
        years = (this_year, this_year + 1)
    loaded = {}
    for year in years:
        if not _needs_refresh(year, country):
            continue
        try:
            loaded[year] = save_holidays(year, fetch_holidays(year, country), country)
        except RuntimeError:
            continue  # останется то, что уже в базе
    return loaded


def sync_in_background():
    """Запускает sync_holidays в отдельном потоке, чтобы запуск программы не ждал сеть."""
    def work():
        try:
            sync_holidays()
        except Exception:
            pass  # праздники - вспомогательная функция, ошибка не должна ронять программу
    thread = threading.Thread(target=work, name="holidays-sync", daemon=True)
    thread.start()
    return thread


def holidays_between(start, end, country=COUNTRY):
    """Список дат-праздников (date) в диапазоне, из сохранённых данных."""
    rows = run_select("SELECT date FROM public_holidays WHERE country = ? AND date BETWEEN ? AND ?",
                      (country, start.isoformat(), end.isoformat()))
    result = []
    for row in rows:
        try:
            result.append(datetime.strptime(row["date"], "%Y-%m-%d").date())
        except ValueError:
            pass
    return result
