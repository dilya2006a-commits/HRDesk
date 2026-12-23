"""История переписки с AI-помощником: хранится в базе отдельно для каждого пользователя."""
from database import run_select, run_change

HISTORY_FOR_MODEL = 10  # сколько последних реплик отправлять модели


def _uid(user_id):
    return user_id or 0


def make_title(text):
    text = " ".join(text.split())
    return text if len(text) <= 40 else text[:39].rstrip() + "…"


def create_chat(user_id, first_question):
    return run_change("INSERT INTO ai_chats (user_id, title) VALUES (?, ?)",
                      (_uid(user_id), make_title(first_question) or "Новый чат"))


def _adopt_old_messages(user_id):
    """Переписка, сохранённая до появления списка чатов, становится отдельным чатом."""
    rows = run_select("SELECT content FROM ai_chat WHERE user_id = ? AND chat_id IS NULL ORDER BY id LIMIT 1",
                      (_uid(user_id),))
    if rows:
        chat_id = create_chat(user_id, rows[0]["content"])
        run_change("UPDATE ai_chat SET chat_id = ? WHERE user_id = ? AND chat_id IS NULL", (chat_id, _uid(user_id)))


def list_chats(user_id):
    """Чаты пользователя, свежие сверху: список {"id", "title", "updated_at"}."""
    _adopt_old_messages(user_id)
    rows = run_select("SELECT id, title, updated_at FROM ai_chats WHERE user_id = ? ORDER BY updated_at DESC, id DESC",
                      (_uid(user_id),))
    return [{"id": r["id"], "title": r["title"], "updated_at": r["updated_at"]} for r in rows]


def rename_chat(chat_id, title):
    run_change("UPDATE ai_chats SET title = ? WHERE id = ?", (make_title(title), chat_id))


def delete_chat(chat_id):
    run_change("DELETE FROM ai_chat WHERE chat_id = ?", (chat_id,))
    run_change("DELETE FROM ai_chats WHERE id = ?", (chat_id,))


def add_message(user_id, role, content, chat_id=None):
    if chat_id is not None:
        run_change("UPDATE ai_chats SET updated_at = datetime('now', 'localtime') WHERE id = ?", (chat_id,))
    return run_change("INSERT INTO ai_chat (user_id, role, content, chat_id) VALUES (?, ?, ?, ?)",
                      (_uid(user_id), role, content, chat_id))


def load_messages(user_id, limit=100, chat_id=None):
    """Последние сообщения по порядку (старые сверху): список {"id", "role", "content"}.
    Без chat_id - все сообщения пользователя."""
    sql = "SELECT id, role, content FROM ai_chat WHERE user_id = ?"
    params = [_uid(user_id)]
    if chat_id is not None:
        sql += " AND chat_id = ?"
        params.append(chat_id)
    rows = run_select(sql + " ORDER BY id DESC LIMIT ?", tuple(params + [limit]))
    return [{"id": r["id"], "role": r["role"], "content": r["content"]} for r in reversed(rows)]


def delete_message(message_id):
    run_change("DELETE FROM ai_chat WHERE id = ?", (message_id,))


def clear(user_id):
    run_change("DELETE FROM ai_chat WHERE user_id = ?", (_uid(user_id),))
    run_change("DELETE FROM ai_chats WHERE user_id = ?", (_uid(user_id),))


def history_for_model(user_id, limit=HISTORY_FOR_MODEL, chat_id=None):
    """Реплики для модели: роли чередуются, начинаются с вопроса и заканчиваются ответом
    (этого требуют сервисы, поэтому обрезаем «хвосты»)."""
    turns = load_messages(user_id, limit, chat_id)
    while turns and turns[0]["role"] != "user":
        turns.pop(0)
    while turns and turns[-1]["role"] != "assistant":
        turns.pop()
    cleaned = []
    for turn in turns:
        if cleaned and cleaned[-1]["role"] == turn["role"]:
            cleaned[-1] = turn  # две подряд от одного автора - оставляем последнюю
        else:
            cleaned.append(turn)
    return [{"role": t["role"], "content": t["content"]} for t in cleaned]
