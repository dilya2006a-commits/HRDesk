"""Необязательное подключение внешней языковой модели для текстового резюме анализа.

Поддерживаются два сервиса, тип определяется по ключу:
  * Google Gemini (есть бесплатный тариф) - ключи вида «AQ.…» или «AIza…»;
  * Anthropic Claude - ключи вида «sk-ant-…».

Без ключа программа работает полностью: локальный анализ из analytics.py всегда доступен.
Ключ берётся из переменных окружения (GEMINI_API_KEY, GOOGLE_API_KEY, ANTHROPIC_API_KEY)
или из настроек программы (кнопка «Ключ API…»).
"""
import json
import os
import time
import urllib.error
import urllib.request

from database import run_select, run_change

API_URL = "https://api.anthropic.com/v1/messages"
MODEL = "claude-sonnet-5-5"
API_VERSION = "2023-06-01"

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
# Модели пробуются по очереди: Google периодически снимает старые с поддержки (тогда ответ 404).
# Свою модель можно задать переменной окружения GEMINI_MODEL.
GEMINI_MODELS = ["gemini-3.6-flash", "gemini-2.5-flash", "gemini-flash-latest", "gemini-flash-lite-latest"]
GEMINI_ATTEMPT_TIMEOUT = 25  # секунд на одну попытку
RETRY_ROUNDS = 3      # сколько раз пройти по списку моделей при перегрузке
RETRY_PAUSE = 3       # пауза между кругами, секунд

SYSTEM_PROMPT = (
    "Ты — HR-аналитик. Тебе дана обезличенная сводка по кадровым данным компании в Казахстане "
    "(суммы в тенге, сотрудники заменены кодами EMP-xxx). Опирайся только на данные сводки, ничего не выдумывай. "
    "Ответ на русском языке, коротко и по делу, без вступлений. Структура: "
    "1) «Главное» — 2–3 предложения; 2) «Риски» — список от самых важных; "
    "3) «Что сделать на этой неделе» — 3–5 конкретных шагов."
)

ASSISTANT_SYSTEM_PROMPT = (
    "Ты — дружелюбный AI-помощник HR-специалиста в программе HRDesk. Тебе дана обезличенная сводка по кадровым данным "
    "компании в Казахстане (суммы в тенге, сотрудники заменены кодами EMP-xxx вместо ФИО). "
    "Если вопрос касается кадров компании, отвечай на основе этой сводки и здравого HR-смысла; если в сводке нет данных "
    "для точного ответа, честно скажи об этом и не выдумывай цифры. "
    "Если вопрос не про кадровые данные компании (приветствие, общий вопрос, совет, вопрос по трудовому праву, "
    "просьба что-то написать или объяснить), отвечай как обычный полезный помощник, не навязывая сводку и не пересказывая "
    "её без просьбы. Данные компании при этом не придумывай. "
    "Отвечай на русском языке, кратко и по делу (обычно 2-6 предложений), простым языком, без лишних вступлений."
)


def _ensure_table():
    run_change("CREATE TABLE IF NOT EXISTS app_settings (key TEXT PRIMARY KEY, value TEXT)")  # на случай старой базы


def get_api_key():
    for name in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "ANTHROPIC_API_KEY"):
        env = os.environ.get(name, "").strip()
        if env:
            return env
    _ensure_table()
    rows = run_select("SELECT value FROM app_settings WHERE key = 'anthropic_api_key'")
    return rows[0]["value"] if rows and rows[0]["value"] else ""


def save_api_key(key):
    _ensure_table()
    key = key.strip()
    if key:
        run_change("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('anthropic_api_key', ?)", (key,))
    else:
        run_change("DELETE FROM app_settings WHERE key = 'anthropic_api_key'")


def provider_of(api_key):
    """'anthropic' для ключей sk-ant-…, для остальных (AQ.…, AIza…) - 'gemini'."""
    return "anthropic" if api_key.strip().startswith("sk-ant-") else "gemini"


class ApiError(RuntimeError):
    """Ошибка сервиса с HTTP-кодом (code), чтобы отличать временные сбои от остальных."""
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


RETRY_CODES = (429, 500, 503, 504)  # перегрузка или временный сбой - можно попробовать другую модель


def _http_error_text(error):
    """Достаёт текст ошибки из ответа сервиса (Google и Anthropic кладут его в JSON)."""
    try:
        data = json.loads(error.read().decode("utf-8", "replace"))
        info = data.get("error")
        if isinstance(info, dict):
            return str(info.get("message") or info.get("status") or "")[:300]
        if info:
            return str(info)[:300]
    except Exception:
        pass
    return ""


