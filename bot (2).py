# -*- coding: utf-8 -*-
"""Бот знакомств 14+ · Улан-Удэ (aiogram 3). Запуск: START_BOT.bat"""
import asyncio
import html
import json
import logging
import random
import sqlite3
import time

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import (BotCommand, InputMediaPhoto, InputMediaVideo,
                           KeyboardButton, Message, ReplyKeyboardMarkup,
                           ReplyKeyboardRemove)

TOKEN = "9261412722:AAEXS53h0Zq7E1XoLjlRU2VxjSIXJfGwP70"
DEFAULT_CITY = "Улан-Удэ"
MIN_AGE = 14
MAX_AGE = 99
MAX_MEDIA = 3
MAX_VIDEO_SEC = 15

# Доступ к админ-панели (/admin)
ADMIN_IDS = [1681939493]
ADMIN_USERNAMES = []

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

# ---------------------------------------------------------------- БД
db = sqlite3.connect("bot.db")
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT, tg_name TEXT,
  name TEXT, age INTEGER, gender TEXT, looking TEXT,
  city TEXT, lat REAL, lon REAL, about TEXT,
  media TEXT, media_tmp TEXT,
  active INTEGER DEFAULT 0, state TEXT DEFAULT '', cur INTEGER,
  created INTEGER, banned INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS likes(
  id INTEGER PRIMARY KEY AUTOINCREMENT, from_id INTEGER, to_id INTEGER,
  msg TEXT, msg_type TEXT, status TEXT DEFAULT 'pending', ts INTEGER);
CREATE TABLE IF NOT EXISTS views(
  user_id INTEGER, target_id INTEGER, action TEXT, ts INTEGER,
  PRIMARY KEY(user_id, target_id));
