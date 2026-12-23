"""Учётные записи HR: регистрация, вход, роли, защита от подбора пароля, код приглашения."""
import hashlib
import hmac
import os
import re
import secrets
import smtplib
from email.message import EmailMessage
from datetime import datetime, timedelta

from database import run_select, run_change
import mail_config

MIN_PASSWORD_LENGTH = 8
CODE_LIFETIME_MINUTES = 10
MAX_FAILED_ATTEMPTS = 5      # столько ошибок подряд - и вход блокируется
LOCK_MINUTES = 5             # на сколько минут
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

ROLE_ADMIN = "admin"
ROLE_HR = "hr"
ROLE_MANAGER = "manager"
ROLE_TITLES = {
    ROLE_ADMIN: "Администратор",
    ROLE_HR: "HR-специалист",
    ROLE_MANAGER: "Руководитель (только просмотр)",
}

INVITE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # без похожих символов: 0/O, 1/I


# ------------------------------------------------------------------ пароли
def make_salt():
    return os.urandom(16).hex()


def hash_password(password, salt):
    result = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 100000)
    return result.hex()


def is_email_correct(email):
    pattern = r"^[\w.+-]+@[\w-]+\.[\w.-]+$"
    return re.match(pattern, email) is not None


def password_error(password):
    """Текст ошибки, если пароль не подходит под правила, иначе None."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return "Пароль должен быть не короче " + str(MIN_PASSWORD_LENGTH) + " символов"
    if not re.search(r"[^\W\d_]", password):
        return "В пароле должна быть хотя бы одна буква"
    if not re.search(r"\d", password):
        return "В пароле должна быть хотя бы одна цифра"
    return None


def password_strength(password):
    """(уровень 0..3, подпись). 0 - не подходит, 1 - слабый, 2 - средний, 3 - надёжный."""
    if password_error(password) is not None:
        return 0, "не подходит"
    score = 0
    if len(password) >= 12:
        score += 1
    if re.search(r"[a-zа-яё]", password) and re.search(r"[A-ZА-ЯЁ]", password):
        score += 1
    if re.search(r"[^\w\s]", password):
        score += 1
    if score == 0:
        return 1, "слабый"
    if score == 1:
        return 2, "средний"
    return 3, "надёжный"


# ------------------------------------------------------------------ настройки и код приглашения
def get_setting(key, default=""):
    rows = run_select("SELECT value FROM app_settings WHERE key = ?", (key,))
    return rows[0]["value"] if rows and rows[0]["value"] is not None else default


def set_setting(key, value):
    run_change("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (key, value))


def make_invite_code():
    part = lambda: "".join(secrets.choice(INVITE_ALPHABET) for _ in range(4))
    return "HR-" + part() + "-" + part()


def get_invite_code():
    code = get_setting("invite_code")
    if not code:
        code = make_invite_code()
        set_setting("invite_code", code)
    return code


# ------------------------------------------------------------------ отправка почты (SMTP)
NOT_CONFIGURED_TEXT = ("Отправка писем пока не включена в этой копии программы: "
                       "в файле mail_config.py не указана почта отправителя и пароль приложения")


def get_smtp_settings():
    """Настройки почтового сервера. Если в базе ничего не задано вручную, берутся встроенные из mail_config.py."""
    host = get_setting("smtp_host") or mail_config.SMTP_HOST
    user = get_setting("smtp_user") or mail_config.SMTP_USER
    if get_setting("smtp_host") and get_setting("smtp_user"):
        port = get_setting("smtp_port", "587")
        password = get_setting("smtp_password")
        sender = get_setting("smtp_from") or user
    else:
        port = mail_config.SMTP_PORT
        password = mail_config.SMTP_PASSWORD
        sender = mail_config.SMTP_FROM or user
    clean = lambda text: (text or "").strip().strip("\"'<>").strip()
    return {"host": clean(host), "port": clean(str(port)), "user": clean(user),
            "password": (password or "").replace(" ", "").strip("\"'"), "from": clean(sender)}


def set_smtp_settings(host, port, user, password, sender=""):
    """Сохраняет настройки SMTP. Задаёт администратор в разделе «Пользователи»."""
    set_setting("smtp_host", (host or "").strip())
    set_setting("smtp_port", str(port or "587").strip() or "587")
    set_setting("smtp_user", (user or "").strip())
    set_setting("smtp_password", password or "")
    set_setting("smtp_from", (sender or user or "").strip())
    return True, "Настройки почты сохранены"


SMTP_BY_DOMAIN = {
    "gmail.com": ("smtp.gmail.com", "587"),
    "googlemail.com": ("smtp.gmail.com", "587"),
    "mail.ru": ("smtp.mail.ru", "465"),
    "inbox.ru": ("smtp.mail.ru", "465"),
    "list.ru": ("smtp.mail.ru", "465"),
    "bk.ru": ("smtp.mail.ru", "465"),
    "yandex.ru": ("smtp.yandex.ru", "465"),
    "yandex.kz": ("smtp.yandex.ru", "465"),
    "outlook.com": ("smtp-mail.outlook.com", "587"),
    "hotmail.com": ("smtp-mail.outlook.com", "587"),
}


def connect_sender_mail(email, password):
    """Подключает почту-отправитель прямо из программы: сервер подбирается по адресу, письмо-проверка
    уходит на эту же почту. Если не получилось, прежние настройки возвращаются. Возвращает (успех, сообщение)."""
    email = (email or "").strip().lower()
    password = (password or "").replace(" ", "")
    if not is_email_correct(email):
        return False, "Введите корректную почту отправителя"
    if not password:
        return False, "Введите пароль приложения"
    host, port = SMTP_BY_DOMAIN.get(email.split("@")[1], ("smtp." + email.split("@")[1], "587"))
    old = {key: get_setting(key) for key in ("smtp_host", "smtp_port", "smtp_user", "smtp_password", "smtp_from")}
    set_smtp_settings(host, port, email, password, email)
    sent, error = send_email(email, "HRDesk — почта подключена",
                             "Почта отправителя подключена. Теперь коды восстановления будут приходить письмом.")
    if sent:
        return True, "Почта подключена. На " + email + " отправлено проверочное письмо."
    set_smtp_settings(old["smtp_host"], old["smtp_port"], old["smtp_user"], old["smtp_password"], old["smtp_from"])
    return False, "Не удалось подключить почту: " + str(error)


def smtp_is_configured():
    settings = get_smtp_settings()
    return bool(settings["host"] and settings["user"] and settings["password"])


def send_email(to_address, subject, body, attachments=None):
    """Отправляет письмо через SMTP. Возвращает (отправлено: bool, текст ошибки или None).

    Порт 465 - защищённое соединение сразу (SSL), остальные (587, 25) - через STARTTLS."""
    settings = get_smtp_settings()
    if not settings["host"] or not settings["user"] or not settings["password"]:
        return False, NOT_CONFIGURED_TEXT
    try:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings["from"] or settings["user"]
        message["To"] = to_address
        message.set_content(body)
        for path in attachments or []:
            with open(path, "rb") as f:
                data = f.read()
            message.add_attachment(data, maintype="application", subtype="octet-stream",
                                   filename=os.path.basename(path))
        port = int(settings["port"] or 587)
        if port == 465:
            server = smtplib.SMTP_SSL(settings["host"], port, timeout=20)
        else:
            server = smtplib.SMTP(settings["host"], port, timeout=20)
        with server:
            if port != 465:
                server.ehlo()
                server.starttls()
                server.ehlo()
            server.login(settings["user"], settings["password"])
            server.send_message(message)
        return True, None
    except smtplib.SMTPAuthenticationError:
        return False, ("сервер не принял логин или пароль. Для Gmail нужен «пароль приложения» "
                       "(Аккаунт Google → Безопасность → Пароли приложений), а не обычный пароль")
    except smtplib.SMTPRecipientsRefused:
        return False, "сервер отклонил адрес получателя"
    except (smtplib.SMTPException, OSError, ValueError) as error:
        return False, str(error) or error.__class__.__name__
    except Exception:
        return False, "в настройках почты отправителя указан неверный адрес или пароль"


def _normalize_code(text):
    return re.sub(r"[\s-]", "", (text or "")).upper()


def invite_code_is_valid(text):
    return hmac.compare_digest(_normalize_code(text).encode(), _normalize_code(get_invite_code()).encode())


def ensure_auth_data():
    """Вызывается при запуске: создаёт код приглашения и назначает администратора в старой базе."""
    get_invite_code()
    has_admin = run_select("SELECT 1 FROM users WHERE role = ? LIMIT 1", (ROLE_ADMIN,))
    if not has_admin:
        run_change("UPDATE users SET role = ? WHERE id = (SELECT MIN(id) FROM users)", (ROLE_ADMIN,))


# ------------------------------------------------------------------ пользователи
def get_user_by_email(email):
    rows = run_select("SELECT * FROM users WHERE email = ?", (email,))
    if len(rows) == 0:
        return None
    return rows[0]


def get_user_by_id(user_id):
    rows = run_select("SELECT * FROM users WHERE id = ?", (user_id,))
    if len(rows) == 0:
        return None
    return rows[0]


def users_exist():
    return run_select("SELECT COUNT(*) FROM users")[0][0] > 0


def register_user(name, email, password, password2, invite_code="", phone=""):
    name = name.strip()
    email = email.strip().lower()
    phone = (phone or "").strip()

    if name == "" or email == "" or password == "" or password2 == "":
        return False, "Заполните все обязательные поля"
    if not is_email_correct(email):
        return False, "Неверный формат почты"
    error = password_error(password)
    if error:
        return False, error
    if password != password2:
        return False, "Пароли не совпадают"
    if get_user_by_email(email) is not None:
        return False, "Эта почта уже зарегистрирована"

    # первый пользователь системы становится администратором, остальные - HR-специалистами
    first_user = not users_exist()
    role = ROLE_ADMIN if first_user else ROLE_HR

    salt = make_salt()
    password_hash = hash_password(password, salt)
    run_change(
        "INSERT INTO users (name, email, password_hash, salt, role, phone) VALUES (?, ?, ?, ?, ?, ?)",
        (name, email, password_hash, salt, role, phone),
    )
    if first_user:
        return True, "Регистрация прошла успешно. Вы первый пользователь, поэтому получили роль администратора."
    return True, "Регистрация прошла успешно"


# ------------------------------------------------------------------ вход и защита от подбора
def _lock_minutes_left(email):
    rows = run_select("SELECT locked_until FROM login_attempts WHERE email = ?", (email,))
    if rows and rows[0]["locked_until"]:
        until = datetime.strptime(rows[0]["locked_until"], TIME_FORMAT)
        if datetime.now() < until:
            return int((until - datetime.now()).total_seconds() // 60) + 1
    return 0


def _register_failure(email):
    rows = run_select("SELECT failed, locked_until FROM login_attempts WHERE email = ?", (email,))
    failed = 0
    if rows:
        expired = rows[0]["locked_until"] and datetime.now() >= datetime.strptime(rows[0]["locked_until"], TIME_FORMAT)
        failed = 0 if expired else rows[0]["failed"]
    failed += 1
    locked_until = None
    if failed >= MAX_FAILED_ATTEMPTS:
        locked_until = (datetime.now() + timedelta(minutes=LOCK_MINUTES)).strftime(TIME_FORMAT)
        failed = 0
    run_change("INSERT OR REPLACE INTO login_attempts (email, failed, locked_until) VALUES (?, ?, ?)",
               (email, failed, locked_until))
    return locked_until is not None, MAX_FAILED_ATTEMPTS - failed


def _log_login(user_id, email, success):
    run_change("INSERT INTO login_log (user_id, email, success) VALUES (?, ?, ?)", (user_id, email, 1 if success else 0))


def login_user(email, password):
    email = email.strip().lower()

    if email == "" or password == "":
        return None, "Введите почту и пароль"

    minutes = _lock_minutes_left(email)
    if minutes:
        return None, "Слишком много неверных попыток. Повторите через " + str(minutes) + " мин."

    user = get_user_by_email(email)
    if user is None or hash_password(password, user["salt"]) != user["password_hash"]:
        _log_login(user["id"] if user else None, email, False)
        locked, left = _register_failure(email)
        if locked:
            return None, "Слишком много неверных попыток. Вход заблокирован на " + str(LOCK_MINUTES) + " мин."
        return None, "Неверная почта или пароль (осталось попыток: " + str(left) + ")"

    run_change("DELETE FROM login_attempts WHERE email = ?", (email,))
    _log_login(user["id"], email, True)
    return user, "Вход выполнен"


def login_google_user(email):
    """Вход по почте, подтверждённой Google. Новые учётные записи здесь не создаются."""
    email = email.strip().lower()
    user = get_user_by_email(email)
    if user is None:
        _log_login(None, email, False)
        return None, "Почта " + email + " не зарегистрирована в HRDesk. Обратитесь к администратору."
    run_change("DELETE FROM login_attempts WHERE email = ?", (email,))
    _log_login(user["id"], email, True)
    return user, "Вход выполнен"


# ------------------------------------------------------------------ согласия на обработку данных
def needs_consent(user):
    """Без согласия на обработку персональных данных работать с программой нельзя."""
    return not user["consent_processing"]


def get_consents(user_id):
    user = get_user_by_id(user_id)
    if user is None:
        return {"processing": False, "sharing": False, "ai": False}
    return {
        "processing": bool(user["consent_processing"]),
        "sharing": bool(user["consent_sharing"]),
        "ai": bool(user["consent_ai"]),
    }


def set_consents(user_id, processing, sharing, ai):
    if not processing:
        return False, "Без согласия на обработку персональных данных работа невозможна"
    run_change(
        "UPDATE users SET consent_processing = 1, consent_sharing = ?, consent_ai = ?, consent_at = ? WHERE id = ?",
        (1 if sharing else 0, 1 if ai else 0, datetime.now().strftime(TIME_FORMAT), user_id),
    )
    return True, "Настройки конфиденциальности сохранены"


# ------------------------------------------------------------------ профиль и пароль
def update_profile(user_id, name, email, phone=None):
    name = name.strip()
    email = email.strip().lower()

    if name == "" or email == "":
        return False, "Заполните имя и почту"
    if not is_email_correct(email):
        return False, "Неверный формат почты"

    other_user = get_user_by_email(email)
    if other_user is not None and other_user["id"] != user_id:
        return False, "Эта почта уже используется"

    if phone is None:
        run_change("UPDATE users SET name = ?, email = ? WHERE id = ?", (name, email, user_id))
    else:
        run_change("UPDATE users SET name = ?, email = ?, phone = ? WHERE id = ?", (name, email, phone.strip(), user_id))
    return True, "Профиль обновлён"


def change_password(user_id, old_password, new_password, new_password2):
    user = get_user_by_id(user_id)
    if user is None:
        return False, "Пользователь не найден"

    if old_password == "" or new_password == "" or new_password2 == "":
        return False, "Заполните все поля"
    if hash_password(old_password, user["salt"]) != user["password_hash"]:
        return False, "Старый пароль введён неверно"
    error = password_error(new_password)
    if error:
        return False, error
    if new_password != new_password2:
        return False, "Новые пароли не совпадают"

    new_salt = make_salt()
    new_hash = hash_password(new_password, new_salt)
    run_change(
        "UPDATE users SET password_hash = ?, salt = ? WHERE id = ?",
        (new_hash, new_salt, user_id),
    )
    return True, "Пароль изменён"


RESET_REQUEST_PAUSE_SECONDS = 60   # как часто можно запрашивать код (защита от спама на почту)
MAX_RESET_ATTEMPTS = 5             # неверных вводов кода, после чего код аннулируется


def _store_reset_code(user):
    code = str(secrets.randbelow(900000) + 100000)
    expires = (datetime.now() + timedelta(minutes=CODE_LIFETIME_MINUTES)).strftime(TIME_FORMAT)
    run_change("UPDATE users SET reset_code = ?, reset_expires = ?, reset_failed = 0 WHERE id = ?",
               (code, expires, user["id"]))
    return code


def _reset_requested_recently(user):
    if not user["reset_code"] or not user["reset_expires"]:
        return False
    try:
        created = datetime.strptime(user["reset_expires"], TIME_FORMAT) - timedelta(minutes=CODE_LIFETIME_MINUTES)
    except ValueError:
        return False
    return (datetime.now() - created).total_seconds() < RESET_REQUEST_PAUSE_SECONDS


def _reset_email_body(user, code):
    return ("Здравствуйте, " + user["name"] + "!\n\n"
            "Код восстановления пароля HRDesk: " + code + "\n"
            "Он действует " + str(CODE_LIFETIME_MINUTES) + " минут. Никому его не сообщайте.\n"
            "Если вы не запрашивали восстановление, просто проигнорируйте письмо.")


def create_reset_code(email, invite_code=""):
    """Низкоуровневый вариант: создаёт код и пытается отправить письмо. Возвращает (код, сообщение).
    Для окна используйте request_password_reset - он не раскрывает код без права на это."""
    email = email.strip().lower()
    user = get_user_by_email(email)
    if user is None:
        return None, "Пользователь с такой почтой не найден"
    code = _store_reset_code(user)
    sent, error = send_email(email, "HRDesk — код восстановления пароля", _reset_email_body(user, code))
    if sent:
        return code, "Код отправлен на почту " + email
    return code, "Письмо не отправлено (" + str(error) + ")."


def request_password_reset(email):
    """Запрос восстановления из окна «Забыли пароль». Возвращает (успех, сообщение).

    Если почта отправителя подключена (mail_config.py или «Настройки почты»), код уходит на почту пользователя.
    Если нет, код показывается прямо в окне, чтобы восстановление работало без какой-либо настройки."""
    email = email.strip().lower()
    if not is_email_correct(email):
        return False, "Введите корректную почту"
    user = get_user_by_email(email)
    if user is None:
        return False, "Пользователь с такой почтой не найден"
    if _reset_requested_recently(user):
        return False, "Код уже отправлен. Подождите минуту перед повторным запросом"

    code = _store_reset_code(user)
    if not smtp_is_configured():
        # Почта отправителя не подключена: ничего настраивать не нужно, код показываем прямо в окне.
        return True, ("Ваш код восстановления: " + code + "\nВведите его ниже. Код действует " +
                      str(CODE_LIFETIME_MINUTES) + " минут.")
    sent, error = send_email(email, "HRDesk — код восстановления пароля", _reset_email_body(user, code))
    if sent:
        return True, ("Код отправлен на почту " + email + ". Проверьте также папку «Спам». Код действует " +
                      str(CODE_LIFETIME_MINUTES) + " минут.")
    return True, ("Письмо отправить не удалось (" + str(error) + ").\nВаш код восстановления: " + code +
                  "\nВведите его ниже. Код действует " + str(CODE_LIFETIME_MINUTES) + " минут.")


def reset_password_with_code(email, code, new_password, new_password2):
    email = email.strip().lower()
    user = get_user_by_email(email)
    if user is None:
        return False, "Пользователь с такой почтой не найден"

    if user["reset_code"] is None:
        return False, "Сначала запросите код восстановления"
    if not hmac.compare_digest(code.strip().encode(), user["reset_code"].encode()):
        failed = (user["reset_failed"] or 0) + 1
        if failed >= MAX_RESET_ATTEMPTS:
            run_change("UPDATE users SET reset_code = NULL, reset_expires = NULL, reset_failed = 0 WHERE id = ?", (user["id"],))
            return False, "Слишком много неверных попыток. Запросите новый код"
        run_change("UPDATE users SET reset_failed = ? WHERE id = ?", (failed, user["id"]))
        return False, "Неверный код"

    expires = datetime.strptime(user["reset_expires"], TIME_FORMAT)
    if datetime.now() > expires:
        return False, "Срок действия кода истёк"

    error = password_error(new_password)
    if error:
        return False, error
    if new_password != new_password2:
        return False, "Пароли не совпадают"

    new_salt = make_salt()
    new_hash = hash_password(new_password, new_salt)
    run_change(
        "UPDATE users SET password_hash = ?, salt = ?, reset_code = NULL, reset_expires = NULL, reset_failed = 0 WHERE id = ?",
        (new_hash, new_salt, user["id"]),
    )
    run_change("DELETE FROM login_attempts WHERE email = ?", (email,))
    return True, "Пароль изменён, теперь можно войти"


# ------------------------------------------------------------------ администрирование (права проверяются здесь, а не только в окне)
def is_admin(user_id):
    user = get_user_by_id(user_id)
    return user is not None and user["role"] == ROLE_ADMIN


def list_users():
    return run_select("SELECT id, name, email, phone, role FROM users ORDER BY id")


def _admin_count():
    return run_select("SELECT COUNT(*) FROM users WHERE role = ?", (ROLE_ADMIN,))[0][0]


def set_role(actor_id, user_id, role):
    if not is_admin(actor_id):
        return False, "Это действие доступно только администратору"
    if role not in ROLE_TITLES:
        return False, "Неизвестная роль"
    target = get_user_by_id(user_id)
    if target is None:
        return False, "Пользователь не найден"
    if target["role"] == ROLE_ADMIN and role != ROLE_ADMIN and _admin_count() <= 1:
        return False, "Нельзя снять права у единственного администратора"
    run_change("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
    return True, "Роль изменена"


def admin_reset_password(actor_id, user_id):
    """Задаёт временный пароль. Возвращает (пароль или None, сообщение)."""
    if not is_admin(actor_id):
        return None, "Это действие доступно только администратору"
    target = get_user_by_id(user_id)
    if target is None:
        return None, "Пользователь не найден"
    alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        temp = "".join(secrets.choice(alphabet) for _ in range(10))
        if password_error(temp) is None:
            break
    salt = make_salt()
    run_change("UPDATE users SET password_hash = ?, salt = ?, reset_code = NULL, reset_expires = NULL WHERE id = ?",
               (hash_password(temp, salt), salt, user_id))
    run_change("DELETE FROM login_attempts WHERE email = ?", (target["email"],))
    return temp, "Временный пароль задан"


def delete_user(actor_id, user_id):
    if not is_admin(actor_id):
        return False, "Это действие доступно только администратору"
    if actor_id == user_id:
        return False, "Нельзя удалить свою учётную запись"
    target = get_user_by_id(user_id)
    if target is None:
        return False, "Пользователь не найден"
    if target["role"] == ROLE_ADMIN and _admin_count() <= 1:
        return False, "Нельзя удалить единственного администратора"
    run_change("DELETE FROM users WHERE id = ?", (user_id,))
    return True, "Пользователь удалён"


def regenerate_invite_code(actor_id):
    if not is_admin(actor_id):
        return None, "Это действие доступно только администратору"
    code = make_invite_code()
    set_setting("invite_code", code)
    return code, "Новый код создан. Старый больше не действует."


def recent_logins(limit=100):
    return run_select("SELECT email, success, created_at FROM login_log ORDER BY id DESC LIMIT ?", (limit,))
