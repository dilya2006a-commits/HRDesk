"""Файлы к трудовым договорам (скан PDF, Word, фото). Хранятся в базе (таблица contract_files),
поэтому остаются вместе с ней и передаются в пакетах обмена данными. Окон здесь нет."""
import base64
import binascii
import os

from database import run_select, run_change

MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 МБ на файл
ALLOWED_EXTENSIONS = (".pdf", ".doc", ".docx", ".odt", ".rtf", ".jpg", ".jpeg", ".png")
FILE_FILTER = "Договор (*.pdf *.doc *.docx *.odt *.rtf *.jpg *.jpeg *.png)"


class ContractFileError(ValueError):
    """Понятная причина, по которой файл нельзя прикрепить."""


def clean_name(name):
    """Только имя файла без пути (защита от «../» в чужих пакетах)."""
    name = os.path.basename(str(name or "").replace("\\", "/")).strip()
    return name or "contract"


def check_file(name, data):
    name = clean_name(name)
    if not name.lower().endswith(ALLOWED_EXTENSIONS):
        raise ContractFileError("Файл «" + name + "»: допустимы PDF, Word (doc, docx), odt, rtf и фото (jpg, png)")
    if not data:
        raise ContractFileError("Файл «" + name + "» пустой")
    if len(data) > MAX_FILE_SIZE:
        raise ContractFileError("Файл «" + name + "» больше " + str(MAX_FILE_SIZE // (1024 * 1024)) + " МБ")
    return name


def store(conn, contract_id, name, data):
    """Сохраняет файл договора через уже открытое подключение (замена, если файл был)."""
    name = check_file(name, data)
    conn.execute("INSERT OR REPLACE INTO contract_files (contract_id, file_name, file_data, size) VALUES (?, ?, ?, ?)",
                 (contract_id, name, sqlite_blob(data), len(data)))
    return name


def sqlite_blob(data):
    return bytes(data)


def attach_path(contract_id, path):
    """Прикрепляет файл с диска к договору. Бросает ContractFileError с понятным текстом."""
    try:
        with open(path, "rb") as f:
            data = f.read(MAX_FILE_SIZE + 1)
    except OSError as error:
        raise ContractFileError("Не удалось прочитать файл: " + str(error))
    name = check_file(os.path.basename(path), data)
    run_change("INSERT OR REPLACE INTO contract_files (contract_id, file_name, file_data, size) VALUES (?, ?, ?, ?)",
               (contract_id, name, sqlite_blob(data), len(data)))
    return name


def get_file(contract_id):
    """(имя, байты) или None."""
    rows = run_select("SELECT file_name, file_data FROM contract_files WHERE contract_id = ?", (contract_id,))
    if not rows:
        return None
    return rows[0]["file_name"], bytes(rows[0]["file_data"])


def file_name_of(contract_id):
    rows = run_select("SELECT file_name FROM contract_files WHERE contract_id = ?", (contract_id,))
    return rows[0]["file_name"] if rows else None


def remove_file(contract_id):
    run_change("DELETE FROM contract_files WHERE contract_id = ?", (contract_id,))


def to_b64(data):
    return base64.b64encode(data).decode("ascii")


def from_b64(text):
    try:
        return base64.b64decode(str(text), validate=True)
    except (binascii.Error, ValueError):
        raise ContractFileError("файл в пакете повреждён")