""")
try:
    db.execute("ALTER TABLE users ADD COLUMN banned INTEGER DEFAULT 0")
    db.commit()
except sqlite3.OperationalError:
    pass
db.execute("UPDATE users SET city=?, lat=NULL, lon=NULL WHERE city IS NOT NULL AND city<>?",
           (DEFAULT_CITY, DEFAULT_CITY))
db.commit()


def get(uid):
    return db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def upd(uid, **kw):
    if not kw:
        return
    cols = ", ".join(f"{k}=?" for k in kw)
    db.execute(f"UPDATE users SET {cols} WHERE id=?", (*kw.values(), uid))
    db.commit()


def add_view(uid, tid, action):
    db.execute("INSERT OR REPLACE INTO views VALUES(?,?,?,?)", (uid, tid, action, int(time.time())))
    db.commit()


def pending_count(uid):
    return db.execute("SELECT COUNT(*) FROM likes WHERE to_id=? AND status='pending'", (uid,)).fetchone()[0]


def complete(u):
    return bool(u and u["name"] and u["age"] and u["gender"] and u["looking"] and u["media"]
                and json.loads(u["media"]))


def is_admin(uid, username=None):
    if uid in ADMIN_IDS:
        return True
    if username and username.lower().lstrip("@") in {a.lower().lstrip("@") for a in ADMIN_USERNAMES}:
        return True
    return False


# ---------------------------------------------------------------- утилиты
esc = html.escape
BROWSE_KB_ROW = ["❤️", "💌 / 📹", "👎", "💤"]


def kb(*rows):
    rows = [r for r in rows if r]
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=b) if isinstance(b, str) else b for b in row] for row in rows],
        resize_keyboard=True)


def age_ok(a, b):
    """Несовершеннолетние видят только сверстников 14–17 (разница до 2 лет), взрослые — только взрослых."""
    if a < 18 or b < 18:
        return a < 18 and b < 18 and abs(a - b) <= 2
    return True


def caption(u, viewer=None):
    header = f"<b>{esc(u['name'])}</b>, {u['age']}  ·  📍 {DEFAULT_CITY}"
    if u["about"]:
        return f"{header}\n\n<blockquote>{esc(u['about'])}</blockquote>"[:1024]
    return header[:1024]


def mention(u):
    if u["username"]:
        return f'<a href="https://t.me/{u["username"]}"><b>{esc(u["name"])}</b></a>'
    return f'<a href="tg://user?id={u["id"]}"><b>{esc(u["name"])}</b></a>'


def people(n):
    return "человеку" if n % 10 == 1 and n % 100 != 11 else "людям"


bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()


async def safe_send(chat_id, text, **kw):
    try:
        return await bot.send_message(chat_id, text, **kw)
    except Exception as e:
        log.warning("send to %s failed: %s", chat_id, e)


async def send_profile(chat_id, u, viewer=None, markup=None):
    media = json.loads(u["media"] or "[]")
    cap = caption(u, viewer)
    try:
        if not media:
            await bot.send_message(chat_id, cap, reply_markup=markup)
        elif len(media) == 1:
            m = media[0]
            if m["t"] == "video":
                await bot.send_video(chat_id, m["id"], caption=cap, reply_markup=markup)
            else:
                await bot.send_photo(chat_id, m["id"], caption=cap, reply_markup=markup)
        else:
            group = []
            for i, m in enumerate(media):
                c = cap if i == 0 else None
                group.append(InputMediaVideo(media=m["id"], caption=c) if m["t"] == "video"
                             else InputMediaPhoto(media=m["id"], caption=c))
            await bot.send_media_group(chat_id, group)
    except Exception as e:
        log.warning("send_profile to %s failed: %s", chat_id, e)


# ---------------------------------------------------------------- экраны
async def ask_age(u):
    upd(u["id"], state="reg_age")
    markup = kb([str(u["age"])]) if u["age"] else ReplyKeyboardRemove()
    await safe_send(
        u["id"],
        "<b>Шаг 1/5 · Возраст</b>\n\n"
        "Сколько тебе лет?\n"
        "<i>⚠️ Анкеты с недостоверным возрастом могут быть ограничены</i>",
        reply_markup=markup,
    )


async def ask_photo(u, edit=False):
    upd(u["id"], state="edit_photo" if edit else "reg_photo", media_tmp="[]")
    rows = []
    if u["media"] and json.loads(u["media"]):
        rows.append(["Оставить текущее"])
    rows.append(["Взять из моего профиля Telegram"])
    title = "🖼 <b>Обновление медиа</b>" if edit else "<b>Шаг 5/5 · Фото или видео</b>"
    await safe_send(
        u["id"],
        f"{title}\n\n"
        f"Пришли своё фото или запиши видео (до {MAX_VIDEO_SEC} сек), можно до {MAX_MEDIA} штук.\n"
        "Анкеты, где видно лицо, собирают больше лайков ❤️\n\n"
        "<i>❗ Чужие фото и картинки из интернета не подходят</i>",
        reply_markup=kb(*rows),
    )


async def show_my_profile(u):
    u = get(u["id"])
    upd(u["id"], state="menu")
    await safe_send(u["id"], "✨ <b>Твоя анкета</b>")
    await send_profile(u["id"], u)
    await safe_send(
        u["id"],
        "<b>Главное меню</b>\n"
        "<blockquote><b>1.</b> Смотреть анкеты\n"
        "<b>2.</b> Заполнить анкету заново\n"
        "<b>3.</b> Изменить фото / видео\n"
        "<b>4.</b> Изменить текст анкеты\n"
        "<b>5.</b> ⭐️ Premium — будь в топе</blockquote>",
        reply_markup=kb(["1 🚀", "2", "3", "4", "5 ⭐️"]),
    )


async def sleep_menu(u, pre=None):
    upd(u["id"], state="sleep_menu")
    n = pending_count(u["id"])
    first = (
        f"<b>1.</b> Показать <b>{n}</b> {'человека, которому' if people(n) == 'человеку' else 'людей, которым'} ты нравишься"
        if n else "<b>1.</b> Смотреть анкеты"
    )
    head = f"{pre}\n\n" if pre else ""
    text = (
        f"{head}<b>Пауза</b>\n"
        f"<blockquote>{first}\n"
        "<b>2.</b> Моя анкета\n"
        "<b>3.</b> Отключить анкету\n"
        "<b>4.</b> ⭐️ Premium — будь в топе</blockquote>"
    )
    await safe_send(u["id"], text, reply_markup=kb(["1 🚀", "2", "3", "4 ⭐️"]))


async def premium(u):
    await safe_send(
        u["id"],
        "⭐️ <b>Premium</b>\n\n"
        "<blockquote>• Твою анкету показывают чаще и выше остальных\n"
        "• Видно, кому ты понравился, без очереди</blockquote>\n\n"
        "<i>Premium скоро появится — следи за обновлениями!</i>",
    )


def find_candidate(u, exclude_cur=True):
    rows = db.execute("""
        SELECT * FROM users WHERE active=1 AND COALESCE(banned, 0)=0 AND id<>?
          AND id NOT IN (SELECT target_id FROM views WHERE user_id=?)
          AND id NOT IN (SELECT from_id FROM likes WHERE to_id=? AND status='pending')
    """, (u["id"], u["id"], u["id"])).fetchall()
    res = []
    for c in rows:
        if exclude_cur and u["cur"] and c["id"] == u["cur"]:
            continue
        if not complete(c):
            continue
        if u["looking"] not in ("any", c["gender"]) or c["looking"] not in ("any", u["gender"]):
            continue
        if not age_ok(u["age"], c["age"]):
            continue
        res.append(c)
    if not res:
        return None
    return random.choice(res)


async def browse(u, first=False):
    c = find_candidate(u, exclude_cur=True)
    if not c:
        # Все анкеты просмотрены — сбрасываем просмотры и крутим по новой в случайном порядке
        db.execute("DELETE FROM views WHERE user_id=?", (u["id"],))
        db.commit()
        c = find_candidate(u, exclude_cur=True)
        if not c:
            c = find_candidate(u, exclude_cur=False)
    if not c:
        await sleep_menu(u, "😔 Подходящих анкет пока нет. Загляни попозже — скоро появятся новые люди.")
        return
    upd(u["id"], state="browse", cur=c["id"])
    if first:
        await safe_send(u["id"], "✨🔍 <b>Поиск анкет · Улан-Удэ</b>", reply_markup=kb(BROWSE_KB_ROW))
    await send_profile(u["id"], c, viewer=u)


async def notify_like(t):
    t = get(t["id"])
    if not t or not t["active"] or t["banned"]:
        return
    n = pending_count(t["id"])
    verb = "понравилась" if t["gender"] == "f" else "понравился"
    who = "его" if n == 1 else "их"
    text = (
        f"💌 Ты {verb} <b>{n} {people(n)}</b>, показать {who}?\n\n"
        "<blockquote><b>1.</b> Показать\n<b>2.</b> Не сейчас</blockquote>"
    )
    if t["state"] in ("menu", "sleep_menu", "browse", "likes_prompt"):
        upd(t["id"], state="likes_prompt")
        await safe_send(t["id"], text, reply_markup=kb(["1 👍", "2 💤"]))
    else:
        await safe_send(t["id"], f"💌 Ты {verb} <b>{n} {people(n)}</b>! Посмотреть можно в меню.")


async def match(a, b):
    """a — тот, кто ответил взаимностью; b — тот, кто лайкнул первым."""
    await safe_send(
        a["id"],
        f"🎉 <b>Взаимная симпатия!</b>\n"
        f"Надеюсь, хорошо проведёте время 😉\n\n"
        f"👉 Начинай общаться: {mention(b)}",
    )
    await safe_send(
        b["id"],
        f"🎉 <b>Есть взаимная симпатия!</b>\n\n"
        f"👉 Начинай общаться: {mention(a)}",
    )
    await send_profile(b["id"], a, viewer=b)


async def do_like(u, t, msg=None, msg_type=None):
    add_view(u["id"], t["id"], "like")
    back = db.execute("SELECT id FROM likes WHERE from_id=? AND to_id=? AND status='pending'",
                      (t["id"], u["id"])).fetchone()
    if back:
        db.execute("UPDATE likes SET status='seen' WHERE id=?", (back["id"],))
        db.commit()
        await match(u, t)
        return
    if db.execute("SELECT 1 FROM likes WHERE from_id=? AND to_id=?", (u["id"], t["id"])).fetchone():
        return
    db.execute("INSERT INTO likes(from_id,to_id,msg,msg_type,ts) VALUES(?,?,?,?,?)",
               (u["id"], t["id"], msg, msg_type, int(time.time())))
    db.commit()
    await notify_like(t)


async def show_likes(u):
    while True:
        lk = db.execute("SELECT * FROM likes WHERE to_id=? AND status='pending' ORDER BY id LIMIT 1",
                        (u["id"],)).fetchone()
        if not lk:
            await safe_send(u["id"], "✨ Это все, кому ты понравился. Продолжаем смотреть анкеты 👇")
            await browse(get(u["id"]), first=True)
            return
        liker = get(lk["from_id"])
        if liker and liker["active"] and not liker["banned"] and complete(liker):
            break
        db.execute("UPDATE likes SET status='seen' WHERE id=?", (lk["id"],))
        db.commit()
    upd(u["id"], state="likes_view", cur=liker["id"])
    await safe_send(u["id"], "💌 <b>Кому-то понравилась твоя анкета:</b>", reply_markup=kb(["❤️", "👎", "💤"]))
    await send_profile(u["id"], liker, viewer=u)
    try:
        if lk["msg_type"] == "text":
            await bot.send_message(u["id"], f"💌 <b>Сообщение для тебя:</b>\n<blockquote>{esc(lk['msg'])}</blockquote>")
        elif lk["msg_type"] == "video_note":
            await bot.send_message(u["id"], "💌 <b>Видео для тебя:</b>")
            await bot.send_video_note(u["id"], lk["msg"])
        elif lk["msg_type"] == "video":
            await bot.send_video(u["id"], lk["msg"], caption="💌 Видео для тебя")
        elif lk["msg_type"] == "voice":
            await bot.send_voice(u["id"], lk["msg"], caption="💌 Голосовое для тебя")
    except Exception as e:
        log.warning("like msg failed: %s", e)


async def finish_photo(u, media, edit):
    upd(u["id"], media=json.dumps(media), media_tmp="[]", city=DEFAULT_CITY)
    u = get(u["id"])
    if edit:
        await show_my_profile(u)
        return
    upd(u["id"], state="reg_confirm")
    await safe_send(u["id"], "✨ <b>Так выглядит твоя анкета:</b>")
    await send_profile(u["id"], u)
    await safe_send(u["id"], "Всё верно?", reply_markup=kb(["Да ✅", "Изменить анкету ✏️"]))


# ---------------------------------------------------------------- админ-панель
ADMIN_KB = kb(
    ["📊 Статистика", "📢 Рассылка"],
    ["🔍 Найти юзера", "📋 Последние анкеты"],
    ["🔙 Выйти из админки"],
)


async def admin_menu(uid):
    upd(uid, state="admin_menu")
    await safe_send(
        uid,
        "🛡 <b>Админ-панель</b>\n\n"
        "<blockquote>Выбери нужное действие на клавиатуре ниже.</blockquote>",
        reply_markup=ADMIN_KB,
    )


async def admin_stats(uid):
    now = int(time.time())
    total = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    active = db.execute("SELECT COUNT(*) FROM users WHERE active=1 AND COALESCE(banned,0)=0").fetchone()[0]
    banned = db.execute("SELECT COUNT(*) FROM users WHERE COALESCE(banned,0)=1").fetchone()[0]
    new_24h = db.execute("SELECT COUNT(*) FROM users WHERE created>=?", (now - 86400,)).fetchone()[0]
    likes_all = db.execute("SELECT COUNT(*) FROM likes").fetchone()[0]
    likes_pend = db.execute("SELECT COUNT(*) FROM likes WHERE status='pending'").fetchone()[0]
    girls = db.execute("SELECT COUNT(*) FROM users WHERE gender='f' AND active=1").fetchone()[0]
    boys = db.execute("SELECT COUNT(*) FROM users WHERE gender='m' AND active=1").fetchone()[0]

    await safe_send(
        uid,
        "📊 <b>Статистика бота</b>\n\n"
        f"<blockquote>👥 Всего пользователей: <b>{total}</b>\n"
        f"🟢 Активных анкет: <b>{active}</b> (👩 {girls} · 👨 {boys})\n"
        f"🆕 Новых за 24ч: <b>{new_24h}</b>\n"
        f"🚫 Забанено: <b>{banned}</b>\n"
        f"❤️ Всего лайков: <b>{likes_all}</b> (ожидают: {likes_pend})</blockquote>",
        reply_markup=ADMIN_KB,
    )


async def admin_recent(uid):
    rows = db.execute("SELECT * FROM users ORDER BY created DESC LIMIT 10").fetchall()
    if not rows:
        return await safe_send(uid, "Пользователей пока нет.", reply_markup=ADMIN_KB)
    lines = []
    for r in rows:
        st = "🚫" if r["banned"] else ("🟢" if r["active"] else "⚪️")
        uname = f"@{r['username']}" if r["username"] else "без username"
        name = esc(r["name"] or r["tg_name"] or "—")
        age = r["age"] or "?"
        lines.append(f"{st} <code>{r['id']}</code> · <b>{name}</b>, {age} ({uname})")
    await safe_send(
        uid,
        "📋 <b>Последние 10 пользователей</b>\n\n" + "\n".join(lines),
        reply_markup=ADMIN_KB,
    )


async def admin_show_user(uid, target):
    upd(uid, state="admin_user_action", cur=target["id"])
    status = "🚫 Забанен" if target["banned"] else ("🟢 Активен" if target["active"] else "⚪️ Неактивен")
    uname = f"@{target['username']}" if target["username"] else "—"
    ban_btn = "✅ Разбанить" if target["banned"] else "🚫 Забанить"
    await safe_send(
        uid,
        f"👤 <b>Пользователь</b>\n\n"
        f"<blockquote>ID: <code>{target['id']}</code>\n"
        f"Username: {esc(uname)}\n"
        f"Имя: <b>{esc(target['name'] or '—')}</b>\n"
        f"Возраст: {target['age'] or '—'} · 📍 {DEFAULT_CITY}\n"
        f"Статус: {status}</blockquote>",
        reply_markup=kb([ban_btn, "🗑 Удалить анкету"], ["⬅️ В админку"]),
    )


async def st_admin_menu(u, m, t, key):
    if t == "📊 Статистика":
        await admin_stats(u["id"])
    elif t == "📢 Рассылка":
        upd(u["id"], state="admin_broadcast")
        await safe_send(
            u["id"],
            "📢 <b>Рассылка</b>\n\n"
            "Отправь сообщение (текст, фото или видео), которое нужно разослать всем пользователям.",
            reply_markup=kb(["⬅️ В админку"]),
        )
    elif t == "🔍 Найти юзера":
        upd(u["id"], state="admin_find")
        await safe_send(
            u["id"],
            "🔍 <b>Поиск пользователя</b>\n\nВведи Telegram ID или @username:",
            reply_markup=kb(["⬅️ В админку"]),
        )
    elif t == "📋 Последние анкеты":
        await admin_recent(u["id"])
    elif t == "🔙 Выйти из админки":
        if complete(u):
            await show_my_profile(u)
        else:
            await ask_age(u)
    else:
        await safe_send(u["id"], "Выбери пункт в меню админки.", reply_markup=ADMIN_KB)


async def st_admin_broadcast(u, m, t, key):
    if t == "⬅️ В админку":
        return await admin_menu(u["id"])
    users = db.execute("SELECT id FROM users WHERE COALESCE(banned,0)=0").fetchall()
    await safe_send(u["id"], f"⏳ Начинаю рассылку для <b>{len(users)}</b> пользователей...")
    ok, fail = 0, 0
    for row in users:
        try:
            await bot.copy_message(row["id"], m.chat.id, m.message_id)
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.04)
    upd(u["id"], state="admin_menu")
    await safe_send(
        u["id"],
        f"✅ <b>Рассылка завершена</b>\n\n"
        f"<blockquote>Доставлено: <b>{ok}</b>\nОшибок: <b>{fail}</b></blockquote>",
        reply_markup=ADMIN_KB,
    )


async def st_admin_find(u, m, t, key):
    if t == "⬅️ В админку":
        return await admin_menu(u["id"])
    q = t.strip().lstrip("@")
    if q.isdigit():
        target = db.execute("SELECT * FROM users WHERE id=?", (int(q),)).fetchone()
    else:
        target = db.execute("SELECT * FROM users WHERE LOWER(username)=LOWER(?)", (q,)).fetchone()
    if not target:
        return await safe_send(u["id"], "❌ Пользователь не найден. Попробуй другой ID или @username.")
    await admin_show_user(u["id"], target)


async def st_admin_user_action(u, m, t, key):
    if t == "⬅️ В админку":
        return await admin_menu(u["id"])
    target = get(u["cur"]) if u["cur"] else None
    if not target:
        return await admin_menu(u["id"])
    if t == "🚫 Забанить":
        upd(target["id"], banned=1, active=0)
        await safe_send(u["id"], f"🚫 Пользователь <code>{target['id']}</code> забанен.")
        await admin_show_user(u["id"], get(target["id"]))
    elif t == "✅ Разбанить":
        upd(target["id"], banned=0)
        await safe_send(u["id"], f"✅ Пользователь <code>{target['id']}</code> разбанен.")
        await admin_show_user(u["id"], get(target["id"]))
    elif t == "🗑 Удалить анкету":
        upd(target["id"], name=None, age=None, gender=None, looking=None,
            city=DEFAULT_CITY, lat=None, lon=None, about=None, media=None, active=0, state="")
        await safe_send(u["id"], f"🗑 Анкета пользователя <code>{target['id']}</code> очищена.")
        await admin_show_user(u["id"], get(target["id"]))
    else:
        await safe_send(u["id"], "Выбери действие кнопкой ниже.")


# ---------------------------------------------------------------- обработчики состояний
NO_OPTION = "⚠️ Нет такого варианта ответа — выбери кнопку ниже."


async def st_reg_age(u, m, t, key):
    if not t.isdigit():
        return await safe_send(u["id"], "Укажи правильный возраст — только цифры.")
    age = int(t)
    if age < MIN_AGE:
        return await safe_send(u["id"], f"Бот доступен только с {MIN_AGE} лет 🙁")
    if age > MAX_AGE:
        return await safe_send(u["id"], "Укажи правильный возраст — только цифры.")
    upd(u["id"], age=age, state="reg_gender")
    await safe_send(
        u["id"],
        "<b>Шаг 2/5 · Пол</b>\n\nТеперь определимся с полом:",
        reply_markup=kb(["Я девушка 👩", "Я парень 👨"]),
    )


async def st_reg_gender(u, m, t, key):
    g = None
    if t.startswith("Я девушка"):
        g = "f"
    elif t.startswith("Я парень"):
        g = "m"
    if not g:
        return await safe_send(u["id"], NO_OPTION)
    upd(u["id"], gender=g, state="reg_looking")
    await safe_send(
        u["id"],
        "<b>Шаг 3/5 · Кого ищем</b>\n\nКого тебе показывать?",
        reply_markup=kb(["Девушки 👩", "Парни 👨", "Все равно ✨"]),
    )


async def st_reg_looking(u, m, t, key):
    lk = None
    if t.startswith("Девушки"):
        lk = "f"
    elif t.startswith("Парни"):
        lk = "m"
    elif t.startswith("Все равно"):
        lk = "any"
    if not lk:
        return await safe_send(u["id"], NO_OPTION)
    upd(u["id"], looking=lk, city=DEFAULT_CITY, lat=None, lon=None)
    await ask_name(u)


async def st_reg_city(u, m, t, key):
    upd(u["id"], city=DEFAULT_CITY, lat=None, lon=None)
    await ask_name(u)


async def ask_name(u):
    u = get(u["id"])
    upd(u["id"], state="reg_name")
    opts = []
    for n in (u["name"], u["tg_name"]):
        if n and n not in opts:
            opts.append(n[:40])
    await safe_send(
        u["id"],
        "<b>Шаг 4/5 · Имя</b>\n\nКак мне тебя называть?",
        reply_markup=kb(*[[o] for o in opts]) if opts else ReplyKeyboardRemove(),
    )


async def st_reg_name(u, m, t, key):
    if not t or len(t) > 40 or t.startswith("/"):
        return await safe_send(u["id"], "Имя должно быть от 1 до 40 символов.")
    upd(u["id"], name=t, state="reg_about")
    rows = [["Пропустить"]]
    if u["about"]:
        rows.append(["Оставить текущий текст"])
    await safe_send(
        u["id"],
        "✍️ <b>О себе</b>\n\n"
        "Расскажи немного о себе и кого хочешь найти — это поможет лучше подобрать компанию.",
        reply_markup=kb(*rows),
    )


async def st_reg_about(u, m, t, key, edit=False):
    if t == "Пропустить":
        upd(u["id"], about="")
    elif t == "Оставить текущий текст" and u["about"]:
        pass
    elif t:
        if len(t) > 900:
            return await safe_send(u["id"], "Слишком длинный текст, максимум 900 символов.")
        upd(u["id"], about=t)
    else:
        return await safe_send(u["id"], "Напиши текст анкеты.")
    if edit:
        return await show_my_profile(u)
    await ask_photo(get(u["id"]))


async def st_edit_about(u, m, t, key):
    await st_reg_about(u, m, t, key, edit=True)


async def st_photo(u, m, t, key):
    edit = u["state"] == "edit_photo"
    cur = json.loads(u["media"] or "[]")
    tmp = json.loads(u["media_tmp"] or "[]")
    if t == "Оставить текущее" and cur:
        return await finish_photo(u, cur, edit)
    if t == "Взять из моего профиля Telegram":
        try:
            ph = await bot.get_user_profile_photos(u["id"], limit=1)
        except Exception:
            ph = None
        if not ph or not ph.photos:
            return await safe_send(u["id"], "Не нашёл фото в твоём профиле (или оно скрыто настройками). Пришли фото сюда.")
        return await finish_photo(u, [{"t": "photo", "id": ph.photos[0][-1].file_id}], edit)
    if t == "Это все, сохранить фото" and tmp:
        return await finish_photo(u, tmp, edit)
    if m.photo:
        tmp.append({"t": "photo", "id": m.photo[-1].file_id})
    elif m.video:
        if (m.video.duration or 0) > MAX_VIDEO_SEC:
            return await safe_send(u["id"], f"Видео должно быть не длиннее {MAX_VIDEO_SEC} сек.")
        tmp.append({"t": "video", "id": m.video.file_id})
    else:
        return await safe_send(u["id"], "Пришли фото или видео.")
    if len(tmp) >= MAX_MEDIA:
        return await finish_photo(u, tmp, edit)
    upd(u["id"], media_tmp=json.dumps(tmp))
    await safe_send(
        u["id"],
        f"✅ Медиа добавлено — <b>{len(tmp)} из {MAX_MEDIA}</b>. Ещё одно?",
        reply_markup=kb(["Это все, сохранить фото"]),
    )


async def st_reg_confirm(u, m, t, key):
    if t.startswith("Да"):
        upd(u["id"], active=1)
        return await browse(get(u["id"]), first=True)
    if t.startswith("Изменить анкету"):
        return await ask_age(u)
    await safe_send(u["id"], NO_OPTION)


async def st_menu(u, m, t, key):
    if key == "1":
        await browse(u, first=True)
    elif key == "2":
        await ask_age(u)
    elif key == "3":
        await ask_photo(u, edit=True)
    elif key == "4":
        upd(u["id"], state="edit_about")
        rows = [["Оставить текущий текст"]] if u["about"] else [["Пропустить"]]
        await safe_send(
            u["id"],
            "✍️ <b>Изменение описания</b>\n\nРасскажи о себе и кого хочешь найти:",
            reply_markup=kb(*rows),
        )
    elif key == "5":
        await premium(u)
    else:
        await safe_send(u["id"], NO_OPTION)


async def st_sleep_menu(u, m, t, key):
    if key == "1":
        if pending_count(u["id"]):
            await show_likes(u)
        else:
            await browse(u, first=True)
    elif key == "2":
        await show_my_profile(u)
    elif key == "3":
        upd(u["id"], state="deact_confirm")
        await safe_send(
            u["id"],
            "⚠️ Так ты не узнаешь, что кому-то нравишься…\nТочно хочешь отключить анкету?\n\n"
            "<blockquote><b>1.</b> Да, отключить анкету\n<b>2.</b> Нет, вернуться назад</blockquote>",
            reply_markup=kb(["1", "2"]),
        )
    elif key == "4":
        await premium(u)
    else:
        await safe_send(u["id"], NO_OPTION)


async def st_deact_confirm(u, m, t, key):
    if key == "1":
        upd(u["id"], active=0, state="inactive")
        await safe_send(
            u["id"],
            "💤 <b>Анкета отключена.</b>\nНадеюсь, ты нашёл кого-то классного 🙌\n\n"
            "Захочешь вернуться — жми кнопку ниже.",
            reply_markup=kb(["Смотреть анкеты 🚀"]),
        )
    elif key == "2":
        await sleep_menu(u)
    else:
        await safe_send(u["id"], NO_OPTION)


async def st_inactive(u, m, t, key):
    upd(u["id"], active=1)
    await browse(get(u["id"]), first=True)


async def st_browse(u, m, t, key):
    target = get(u["cur"]) if u["cur"] else None
    if t == "💤":
        return await sleep_menu(u, "💤 Подождём, пока кто-нибудь увидит твою анкету.")
    if not target:
        return await browse(u, first=True)
    if t == "❤️":
        await do_like(u, target)
        await browse(get(u["id"]))
    elif t.startswith("💌"):
        upd(u["id"], state="write_msg")
        await safe_send(
            u["id"],
            f"💌 Напиши сообщение для этого пользователя или запиши короткое видео (до {MAX_VIDEO_SEC} сек):",
            reply_markup=kb(["Вернуться назад"]),
        )
    elif t == "👎":
        add_view(u["id"], target["id"], "dislike")
        await browse(u)
    else:
        await safe_send(u["id"], NO_OPTION)


async def st_write_msg(u, m, t, key):
    target = get(u["cur"]) if u["cur"] else None
    if t == "Вернуться назад" or not target:
        upd(u["id"], state="browse")
        if not target:
            return await browse(u, first=True)
        await safe_send(u["id"], "✨🔍", reply_markup=kb(BROWSE_KB_ROW))
        return await send_profile(u["id"], target, viewer=u)
    if m.video_note:
        msg, mt = m.video_note.file_id, "video_note"
    elif m.video:
        if (m.video.duration or 0) > MAX_VIDEO_SEC:
            return await safe_send(u["id"], f"Видео должно быть не длиннее {MAX_VIDEO_SEC} сек.")
        msg, mt = m.video.file_id, "video"
    elif m.voice:
        msg, mt = m.voice.file_id, "voice"
    elif t:
        if len(t) > 500:
            return await safe_send(u["id"], "Слишком длинное сообщение, максимум 500 символов.")
        msg, mt = t, "text"
    else:
        return await safe_send(u["id"], "Пришли текст, голосовое или видео.")
    await do_like(u, target, msg, mt)
    await safe_send(u["id"], "💌 Лайк с сообщением отправлен, ждём ответа!", reply_markup=kb(BROWSE_KB_ROW))
    await browse(get(u["id"]))


async def st_likes_prompt(u, m, t, key):
    if key == "1":
        await show_likes(u)
    elif key == "2":
        await sleep_menu(u)
    else:
        await safe_send(u["id"], NO_OPTION)


async def st_likes_view(u, m, t, key):
    liker = get(u["cur"]) if u["cur"] else None
    if t == "💤":
        return await sleep_menu(u)
    if not liker:
        return await show_likes(u)
    if t == "❤️":
        db.execute("UPDATE likes SET status='seen' WHERE from_id=? AND to_id=?", (liker["id"], u["id"]))
        db.commit()
        add_view(u["id"], liker["id"], "like")
        await match(u, liker)
        await show_likes(get(u["id"]))
    elif t == "👎":
        db.execute("UPDATE likes SET status='seen' WHERE from_id=? AND to_id=?", (liker["id"], u["id"]))
        db.commit()
        add_view(u["id"], liker["id"], "dislike")
        await show_likes(u)
    else:
        await safe_send(u["id"], NO_OPTION)


STATES = {
    "reg_age": st_reg_age, "reg_gender": st_reg_gender, "reg_looking": st_reg_looking,
    "reg_city": st_reg_city, "reg_name": st_reg_name, "reg_about": st_reg_about,
    "reg_photo": st_photo, "edit_photo": st_photo, "edit_about": st_edit_about,
    "reg_confirm": st_reg_confirm, "menu": st_menu, "sleep_menu": st_sleep_menu,
    "deact_confirm": st_deact_confirm, "inactive": st_inactive, "browse": st_browse,
    "write_msg": st_write_msg, "likes_prompt": st_likes_prompt, "likes_view": st_likes_view,
    "admin_menu": st_admin_menu, "admin_broadcast": st_admin_broadcast,
    "admin_find": st_admin_find, "admin_user_action": st_admin_user_action,
}


@dp.message()
async def on_message(m: Message):
    if m.chat.type != "private" or not m.from_user:
        return
    uid = m.from_user.id
    if not get(uid):
        db.execute("INSERT INTO users(id, city, created) VALUES(?,?,?)",
                   (uid, DEFAULT_CITY, int(time.time())))
        db.commit()
    upd(uid, username=m.from_user.username, tg_name=m.from_user.first_name)
    u = get(uid)
    t = (m.text or m.caption or "").strip() if not (m.photo or m.video) else (m.text or "").strip()
    key = t.split()[0] if t else ""
    admin = is_admin(uid, m.from_user.username)

    try:
        if t == "/myid":
            return await safe_send(uid, f"🆔 Твой Telegram ID: <code>{uid}</code>")

        if u["banned"] and not admin:
            return await safe_send(uid, "⛔️ Твой аккаунт заблокирован администратором.")

        if t == "/admin":
            if not admin:
                return await safe_send(uid, "⛔️ Нет доступа.")
            return await admin_menu(uid)

        if t in ("/start", "/myprofile"):
            if complete(u):
                if not u["active"]:
                    upd(uid, active=1)
                return await show_my_profile(u)
            await safe_send(
                uid,
                "👋 <b>Привет!</b>\n\n"
                f"Я помогу найти друзей или вторую половинку в городе <b>{DEFAULT_CITY}</b>.\n"
                "Давай заполним анкету — это займёт меньше минуты ✨",
            )
            return await ask_age(u)

        handler = STATES.get(u["state"] or "")
        if not handler:
            if complete(u):
                return await show_my_profile(u)
            return await ask_age(u)
        await handler(u, m, t, key)
    except Exception:
        log.exception("handler error")
        await safe_send(uid, "Что-то пошло не так 😕 Нажми /start")


async def main():
    await bot.delete_webhook(drop_pending_updates=False)
    await bot.set_my_commands([
        BotCommand(command="start", description="Начать / моя анкета"),
        BotCommand(command="myprofile", description="Моя анкета"),
        BotCommand(command="admin", description="Админ-панель"),
    ])
    me = await bot.get_me()
    log.info("Бот запущен: @%s  (закрой окно, чтобы остановить)", me.username)
    await dp.start_polling(bot, handle_as_tasks=False)


if __name__ == "__main__":
    asyncio.run(main())