def _post_json(url, headers, payload, timeout, not_found_ok=False):
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers=dict(headers, **{"content-type": "application/json"}))
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404 and not_found_ok:
            return None
        detail = _http_error_text(error)
        suffix = (": " + detail) if detail else ""
        if error.code in (401, 403):
            raise ApiError("Ключ API не принят или нет доступа (" + str(error.code) + ")" + suffix, error.code)
        if error.code == 429:
            raise ApiError("Превышен лимит запросов (429). Повторите позже" + suffix, 429)
        raise ApiError("Сервис вернул ошибку " + str(error.code) + suffix, error.code)
    except urllib.error.URLError as error:
        reason = str(error.reason)
        if "CERTIFICATE" in reason.upper():
            raise RuntimeError("Ошибка сертификата SSL (антивирус, прокси или неверная дата на компьютере): " + reason)
        raise RuntimeError("Нет соединения с сервисом (" + reason + "). Проверьте интернет, VPN, брандмауэр или прокси")
    except (TimeoutError, OSError) as error:
        raise ApiError("Сервис не ответил вовремя или соединение оборвано (" + str(error) + ")", 504)
    except ValueError:
        raise RuntimeError("Сервис вернул ответ в неожиданном формате")


def _ask_anthropic(system, messages, max_tokens, api_key, timeout, json_mode=False, attempt_timeout=None):
    data = _post_json(API_URL, {"x-api-key": api_key, "anthropic-version": API_VERSION},
                      {"model": MODEL, "max_tokens": max_tokens, "system": system, "messages": messages}, timeout)
    parts = [block.get("text", "") for block in data.get("content", []) if block.get("type") == "text"]
    return "\n".join(p for p in parts if p).strip()


def _ask_gemini(system, messages, max_tokens, api_key, timeout, json_mode=False, attempt_timeout=None):
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages]
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": contents,
        "generationConfig": {"maxOutputTokens": max_tokens},
    }
    if json_mode:
        payload["generationConfig"]["responseMimeType"] = "application/json"  # ответ строго в JSON
    models = list(GEMINI_MODELS)
    custom = os.environ.get("GEMINI_MODEL", "").strip()
    if custom:
        models.insert(0, custom)
    timeout = min(timeout, attempt_timeout or GEMINI_ATTEMPT_TIMEOUT)  # зависшую модель не ждём минуту - идём к следующей
    data = None
    last_error = None
    for round_number in range(RETRY_ROUNDS):
        for model in models:
            try:
                data = _post_json(GEMINI_URL.format(model=model), {"x-goog-api-key": api_key}, payload, timeout,
                                  not_found_ok=True)
            except ApiError as error:
                if error.code not in RETRY_CODES:
                    raise
                last_error = error  # модель перегружена - пробуем следующую
                continue
            if data is not None:
                break
        if data is not None:
            break
        if last_error is not None and round_number < RETRY_ROUNDS - 1:
            time.sleep(RETRY_PAUSE)
    if data is None:
        if last_error is not None:
            raise RuntimeError("Серверы Google сейчас перегружены, попробуйте через минуту. (" + str(last_error) + ")")
        raise RuntimeError("Модель Gemini недоступна (404). Задайте актуальную в переменной GEMINI_MODEL.")
    candidates = data.get("candidates") or []
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    return "\n".join(p.get("text", "") for p in parts if p.get("text")).strip()


def _generate(system, messages, max_tokens, api_key, timeout, json_mode=False, attempt_timeout=None):
    api_key = (api_key or get_api_key()).strip()
    if not api_key:
        raise RuntimeError("Не указан ключ API")
    ask = _ask_anthropic if provider_of(api_key) == "anthropic" else _ask_gemini
    text = ask(system, messages, max_tokens, api_key, timeout, json_mode, attempt_timeout)
    if not text:
        raise RuntimeError("Модель вернула пустой ответ")
    return text


def ask_model(summary_text, api_key=None, timeout=60):
    """Отправляет сводку в модель и возвращает текст ответа. Бросает RuntimeError с понятным сообщением."""
    return _generate(SYSTEM_PROMPT, [{"role": "user", "content": summary_text}], 1500, api_key, timeout)


def ask_question(question, context_summary, history=None, api_key=None, timeout=60):
    """AI-помощник: отвечает на вопрос пользователя по сводке кадровых данных, с учётом истории диалога.

    history - список предыдущих реплик [{"role": "user"/"assistant", "content": "..."}, ...] (может быть пустым).
    Бросает RuntimeError с понятным сообщением при ошибке.
    """
    messages = [{"role": "user", "content": "Вот сводка кадровых данных, на которую нужно опираться:\n\n" + context_summary},
                {"role": "assistant", "content": "Понял, готов отвечать на вопросы по этой сводке."}]
    for turn in (history or [])[-10:]:  # не раздуваем запрос, храним только последние 10 реплик
        messages.append({"role": turn["role"], "content": turn["content"]})
    messages.append({"role": "user", "content": question})
    return _generate(ASSISTANT_SYSTEM_PROMPT, messages, 1200, api_key, timeout)


def ask_json(system, user_text, max_tokens=4000, api_key=None, timeout=120):
    """Запрос, на который модель отвечает JSON-текстом (разбор - на стороне вызывающего).
    Для длинных ответов на одну попытку даётся больше времени, чем в обычном чате."""
    return _generate(system, [{"role": "user", "content": user_text}], max_tokens, api_key, timeout,
                     json_mode=True, attempt_timeout=60)
