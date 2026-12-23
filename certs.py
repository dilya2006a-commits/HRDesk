"""Корневые SSL-сертификаты для всей программы (нужно в основном на macOS).

У Python с python.org список сертификатов часто пуст, и любой запрос по HTTPS
падает с CERTIFICATE_VERIFY_FAILED. Проверку сертификатов не отключаем, а указываем, где их взять."""
import os
import ssl
import sys


def setup_certificates():
    if os.environ.get("SSL_CERT_FILE"):
        return   # пользователь уже настроил свой файл
    paths = ssl.get_default_verify_paths()
    if sys.platform != "darwin" and paths.cafile:
        return
    try:
        import certifi
        os.environ["SSL_CERT_FILE"] = certifi.where()
    except ImportError:
        if os.path.exists("/etc/ssl/cert.pem"):   # системный файл macOS
            os.environ["SSL_CERT_FILE"] = "/etc/ssl/cert.pem"
