"""Встроенная почта-отправитель HRDesk.

Через этот ящик программа сама отправляет коды восстановления пароля и файлы обмена данными,
поэтому администратору ничего настраивать не нужно.

ЗАПОЛНИТЕ ОДИН РАЗ (или задайте переменные окружения HRDESK_SMTP_USER / HRDESK_SMTP_PASSWORD):
  SMTP_USER     - адрес почты, с которой уходят письма, например hrdesk.service@gmail.com
  SMTP_PASSWORD - для Gmail это «пароль приложения» (16 символов), а не обычный пароль:
                  Аккаунт Google -> Безопасность -> Двухэтапная аутентификация -> Пароли приложений
"""
import os

SMTP_HOST = os.environ.get("HRDESK_SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = os.environ.get("HRDESK_SMTP_PORT", "587")
SMTP_USER = os.environ.get("HRDESK_SMTP_USER", "dilya2006a@gmail.com")
SMTP_PASSWORD = os.environ.get("HRDESK_SMTP_PASSWORD", "")
SMTP_FROM = os.environ.get("HRDESK_SMTP_FROM", "")        # необязательно, по умолчанию = SMTP_USER
