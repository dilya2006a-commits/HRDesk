"""Вход через Google для настольной программы (OAuth 2.0: loopback-адрес + PKCE).

Ключи читаются из client_secret.json (рядом с программой или в папке данных HRDesk).
Вход разрешён только тем, чья почта уже есть среди пользователей HRDesk."""
import base64
import glob
import hashlib
import json
import os
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

import auth
from database import DATA_DIR

_PROGRAM_DIR = os.path.dirname(os.path.abspath(__file__))
WAIT_SECONDS = 180


class GoogleAuthError(Exception):
    """Понятная ошибка, которую можно показать в окне входа."""


def find_client_file():
    for folder in (_PROGRAM_DIR, DATA_DIR):
        found = sorted(glob.glob(os.path.join(glob.escape(folder), "client_secret*.json")))
        if found:
            return found[0]
    return None


def load_client():
    path = find_client_file()
    if path is None:
        raise GoogleAuthError("Вход через Google не настроен: нет файла client_secret.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)["installed"]
        return {key: data[key] for key in ("client_id", "client_secret", "auth_uri", "token_uri")}
    except (OSError, ValueError, KeyError, TypeError):
        raise GoogleAuthError("Файл client_secret.json повреждён или это не Desktop-клиент")


def _ssl_context():
    """Защищённое соединение с проверкой сертификата.

    У Python с python.org на macOS свой список корневых сертификатов часто пуст,
    поэтому дополнительно берём certifi (если установлен) и системный файл macOS."""
    context = ssl.create_default_context()
    try:
        import certifi
        context.load_verify_locations(certifi.where())
    except (ImportError, OSError):
        pass
    if os.path.exists("/etc/ssl/cert.pem"):
        try:
            context.load_verify_locations("/etc/ssl/cert.pem")
        except OSError:
            pass
    return context


def _http_error_text(error):
    """Ответ Google с ошибкой: показываем код причины, а не общее «нет связи»."""
    try:
        data = json.load(error)
        reason = str(data.get("error", ""))
        details = str(data.get("error_description", ""))
    except (OSError, ValueError, AttributeError):
        reason, details = "", ""
    if reason == "invalid_client":
        return ("Google не принял ключи программы (invalid_client). "
                "Скачайте client_secret.json заново в Google Cloud Console")
    text = ": ".join(part for part in (reason, details) if part) or "код %s" % error.code
    return "Google отклонил вход (" + text + ")"


def _b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _wait_for_code(server, state, cancel):
    """Ждёт, пока браузер вернётся на локальный адрес. Запросы с чужим state игнорируются."""
    deadline = time.monotonic() + WAIT_SECONDS
    while server.answer is None:
        if cancel.is_set():
            raise GoogleAuthError("Вход через Google отменён")
        if time.monotonic() > deadline:
            raise GoogleAuthError("Время ожидания входа через Google истекло")
        server.handle_request()
    if "code" not in server.answer:
        raise GoogleAuthError("Вход через Google не выполнен")
    return server.answer["code"]


class _Handler(BaseHTTPRequestHandler):
    timeout = 5

    def do_GET(self):
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
        if query.get("state") != self.server.state:
            self.send_error(404)
            return
        self.server.answer = query
        message = ("Аккаунт выбран. Вернитесь в HRDesk: там завершится вход." if "code" in query
                   else "Вход отменён. Вернитесь в HRDesk.")
        page = ("<!doctype html><meta charset='utf-8'><title>HRDesk</title>"
                "<body style='margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;"
                "background:#10261a;color:#fff;font-family:-apple-system,sans-serif;text-align:center'>"
                "<div><h2 style='color:#e4f45a'>HRDesk</h2><p>" + message + "</p>"
                "<p style='opacity:.7'>Эту вкладку можно закрыть.</p></div>"
                "<script>history.replaceState(null,'','/');window.close()</script>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode("utf-8"))

    def log_message(self, *args):
        pass  # не печатаем код авторизации в консоль


def check_claims(claims, client_id, nonce):
    """Проверяет содержимое ID token и возвращает подтверждённую почту."""
    if claims.get("iss") not in ("accounts.google.com", "https://accounts.google.com"):
        raise GoogleAuthError("Ответ пришёл не от Google")
    if claims.get("aud") != client_id or claims.get("nonce") != nonce:
        raise GoogleAuthError("Ответ Google не относится к этому входу")
    if claims.get("exp", 0) < time.time():
        raise GoogleAuthError("Ответ Google устарел (проверьте время на компьютере)")
    if claims.get("email_verified") is not True or not claims.get("email"):
        raise GoogleAuthError("Почта Google не подтверждена")
    return claims["email"].lower()


def get_google_email(cancel):
    """Открывает браузер, ждёт входа и возвращает почту. Долгая операция: вызывать в фоне."""
    client = load_client()
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.timeout = 0.5
    server.state, server.answer = state, None
    try:
        redirect_uri = "http://127.0.0.1:%d" % server.server_port
        url = client["auth_uri"] + "?" + urllib.parse.urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect_uri,
            "response_type": "code", "scope": "openid email",
            "state": state, "nonce": nonce, "prompt": "select_account",
            "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()),
            "code_challenge_method": "S256",
        })
        if not webbrowser.open(url):
            raise GoogleAuthError("Не удалось открыть браузер")
        code = _wait_for_code(server, state, cancel)
    finally:
        server.server_close()

    body = urllib.parse.urlencode({
        "client_id": client["client_id"], "client_secret": client["client_secret"],
        "code": code, "code_verifier": verifier,
        "grant_type": "authorization_code", "redirect_uri": redirect_uri,
    }).encode()
    try:
        with urllib.request.urlopen(client["token_uri"], data=body, timeout=20,
                                    context=_ssl_context()) as response:
            token = json.load(response)["id_token"]
        # Токен получен напрямую от Google по HTTPS, поэтому проверяем только его поля
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except urllib.error.HTTPError as error:
        raise GoogleAuthError(_http_error_text(error))
    except (urllib.error.URLError, OSError) as error:
        reason = getattr(error, "reason", error)
        if isinstance(reason, ssl.SSLCertVerificationError):
            raise GoogleAuthError("Нет доверенных SSL-сертификатов. Выполните в Терминале: "
                                  "python3 -m pip install certifi")
        raise GoogleAuthError("Не удалось связаться с Google: " + str(reason))
    except (ValueError, KeyError, IndexError, TypeError):
        raise GoogleAuthError("Google прислал непонятный ответ. Попробуйте ещё раз")
    return check_claims(claims, client["client_id"], nonce)
