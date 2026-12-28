# -*- coding: utf-8 -*-
"""dwin · aiogram 3. База bot.db рядом с этим файлом.
На хостинге с пересозданием контейнеров укажите BOT_DATA_DIR на постоянном диске.
При обновлении заменяйте только .py. Для восстановления остановите бот и
поместите проверенную копию bot.db в папку данных, сохранив прежнюю базу отдельно.
"""
import base64, io, zipfile, re, unicodedata
from aiogram.types import BufferedInputFile, InputSticker
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter

SYMBOLS = "📊 🔊 🔗 🕒 ✅ 🚀 💼 💎 ❤️ 📱 👤 📄 🖱 🌍 💡 💬 💳 👛 🚩 ⚙️ ⚠️ ✍️ 🔖 🤖 📋 🛡 🔄 📷 🎮 ⭐ 🔑 ▶️ 📨 💻 🎁 ❌ ➕ 💰 ✨ 📈 ❓ 👥 📚 🔓 📶 🎓 🔒 🔥 🔍 🎧 ♾️ ⬅️ ➡️ ⏸️ 🗑 👁 ✈️ 🏆 🔇 🐦 📡 🔌 🎥".split()
icons = {}
install_task = None
ALIASES = dict(zip(SYMBOLS,range(63)))
ALIASES.update({"💌":32,"⭐️":29,"💤":53,"📹":62,"🎉":34,"👋":10,"📍":18,"👉":52,"🆔":16,
                "🆕":36,"📒":42,"📢":1,"👎":35,"👍":4,"👨":10,"👩":41,"👇":12,"🔙":51,
                "🚫":46,"⛔":46,"🟢":4,"⚪":53,"⏳":3,"✏":21,"❗":20,"😕":40,"😔":40,
                "🙁":20,"🙌":38,"😉":38,"🖼":27,"💾":11,"📥":11,"🛠":19})
SYMBOL_MAP={k.rstrip("\ufe0f"):v for k,v in ALIASES.items()}
ICONS_RE=re.compile("(?:"+"|".join(map(re.escape,SYMBOL_MAP))+")\ufe0f?")

def decorate(text):
    if not icons:
        return text
    if not ICONS_RE.search(text):
        text="💬 "+text
    def replace(m):
        i=SYMBOL_MAP[m[0].rstrip("\ufe0f")]
        return f'<tg-emoji emoji-id="{icons[i]}">{SYMBOLS[i]}</tg-emoji>'
    # Не меняем ссылки, HTML-разметку и фрагменты кода.
    parts=re.split(r"(<code>.*?</code>|<pre>.*?</pre>|<[^>]+>)",text,flags=re.S)
    for i in range(0,len(parts),2):
        parts[i]=ICONS_RE.sub(replace,parts[i])
    return "".join(parts)

async def with_caption(method,chat,media,caption):
    if icons:
        try:
            return await method(chat,media,caption=decorate(caption))
        except TelegramBadRequest:
            pass
    return await method(chat,media,caption=caption)

def button(label):
    index = {"1 🚀":48,"2":36,"3":27,"4":21,"❤️":8,"💌 / 📹":32,"👎":35,"💤":53,"Возраст не важен":50,
             "Вернуться назад":51,"6 Возраст":41,"Пропустить":52}.get(label)
    if index is None:
        m=ICONS_RE.search(label)
        index=SYMBOL_MAP[m[0].rstrip("\ufe0f")] if m else (4 if label.startswith("Да") else 38)
    return KeyboardButton(text=label,icon_custom_emoji_id=icons.get(index))

PACK="✨ 💼 ℹ️ 🖌 📊 📁 📈 🔍 📄 ➕ 👁 📥 🛠 ❗ 🖼 🔗 ⚙️ ↗️ 👋 🤝 📋 🔎 📑 📅 💬 ❌ 📝 ⭐ 👤 ❓ 💻 🪞 🔄 ❤️ 📨 💀 🔔 📢 💳 ⏪ ⏩ 💰 🏷 💫 💖 🧺".split()
ICON_ORDER=[5,38,16,24,21,7,2,1,34,31,29,9,8,32,1,35,39,42,14,17,14,4,43,31,21,13,33,15,28,28,17,41,35,31,1,26,10,42,1,7,30,20,23,11,7,27,17,45,8,37,44,40,41,24,46,11,18,28,37,19,38,16,15]
def apply_pack(ids):
    if len(ids)==46 and all(ids):
        icons.update({i:ids[n-1] for i,n in enumerate(ICON_ORDER)})
def silver_items():
    for i,em in enumerate(PACK,1):
        yield InputSticker(sticker=FSInputFile(ROOT/"web"/"icons"/f"{i:02}.webm"),format="video",emoji_list=[em])

async def install(uid):
    try:
        me = await bot.get_me()
        name = f"onyx46_by_{me.username}"
        items = list(silver_items())
        try:
            pack = await bot.get_sticker_set(name)
        except TelegramBadRequest as err:
            if not any(x in str(err).lower() for x in ("stickerset_invalid","not found","invalid sticker set name","stickerset invalid")):
                raise
            await bot.create_new_sticker_set(user_id=uid,name=name,title="dwin · Onyx 46",
                stickers=items[:50],sticker_type="custom_emoji")
            pack = await bot.get_sticker_set(name)
        for item in items[len(pack.stickers):]:
            while True:
                try:
                    await bot.add_sticker_to_set(user_id=uid,name=name,sticker=item)
                    break
                except TelegramRetryAfter as e:
                    await asyncio.sleep(e.retry_after+1)
        pack = await bot.get_sticker_set(name)
        ids = [s.custom_emoji_id for s in pack.stickers]
        if len(ids)!=46 or not all(ids):
            raise ValueError("Incomplete pack")
        db.execute("INSERT OR REPLACE INTO onyx46 VALUES (?,?)",(bot.id,json.dumps(ids)))
        db.commit()
        apply_pack(ids)
        await safe_send(uid,f"✅ Установлено 46 эмодзи. https://t.me/addemoji/{name}")
    except Exception as e:
        log.warning("dwin: %s",getattr(e,"message",type(e).__name__))
        await safe_send(uid,"Не удалось завершить установку. Проверь журнал и повтори /dwin.")

def blocked(value):
    s = unicodedata.normalize("NFKC",value or "").casefold()
    s = "".join(c for c in s if unicodedata.category(c) not in ("Cf","Mn"))
    if re.search(r"@|\bт[ ._-]*г[ ._-]*к\b|\bтгк\b|(?:тг|телеграмм?|telegram|tg)[\s_-]*канал|(?:мой|наш|подпишись на)\s+канал",s):
        return True
    s = re.sub(r"\s+","",s).translate(str.maketrans("теамгрс․。·","teamgpc..."))
    return bool(re.search(r"(?:telegram|t|telega)(?:\.|\[\.\]|\(\.\)|точка)(?:me|dog|org|im)|tg:|joinchat/|телеграмканал|тгк:|tгк:|tгканал|telegramканал",s))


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

import os
TOKEN = os.getenv("BOT_TOKEN","").strip()
APP_URL = os.getenv("WEBAPP_URL","").strip().rstrip("/") or "https://bot-1797529706-4739-1wanttokisxd.bothost.tech"
if not TOKEN:
    raise SystemExit("Укажите BOT_TOKEN в настройках хостинга.")
if APP_URL and not APP_URL.startswith("https://"):
    raise SystemExit("WEBAPP_URL должен начинаться с https://")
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
import os
import tempfile
from pathlib import Path
from contextlib import closing
from aiogram.types import FSInputFile

def snapshot(source, target):
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=15)) as src, \
         closing(sqlite3.connect(target)) as dst:
        src.backup(dst,pages=512,sleep=0.05)
        dst.execute("PRAGMA journal_mode=DELETE")
        if dst.execute("PRAGMA quick_check").fetchone()[0]!="ok":
            raise sqlite3.DatabaseError("Копия не прошла проверку SQLite")

def database_path():
    root=Path(__file__).resolve().parent
    folder=Path(os.environ.get("BOT_DATA_DIR") or root).expanduser()
    if not folder.is_absolute():
        folder=root/folder
    folder=folder.resolve()
    folder.mkdir(parents=True,exist_ok=True)
    target=folder/"bot.db"
    if target.exists() and target.stat().st_size:
        return target
    # При первом переносе сохраняем исходный файл и учитываем записи в WAL.
    for source in dict.fromkeys([root/"bot.db",Path.cwd()/"bot.db"]):
        if source==target or not source.is_file() or not source.stat().st_size:
            continue
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as old:
            names={r[0] for r in old.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"users","likes","views"}.issubset(names):
                raise RuntimeError(f"Проверьте путь к базе бота: {source}")
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            copy=Path(temp)/"copy.db"
            snapshot(source,copy)
            if target.exists() and target.stat().st_size:
                raise RuntimeError("В папке уже появилась другая база")
            os.replace(copy,target)
        log.info("Копия прежней базы создана из %s",source)
        break
    return target

ROOT=Path(__file__).resolve().parent
DB_PATH=database_path()
log.info("SQLite: %s",DB_PATH)
db = sqlite3.connect(DB_PATH,timeout=15)

db.row_factory = sqlite3.Row
db.execute("PRAGMA synchronous=FULL")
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
if "search_age" not in {r[1] for r in db.execute("PRAGMA table_info(users)")}:
    db.execute("ALTER TABLE users ADD COLUMN search_age INTEGER DEFAULT 0")
db.execute("CREATE TABLE IF NOT EXISTS onyx46(bot_id INTEGER PRIMARY KEY, ids TEXT)")
db.commit()

columns={r[1] for r in db.execute("PRAGMA table_info(users)")}
with db:
    for field in ("published","changed","last_seen","restore_active","revision"):
        if field not in columns:
            default=" DEFAULT 0" if field in ("revision","restore_active") else ""
            db.execute(f"ALTER TABLE users ADD COLUMN {field} INTEGER{default}")
    db.execute("CREATE TABLE IF NOT EXISTS mod_log(ts INTEGER,actor INTEGER,target INTEGER,action TEXT)")
    for field in ("last_seen","changed","created"):
        db.execute(f"CREATE INDEX IF NOT EXISTS idx_users_{field} ON users({field})")

def get(uid):
    return db.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def upd(uid, **kw):
    if not kw:
        return
    if {"age","name","gender","looking","about","media"} & kw.keys():
        kw["changed"]=int(time.time())
        kw["revision"]=get(uid)["revision"]+1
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
        keyboard=[[button(b) if isinstance(b, str) else b for b in row] for row in rows],
        resize_keyboard=True)


def age_ok(a, b):
    """Несовершеннолетние видят только сверстников 14–17 (разница до 2 лет), взрослые — только взрослых."""
    if a < 18 or b < 18:
        return a < 18 and b < 18 and abs(a - b) <= 2
    return True


def caption(u, viewer=None):
    header = f"<b>{esc(u['name'])}</b>, {u['age']}  ·  📍 {DEFAULT_CITY}"
    if u["about"] and not blocked(u["about"]):
        return f"{header}\n\n<blockquote>{esc(u['about'])}</blockquote>"
    return header[:1024]


def mention(u):
    if u["username"]:
        return f'<a href="https://t.me/{u["username"]}"><b>{esc(u["name"])}</b></a>'
    return f'<a href="tg://user?id={u["id"]}"><b>{esc(u["name"])}</b></a>'


def people(n):
    return "человеку" if n % 10 == 1 and n % 100 != 11 else "людям"


bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()
saved = db.execute("SELECT ids FROM onyx46 WHERE bot_id=?",(bot.id,)).fetchone()
if saved:
    apply_pack(json.loads(saved[0]))


async def safe_send(chat_id, text, **kw):
    try:
        if icons:
            try:
                return await bot.send_message(chat_id, decorate(text), **kw)
            except TelegramBadRequest:
                markup = kw.get("reply_markup")
                if isinstance(markup, (ReplyKeyboardMarkup,InlineKeyboardMarkup)):
                    for row in getattr(markup,"keyboard",None) or markup.inline_keyboard:
                        for item in row:
                            item.icon_custom_emoji_id = None
        return await bot.send_message(chat_id, text, **kw)
    except Exception as e:
        log.warning("send to %s failed: %s", chat_id, e)


async def send_profile(chat_id, u, viewer=None, markup=None, plain=False):
    media = json.loads(u["media"] or "[]")
    cap = caption(u, viewer)
    if icons and not plain:
        cap = decorate(cap)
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
        return True
    except Exception as e:
        if icons and not plain and isinstance(e,TelegramBadRequest):
            if isinstance(markup, ReplyKeyboardMarkup):
                for row in markup.keyboard:
                    for item in row:
                        item.icon_custom_emoji_id=None
            return await send_profile(chat_id,u,viewer,markup,True)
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
        "<b>5.</b> ⭐️ Premium — будь в топе\n"
        "<b>6.</b> Возраст в поиске</blockquote>",
        reply_markup=kb(["1 🚀", "2", "3", "4", "5 ⭐️"],["6 Возраст"]),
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


def limits(u, center):
    age = u["age"]
    low, high = (max(14,age-2),min(17,age+2)) if age<18 else (18,MAX_AGE)
    return (max(low,center-2),min(high,center+2)) if center else (low,high)

def valid_target(u,t):
    return bool(t and t["active"] and not t["banned"] and complete(t)
                and age_ok(u["age"],t["age"]))

async def ask_filter(u, registration=False):
    a,b = limits(u,0)
    upd(u["id"],state="reg_filter" if registration else "edit_filter")
    await safe_send(u["id"],f"🔍 <b>Возраст в поиске</b>\nВведи число от {a} до {b}. "
        "Покажу ровесников и тех, кто на 1–2 года младше или старше в этих пределах.\n"
        "«Возраст не важен» — весь доступный диапазон.",
        reply_markup=kb([str(u["age"])],["Возраст не важен"]))

async def st_filter(u,m,t,key):
    a,b = limits(u,0)
    if t.lower().replace("ё","е") in ("возраст не важен","все равно","любой"):
        center=0
    elif t.isdecimal() and len(t)<=2 and a<=int(t)<=b:
        center=int(t)
    else:
        return await safe_send(u["id"],f"Введи число от {a} до {b} или нажми «Возраст не важен».")
    upd(u["id"],search_age=center)
    lo,hi=limits(u,center)
    await safe_send(u["id"],f"✅ В поиске анкеты от {lo} до {hi} лет.")
    if u["state"]=="reg_filter":
        return await ask_name(u)
    await show_my_profile(u)

def find_candidate(u):
    uid=u["id"]
    lo,hi=limits(u,u["search_age"])
    rows=db.execute("""
        SELECT c.*, v.rowid AS seen_order FROM users c
        LEFT JOIN views v ON v.user_id=? AND v.target_id=c.id
        WHERE c.active=1 AND COALESCE(c.banned,0)=0 AND c.id<>?
        AND c.age BETWEEN ? AND ? AND (?='any' OR c.gender=?)
        AND c.looking IN ('any',?)
        AND c.id NOT IN (SELECT from_id FROM likes WHERE to_id=? AND status='pending')
        ORDER BY seen_order
    """,(uid,uid,lo,hi,u["looking"],u["looking"],u["gender"],uid))
    pool=[c for c in rows if complete(c)]
    if not pool:
        return None,False
    unseen=[c for c in pool if c["seen_order"] is None]
    if unseen:
        return random.choice(unseen),False
    # Начинаем с другой анкеты, исключая последнюю и первую прошлого круга.
    return random.choice(pool[1:-1] or pool[:1]),True

async def browse(u, first=False):
    uid=u["id"]
    c,restart=find_candidate(get(uid))
    if not c:
        return await sleep_menu(u,"😔 Подходящих анкет пока нет. Попробуй изменить возраст в меню.")
    if first:
        await safe_send(uid,"✨🔍 <b>Поиск анкет · Улан-Удэ</b>",reply_markup=kb(BROWSE_KB_ROW))
    if not await send_profile(uid,c,viewer=u):
        return await sleep_menu(u,"Не удалось показать анкету. Попробуй ещё раз.")
    with db:
        if restart:
            db.execute("DELETE FROM views WHERE user_id=?",(uid,))
        db.execute("INSERT OR REPLACE INTO views VALUES(?,?,?,?)",(uid,c["id"],"shown",int(time.time())))
        db.execute("UPDATE users SET state='browse',cur=? WHERE id=?",(c["id"],uid))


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
        if valid_target(u,liker):
            break
        db.execute("UPDATE likes SET status='seen' WHERE id=?", (lk["id"],))
        db.commit()
    upd(u["id"], state="likes_view", cur=liker["id"])
    await safe_send(u["id"], "💌 <b>Кому-то понравилась твоя анкета:</b>", reply_markup=kb(["❤️", "👎", "💤"]))
    await send_profile(u["id"], liker, viewer=u)
    try:
        if lk["msg_type"] == "text":
            await safe_send(u["id"], f"💌 <b>Сообщение для тебя:</b>\n<blockquote>{esc(lk['msg'])}</blockquote>")
        elif lk["msg_type"] == "video_note":
            await safe_send(u["id"], "💌 <b>Видео для тебя:</b>")
            await bot.send_video_note(u["id"], lk["msg"])
        elif lk["msg_type"] == "video":
            await with_caption(bot.send_video,u["id"], lk["msg"], "💌 Видео для тебя")
        elif lk["msg_type"] == "voice":
            await with_caption(bot.send_voice,u["id"], lk["msg"], "💌 Голосовое для тебя")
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
def admin_kb():
    return kb(
    ["📊 Статистика", "📢 Рассылка"],
    ["📋 Анкеты", "🔍 Найти юзера"],
    ["🚫 Заблокированные","📒 Журнал"],
    ["📥 Скачать базу", "✨ Эмодзи dwin"],
    ["🔙 Выйти из админки"],
)


async def admin_menu(uid):
    upd(uid, state="admin_menu")
    await safe_send(
        uid,
        "🛡 <b>Админ-панель</b>\n\n"
        "<blockquote>Открой «Анкеты», выбери период и нажми на имя. Под анкетой появятся действия модератора.</blockquote>",
        reply_markup=admin_kb(),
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
        reply_markup=admin_kb(),
    )


from datetime import datetime, timedelta, timezone
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery

LOCAL = timezone(timedelta(hours=8))
PERIODS = {"h": ("1 час",3600),"d": ("24 часа",86400),"w": ("7 дней",604800),"a": ("Всегда",0)}
ORDER = {"n": ("Новые","COALESCE(published,created)","DESC"),
         "o": ("Старые","COALESCE(published,created)","ASC"),
         "s": ("Активность","last_seen","DESC"),
         "e": ("Изменения","changed","DESC")}
FILTERS = {"p":"Анкеты","a":"Активные","b":"Бан","u":"Все"}
ACTIONS = {"ban":"Забанить","free":"Разбанить","del":"Удалить анкету"}
PAGE = 7

def stamp(value):
    return datetime.fromtimestamp(value,LOCAL).strftime("%d.%m.%y %H:%M") if value else "нет данных"

def ib(label, data):
    return InlineKeyboardButton(text=label,callback_data="mod:"+data)

def inline(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])

def status(r):
    return "🚫" if r["banned"] else ("🟢" if r["active"] else "⚪")

async def render(uid,text,markup,msg=None):
    if msg:
        try:
            if icons:
                try:
                    return await bot.edit_message_text(decorate(text),chat_id=uid,message_id=msg.message_id,reply_markup=markup)
                except TelegramBadRequest as e:
                    if "not modified" in str(e).lower():
                        return
            return await bot.edit_message_text(text,chat_id=uid,message_id=msg.message_id,reply_markup=markup)
        except TelegramBadRequest as err:
            if "not modified" in str(err).lower():
                return
    await safe_send(uid,text,reply_markup=markup)

async def admin_recent(uid,code="nap",page=0,msg=None):
    order,period,kind=code
    title,col,direction=ORDER[order]
    seconds=PERIODS[period][1]
    clause={"p":"((media IS NOT NULL AND media!='[]' AND name IS NOT NULL) OR EXISTS(SELECT 1 FROM mini WHERE uid=users.id)) AND COALESCE(banned,0)=0",
            "a":"(active=1 OR EXISTS(SELECT 1 FROM mini WHERE uid=users.id AND mini.active=1)) AND COALESCE(banned,0)=0","b":"banned=1","u":"1"}[kind]
    args=()
    if seconds:
        clause+=f" AND {col}>=?"
        args=(int(time.time())-seconds,)
    count=db.execute("SELECT COUNT(*) FROM users WHERE "+clause,args).fetchone()[0]
    pages=max(1,(count+PAGE-1)//PAGE)
    page=max(0,min(page,pages-1))
    records=db.execute(f"""SELECT *,{col} AS moment FROM users WHERE {clause}
        ORDER BY moment IS NULL, moment {direction},id {direction} LIMIT ? OFFSET ?""",
        (*args,PAGE,page*PAGE))
    rows=[]
    for i,options in enumerate((ORDER,PERIODS,FILTERS)):
        rows.append([ib(("✓ " if code[i]==k else "")+(v if i==2 else v[0]),
                        "list:"+code[:i]+k+code[i+1:]+":0") for k,v in options.items()])
    for r in records:
        name=" ".join((r["name"] or r["tg_name"] or str(r["id"])).split())[:18]
        label=f'{status(r)} {name} · {r["age"] or "—"} · {stamp(r["moment"])}'
        rows.append([ib(label,f'card:{code}:{page}:{r["id"]}')])
    nav=[]
    if page:
        nav.append(ib("←",f"list:{code}:{page-1}"))
    nav.append(ib(f"↻ {page+1}/{pages}",f"list:{code}:{page}"))
    if page+1<pages:
        nav.append(ib("→",f"list:{code}:{page+1}"))
    rows.extend([nav,[ib("Главное меню","home")]])
    hint={"n":"Первая публикация","o":"Первая публикация","s":"Последнее сообщение боту","e":"Последняя правка анкеты"}[order]
    text=f"<b>{FILTERS[kind]} · {count}</b>\n{hint} · Улан-Удэ (UTC+8)"
    if order in "no":
        text+="\nЕсли дата публикации неизвестна, указана регистрация."
    text+="\nНажми на строку, чтобы открыть анкету." if count else "\nЗа этот период записей нет."
    await render(uid,text,inline(*rows),msg)

async def admin_show_user(uid,target,code="nau",page=0,preview=True,msg=None):
    upd(uid,state="admin_menu")
    r=target
    tid=r["id"]
    ref=f'{code}:{page}:{tid}'
    username="@"+r["username"] if r["username"] else "—"
    mp=mini_profile(tid)
    if preview and mp:
        await bot.send_photo(uid,BufferedInputFile(mp["photo"],filename="profile.jpg"),caption=f'Mini App · {esc(mp["name"])}, {mp["age"]} · {esc(mp["city"])}\n{esc(mp["bio"])}')
    if preview and r["media"] and r["name"]:
        if not await send_profile(uid,r):
            await safe_send(uid,"Не удалось загрузить медиа.")
    state="Заблокирован" if r["banned"] else ("Активен" if r["active"] else "Неактивен")
    text=(f'{status(r)} <b>{esc(r["name"] or r["tg_name"] or "Без имени")}</b> · {state}\n'
          f'<code>{tid}</code> · {esc(username)} · {r["age"] or "—"} лет\n'
          f'<blockquote>Регистрация · {stamp(r["created"])}\nПубликация · {stamp(r["published"])}\n'
          f'Изменение · {stamp(r["changed"])}\nПоследнее сообщение · {stamp(r["last_seen"])}</blockquote>'
          'Время Улан-Удэ (UTC+8)')
    if mp:
        text+="\nMini App · "+esc(mp["name"])+" · "+("на паузе" if not mp["active"] else "показ включён")
    if blocked(r["about"]):
        text+="\nСкрытое описание\n<code>"+esc(r["about"][:550])+"</code>"
    buttons=[]
    if not is_admin(tid,r["username"]):
        act="free" if r["banned"] else "ban"
        suffix=f'{ref}:{r["revision"]}'
        buttons=[ib(ACTIONS[act],f"{act}:{suffix}")]
        if r["name"] or r["media"] or mini_profile(tid):
            buttons.append(ib(ACTIONS["del"],"del:"+suffix))
    await render(uid,text,inline(buttons,[ib("← К списку",f"list:{code}:{page}"),ib("Меню","home")]),msg)

async def history(uid):
    entries=db.execute("SELECT * FROM mod_log ORDER BY rowid DESC LIMIT 15")
    lines=[f'{stamp(r["ts"])} · {esc(r["action"])} · <code>{r["target"]}</code> · админ {r["actor"]}' for r in entries]
    await safe_send(uid,"<b>Журнал · Улан-Удэ</b>\n"+"\n".join(lines or ["Действий пока нет."]),reply_markup=admin_kb())

@dp.callback_query(lambda q: q.data and q.data.startswith("mod:"))
async def moderate(q: CallbackQuery):
    uid=q.from_user.id
    msg=q.message
    actor=get(uid)
    if not msg or msg.chat.id!=uid or not is_admin(uid,q.from_user.username) or not actor or actor["state"]!="admin_menu":
        return await q.answer("Открой /admin для доступа.",show_alert=True)
    await q.answer()
    try:
        op,*parts=q.data.split(":")[1:]
        if op=="home":
            return await admin_menu(uid)
        code,number,*rest=parts
        page=int(number)
        if op=="list":
            return await admin_recent(uid,code,page,msg)
        tid=int(rest[0])
        target=get(tid)
        if not target:
            return await admin_recent(uid,code,page,msg)
        if op in ("card","back"):
            return await admin_show_user(uid,target,code,page,op=="card",None if op=="card" else msg)
        if is_admin(tid,target["username"]):
            return await safe_send(uid,"Действие недоступно для администратора.")
        rev=int(rest[1])
        action=op[3:] if op.startswith("ok_") else op
        if action not in ACTIONS or rev!=target["revision"]:
            return await safe_send(uid,"Карточка устарела. Открой анкету заново.")
        if op==action:
            name=esc(target["name"] or target["tg_name"] or "Без имени")
            text=f'<b>{ACTIONS[action]}?</b>\n{name} · <code>{tid}</code>'
            if action=="del":
                text+="\nФото, описание, лайки и история просмотров будут удалены безвозвратно."
            return await render(uid,text,inline([ib("Подтвердить","ok_"+op+":"+":".join(parts)),
                ib("Отмена",f"back:{code}:{page}:{tid}")]),msg)
        if op!="ok_"+action:
            return
        with db:
            if action=="ban":
                db.execute("UPDATE users SET restore_active=active,banned=1,active=0,revision=revision+1 WHERE id=?",(tid,))
            elif action=="free":
                db.execute("UPDATE users SET banned=0,active=restore_active,restore_active=0,revision=revision+1 WHERE id=?",(tid,))
            else:
                db.execute("""UPDATE users SET name=NULL,age=NULL,gender=NULL,looking=NULL,about=NULL,
                   media=NULL,media_tmp=NULL,active=0,restore_active=0,state='',cur=NULL,search_age=0,
                   published=NULL,changed=NULL,revision=revision+1 WHERE id=?""",(tid,))
                erase_mini(tid)
                db.execute("DELETE FROM likes WHERE from_id=? OR to_id=?",(tid,tid))
                db.execute("DELETE FROM views WHERE user_id=? OR target_id=?",(tid,tid))
            label={"ban":"Бан","free":"Разбан","del":"Удаление"}[action]
            db.execute("INSERT INTO mod_log VALUES(?,?,?,?)",(int(time.time()),uid,tid,label))
        await admin_show_user(uid,get(tid),code,page,False,msg)
    except Exception:
        log.exception("admin action")
        await safe_send(uid,"Не удалось обновить панель. Открой /admin и проверь статус анкеты.")


export_lock=asyncio.Lock()

def prepare_export(folder):
    copy=folder/"bot.db"
    snapshot(DB_PATH,copy)
    if copy.stat().st_size<=48*1024**2:
        return copy
    compressed=folder/"bot_db.zip"
    with zipfile.ZipFile(compressed,"w",zipfile.ZIP_DEFLATED) as z:
        z.write(copy,"bot.db")
    return compressed

async def export_database(m):
    uid=m.from_user.id
    if uid not in ADMIN_IDS or m.chat.type!="private" or uid!=m.chat.id:
        return await safe_send(uid,"⛔ Доступ к копии есть только у администратора по ID.")
    if export_lock.locked():
        return await safe_send(uid,"⏳ Копия уже готовится.")
    async with export_lock:
        await safe_send(uid,"⏳ Создаю копию базы и проверяю её целостность.")
        try:
            with tempfile.TemporaryDirectory(prefix="silver_") as tmp:
                folder=Path(tmp)
                path=await asyncio.get_running_loop().run_in_executor(None,prepare_export,folder)
                caption="🔒 Копия базы · "+stamp(int(time.time()))+" (UTC+8)\nСодержит личные данные. Храни в закрытом месте."
                limit=48*1024**2
                size=path.stat().st_size
                if size<=limit:
                    await with_caption(bot.send_document,uid,FSInputFile(path),caption)
                else:
                    count=(size+limit-1)//limit
                    await safe_send(uid,f"Архив разделён на {count} частей. Скачай все части в одну папку и открой bot_db.zip.001 через 7-Zip.")
                    with path.open("rb") as stream:
                        for index in range(1,count+1):
                            part=folder/f"bot_db.zip.{index:03d}"
                            part.write_bytes(stream.read(limit))
                            await with_caption(bot.send_document,uid,FSInputFile(part),caption+f"\nЧасть {index} из {count}")
                            part.unlink()
            with db:
                db.execute("INSERT INTO mod_log VALUES(?,?,?,?)",(int(time.time()),uid,uid,"Скачивание базы"))
        except Exception:
            log.exception("Ошибка резервного копирования")
            await safe_send(uid,"⚠️ Не удалось отправить полную копию. Проверь журнал хостинга и повтори попытку.")


async def st_admin_menu(u, m, t, key):
    if t=="📥 Скачать базу":
        return await export_database(m)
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
    elif t == "🚫 Заблокированные":
        await admin_recent(u["id"],"nab")
    elif t == "📒 Журнал":
        await history(u["id"])
    elif t in ("📋 Последние анкеты","📋 Анкеты"):
        await admin_recent(u["id"])
    elif t == "🔙 Выйти из админки":
        if complete(u):
            await show_my_profile(u)
        else:
            await ask_age(u)
    else:
        await safe_send(u["id"], "Выбери пункт в меню админки.", reply_markup=admin_kb())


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
        reply_markup=admin_kb(),
    )


async def st_admin_find(u, m, t, key):
    if t == "⬅️ В админку":
        return await admin_menu(u["id"])
    q = t.strip().lstrip("@")
    if q.isdecimal() and len(q)<=18:
        target = db.execute("SELECT * FROM users WHERE id=?", (int(q),)).fetchone()
    else:
        target = db.execute("SELECT * FROM users WHERE LOWER(username)=LOWER(?)", (q,)).fetchone()
    if not target:
        return await safe_send(u["id"], "❌ Пользователь не найден. Попробуй другой ID или @username.")
    await safe_send(u["id"],"Найден пользователь",reply_markup=admin_kb())
    await admin_show_user(u["id"], target)


NO_OPTION = "⚠️ Выбери один из вариантов на клавиатуре."

async def st_reg_age(u, m, t, key):
    if not t.isdecimal() or len(t)>2:
        return await safe_send(u["id"], "Укажи правильный возраст — только цифры.")
    age = int(t)
    if age < MIN_AGE:
        return await safe_send(u["id"], f"Бот доступен только с {MIN_AGE} лет 🙁")
    if age > MAX_AGE:
        return await safe_send(u["id"], "Укажи правильный возраст — только цифры.")
    other=mini_profile(u["id"])
    if other and other["age"]!=age:
        return await safe_send(u["id"],"Возраст должен совпадать с анкетой в dwin.")
    upd(u["id"], age=age, search_age=age, state="reg_gender")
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
    await ask_filter(get(u["id"]),True)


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
    value = u["about"] if t=="Оставить текущий текст" else t
    if blocked(value) or any(e.type in ("text_link","mention","text_mention") for e in (m.entities or [])):
        return await safe_send(u["id"],"⚠️ Убери ссылки, @ники и рекламу каналов из описания.",
                               reply_markup=kb(["Пропустить"]))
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
        upd(u["id"], active=1,published=u["published"] or int(time.time()))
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
    elif key == "6":
        await ask_filter(u)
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
    if not valid_target(u,target):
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
    if not valid_target(u,target):
        return await browse(u, first=True)
    if t == "Вернуться назад":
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
    if not valid_target(u,liker):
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
    "reg_filter": st_filter, "edit_filter": st_filter,
    "reg_age": st_reg_age, "reg_gender": st_reg_gender, "reg_looking": st_reg_looking,
    "reg_city": st_reg_city, "reg_name": st_reg_name, "reg_about": st_reg_about,
    "reg_photo": st_photo, "edit_photo": st_photo, "edit_about": st_edit_about,
    "reg_confirm": st_reg_confirm, "menu": st_menu, "sleep_menu": st_sleep_menu,
    "deact_confirm": st_deact_confirm, "inactive": st_inactive, "browse": st_browse,
    "write_msg": st_write_msg, "likes_prompt": st_likes_prompt, "likes_view": st_likes_view,
    "admin_menu": st_admin_menu, "admin_broadcast": st_admin_broadcast,
    "admin_find": st_admin_find,
}


# Единое меню и лента dwin
city_rows=json.loads((ROOT/'web'/'cities.js').read_text(encoding='utf-8').split('=',1)[1].strip().rstrip(';'))
db.execute("CREATE TABLE IF NOT EXISTS dwin_filters(uid INTEGER PRIMARY KEY,city TEXT DEFAULT '',mode INTEGER DEFAULT 0,low INTEGER DEFAULT 0,high INTEGER DEFAULT 0,wanted TEXT DEFAULT '')")
db.commit()
show_demo=os.getenv("ONLINE_MODE","demo").lower()=="demo"
started=time.monotonic()
def counter(real):
    if not show_demo:
        return real
    steps=(22,23,21,22,24,23,22,20,21,23,24,22,21,20,22,23)
    return steps[int((time.monotonic()-started)//15)%len(steps)]

def prefs(uid):
    r=one('SELECT city,mode,low,high,wanted FROM dwin_filters WHERE uid=?',uid)
    if r:return dict(city=r[0],mode=bool(r[1]),low=r[2],high=r[3],wanted=r[4])
    p=one('SELECT anon FROM mini WHERE uid=?',uid)
    return dict(city='',mode=bool(p and p[0]))

def set_prefs(uid,city,mode,options=None):
    if city and not any(x[2]==city for x in city_rows):
        raise ValueError("Выберите город из списка")
    if options is None:options=prefs(uid)
    low,high=int(options.get('low') or 0),int(options.get('high') or 0)
    wanted=options.get('wanted') or ''
    if wanted not in ('','m','f','any') or not (0<=low<=99 and 0<=high<=99) or (high and low>high):
        raise ValueError('Проверьте фильтры')
    with db:
        db.execute('INSERT OR REPLACE INTO dwin_filters VALUES(?,?,?,?,?,?)',(uid,city,int(bool(mode)),low,high,wanted))

def app_btn(text,tab,i):
    return InlineKeyboardButton(text=text,web_app=WebAppInfo(url=APP_URL+"/?tab="+tab),icon_custom_emoji_id=icons.get(i))

def cb(text,op):
    return InlineKeyboardButton(text=text,callback_data='dw:'+op)

async def home(uid,tab="feed"):
    if not APP_URL:
        return await safe_send(uid,"Укажите WEBAPP_URL в настройках хостинга и перезапустите бота.")
    p=prefs(uid)
    live=await action(uid,{'op':'ping'})
    label=("Демо · " if live["demo"] else "")+str(live["total"])+" онлайн"
    btns=inline([app_btn({"likes":"Мои симпатии","chats":"Мои чаты","profile":"Мой профиль","feed":"Открыть dwin"}[tab],tab,38)],
      [cb("🔍 Анкеты","feed"),cb("📍 Город","city")],
      [app_btn("Симпатии","likes",8),app_btn("Чаты","chats",15)],
      [app_btn("Профиль","profile",10),cb("⚙️ Фильтры","filters")])
    await safe_send(uid,f"✨ <b>dwin</b>   ·   {label}\n\n📍 {esc(p['city'] or 'Все города')}\nСмотри анкеты здесь или открой приложение для свайпов и переписки.",reply_markup=btns)

async def cities_menu(uid,query=""):
    key=city_key(query)
    found=[i for i,x in enumerate(city_rows) if city_key(x[0]).startswith(key)][:7] if key else []
    rows=[[cb(city_rows[i][2],f"choose:{i}")] for i in found]
    rows.extend([[cb("Все города","all")],[cb("Назад","menu")]])
    upd(uid,state="dwin_city")
    await safe_send(uid,"📍 "+("Выбери город или уточни название." if found else "Напиши название города или первые буквы."),reply_markup=inline(*rows))

async def native_feed(uid):
    me=mini_profile(uid)
    if not me or not me["active"]:
        return await safe_send(uid,"Заполни или включи анкету dwin в профиле.",reply_markup=inline([app_btn("Мой профиль","profile",10)]))
    opts=prefs(uid)
    result=await action(uid,dict(op="feed",**opts))
    nav=[cb("Инкогнито" if not opts['mode'] else "Открытые","switch"),cb("📍 Город","city"),cb("Меню","menu")]
    if not result['items']:
        return await safe_send(uid,"Здесь пока нет новых анкет. Выбери другой город или режим.",reply_markup=inline(nav))
    item=result['items'][0]
    ref=item['ref']
    person=related(uid,ref)
    text=f"<b>{esc(item['name'])}, {item['age']}</b> · {esc(item['city'])}\n"+("В сети" if item["online"] else "Не в сети")+"\n\n"+esc(item["bio"])+"\n"+esc(item['tags'])
    keyboard=inline([cb("✕","skip:"+ref),cb("⭐","star:"+ref),cb("❤️","like:"+ref)],nav,[app_btn("Открыть приложение","feed",38)])
    if not person['live']:
        pic=person['soft'] if item['hidden'] else person['photo']
        try:
            return await bot.send_photo(uid,BufferedInputFile(pic,filename='dwin.jpg'),caption=text,reply_markup=keyboard,protect_content=True)
        except TelegramBadRequest:
            for row in keyboard.inline_keyboard:
                for key in row:key.icon_custom_emoji_id=None
    else:
        text+="\n\nФото только онлайн — открой приложение."
    await safe_send(uid,text,reply_markup=keyboard)

@dp.callback_query(lambda q:q.data and q.data.startswith("dw:"))
async def menu_click(q:CallbackQuery):
    uid=q.from_user.id
    u=get(uid)
    if not q.message or q.message.chat.id!=uid or not u or u['banned'] or not APP_URL:
        return await q.answer("Действие недоступно")
    await q.answer()
    op,_,arg=q.data[3:].partition(':')
    try:
        if u["state"]=="dwin_city":upd(uid,state="")
        if op=="city":return await cities_menu(uid)
        if op=="menu":return await home(uid)
        p=prefs(uid)
        if op=="filters":
            return await safe_send(uid,"⚙️ Настройки поиска",reply_markup=inline([cb("Сменить режим","switch"),cb("Город","city")],[app_btn("Возраст и пол","filter",19)]))
        if op in ("switch","choose","all"):
            city=p['city'] if op=='switch' else (city_rows[int(arg)][2] if op=='choose' else '')
            set_prefs(uid,city,not p['mode'] if op=='switch' else p['mode'])
        if op in ("skip","star","like"):
            result=await action(uid,dict(op=op,ref=arg))
            try:await q.message.delete()
            except Exception:pass
            if result.get("match"):
                return await safe_send(uid,"❤️ Взаимная симпатия!",reply_markup=inline([app_btn("Перейти в чаты","chats",15)],[cb("Дальше","feed")]))
        await native_feed(uid)
    except (ValueError,IndexError):
        await safe_send(uid,"Обнови ленту через /search")

@dp.message()
async def on_message(m: Message):
    if m.chat.type != "private" or not m.from_user:
        return
    uid = m.from_user.id
    if not get(uid):
        db.execute("INSERT INTO users(id, city, created) VALUES(?,?,?)",
                   (uid, DEFAULT_CITY, int(time.time())))
        db.commit()
    upd(uid,last_seen=int(time.time()), username=m.from_user.username, tg_name=m.from_user.first_name)
    u = get(uid)
    t = (m.text or m.caption or "").strip() if not (m.photo or m.video) else (m.text or "").strip()
    key = t.split()[0] if t else ""
    admin = is_admin(uid, m.from_user.username)

    try:
        if t == "/myid":
            return await safe_send(uid, f"🆔 Твой Telegram ID: <code>{uid}</code>")

        if u["banned"] and not admin:
            return await safe_send(uid, "⛔️ Твой аккаунт заблокирован администратором.")

        if admin and (t in ("/silver","/dwin") or (t=="✨ Эмодзи dwin" and u["state"]=="admin_menu")):
            global install_task
            if install_task and not install_task.done():
                return await safe_send(uid,"Установка уже идёт.")
            await safe_send(uid,"Загружаю набор dwin в Telegram…")
            install_task = asyncio.create_task(install(uid))
            return
        if t == "/admin":
            if not admin:
                return await safe_send(uid, "⛔️ Нет доступа.")
            return await admin_menu(uid)

        cmd=key.partition('@')[0]
        if cmd in ("/app","/start","/likes","/chats","/profile","/search","/city","/online"):
            upd(uid,state="")
            if not APP_URL:return await home(uid)
            if cmd=="/city":return await cities_menu(uid,t.partition(" ")[2])
            if cmd=="/search" and APP_URL:return await native_feed(uid)
            return await home(uid,{"/likes":"likes","/chats":"chats","/profile":"profile"}.get(cmd,"feed"))
        if u["state"]=="dwin_city" and not t.startswith("/"):
            return await cities_menu(uid,t)
        if APP_URL and not u["state"] and not t.startswith("/"):
            return await home(uid)
        if t in ("/start", "/myprofile"):
            if complete(u):
                if not u["active"] and t=="/myprofile":
                    upd(uid, active=1)
                elif not u["active"]:
                    return await safe_send(uid,"Классическая анкета скрыта. Включить — /myprofile")
                return await show_my_profile(u)
            await safe_send(
                uid,
                "👋 <b>Привет!</b>\n\n"
                f"Я помогу найти друзей или вторую половинку в городе <b>{DEFAULT_CITY}</b>.\n"
                "Давай заполним анкету — это займёт меньше минуты ✨",
            )
            return await ask_age(u)

        if (u["state"] or "").startswith("admin_"):
            if not admin:
                upd(uid,state="")
                return await safe_send(uid,"Нет доступа.")
            if u["state"]=="admin_user_action":
                return await admin_menu(uid)
        handler = STATES.get(u["state"] or "")
        if not handler:
            if complete(u):
                return await show_my_profile(u)
            return await ask_age(u)
        await handler(u, m, t, key)
    except Exception:
        log.exception("handler error")
        await safe_send(uid, "Что-то пошло не так 😕 Нажми /start")


def auto_copy():
    folder=DB_PATH.parent/'backups'
    folder.mkdir(exist_ok=True,mode=0o700)
    path=folder/('dwin-'+time.strftime('%Y%m%d-%H%M%S',time.gmtime())+'.db')
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        tmp=Path(temp)/'backup.db'
        snapshot(DB_PATH,tmp)
        tmp.chmod(0o600)
        os.replace(tmp,path)
    for old in sorted(folder.glob('dwin-????????-??????.db'),reverse=True)[8:]:
        old.unlink()
    log.info("Резервная копия проверена: %s",path)

async def auto_save(stop):
    while True:
        try:
            async with export_lock:
                await asyncio.to_thread(auto_copy)
            wait=21600
        except Exception:
            log.exception("Ошибка копирования bot.db, повтор через 10 минут")
            wait=600
        if stop.is_set():return
        try:await asyncio.wait_for(stop.wait(),timeout=wait)
        except asyncio.TimeoutError:pass

async def main():
    await bot.delete_webhook(drop_pending_updates=False)
    await bot.set_my_commands([
        BotCommand(command="start", description="✨ Начать"),
        BotCommand(command="search", description="🔍 Смотреть анкеты"),
        BotCommand(command="city", description="📍 Выбор города"),
        BotCommand(command="profile", description="👤 Профиль dwin"),
        BotCommand(command="online", description="🟢 Онлайн"),
        BotCommand(command="app", description="🔍 Открыть dwin"),
        BotCommand(command="likes", description="❤️ Симпатии"),
        BotCommand(command="chats", description="💬 Чаты"),
        BotCommand(command="myprofile", description="👤 Классическая анкета"),
        BotCommand(command="admin", description="⚙️ Админ-панель"),
    ])
    me = await bot.get_me()
    if not icons:
        try:
            pack=await bot.get_sticker_set(f"onyx46_by_{me.username}")
            ids=[item.custom_emoji_id for item in pack.stickers]
            if len(ids)==46 and all(ids):
                with db:
                    db.execute("INSERT OR REPLACE INTO onyx46 VALUES (?,?)",(bot.id,json.dumps(ids)))
                apply_pack(ids)
        except Exception:
            log.info("Для подключения dwin нажмите «Эмодзи dwin» в /admin")
    log.info("Бот запущен: @%s  (закрой окно, чтобы остановить)", me.username)
    runner=await serve()
    stop=asyncio.Event()
    task=asyncio.create_task(auto_save(stop))
    try:
        if APP_URL:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="dwin",web_app=WebAppInfo(url=APP_URL+"/")))
        await dp.start_polling(bot, handle_as_tasks=False)
    finally:
        await runner.cleanup()
        stop.set()
        await task


from aiogram.types import WebAppInfo, MenuButtonWebApp
from aiogram.utils.web_app import safe_parse_webapp_init_data
from aiohttp import web
from PIL import Image,ImageOps,ImageFilter
import secrets
from collections import defaultdict,deque

db.executescript("""
CREATE TABLE IF NOT EXISTS mini(
 uid INTEGER PRIMARY KEY, ref TEXT UNIQUE, name TEXT, age INTEGER, city TEXT, gender TEXT,
 looking TEXT, bio TEXT, tags TEXT, anon INTEGER, blur INTEGER, live INTEGER, mask INTEGER,
 active INTEGER, seen INTEGER, photo BLOB, soft BLOB);
CREATE TABLE IF NOT EXISTS votes(a INTEGER,b INTEGER,v TEXT,PRIMARY KEY(a,b));
CREATE INDEX IF NOT EXISTS incoming ON votes(b,v);
CREATE TABLE IF NOT EXISTS conversation(id INTEGER PRIMARY KEY,a INTEGER,b INTEGER,body TEXT,ts INTEGER);
CREATE INDEX IF NOT EXISTS threads ON conversation(a,b,id);
""")
def city_key(value):
    return re.sub(r"[\s-]+","",(value or "").casefold().replace("ё","е"))
db.create_function("city_key",1,city_key,deterministic=True)
db.execute("CREATE INDEX IF NOT EXISTS presence_time ON mini(seen)")

def one(sql,*args):
    return db.execute(sql,args).fetchone()

def mini_profile(uid):
    return one("SELECT * FROM mini WHERE uid=?",uid)

def erase_mini(uid):
    db.execute("DELETE FROM dwin_filters WHERE uid=?",(uid,))
    db.execute("DELETE FROM mini WHERE uid=?",(uid,))
    for table in ('votes','conversation'):
        db.execute(f"DELETE FROM {table} WHERE a=? OR b=?",(uid,uid))

def images(raw,blur):
    def jpg(im):
        buf=io.BytesIO()
        im.save(buf,'JPEG',quality=91)
        return buf.getvalue()
    try:
        im=Image.open(io.BytesIO(raw),formats=['JPEG','PNG','WEBP'])
        if im.width*im.height>16000000 or min(im.size)<90:
            raise ValueError()
        im=ImageOps.exif_transpose(im).convert("RGB")
        im.thumbnail((1280,1600),Image.Resampling.LANCZOS)
        im.info.clear()
        small=ImageOps.fit(im,(300,370))
        return jpg(im),jpg(small.filter(ImageFilter.GaussianBlur(blur*.30)))
    except Exception:
        raise ValueError("Выберите другое фото JPG, PNG или WebP") from None

def uri(blob):
    return "data:image/jpeg;base64,"+base64.b64encode(blob).decode()

def vote(a,b):
    r=one("SELECT v FROM votes WHERE a=? AND b=?",a,b)
    return r[0] if r else ''

def mutual(a,b):
    return all(v in ('like','star') for v in (vote(a,b),vote(b,a)))

def public(r,uid,now):
    own=uid==r["uid"]
    online=now-r["seen"]<55
    hidden=bool(r["anon"] and not own and not mutual(uid,r["uid"]))
    p={k:r[k] for k in ('ref','age','city','bio','tags','anon','gender')}
    p.update(name="Инкогнито" if hidden else r["name"],online=online,hidden=hidden,
             mask=bool(hidden and r["mask"]),available=bool(own or not r["live"] or online))
    if own:
        p.update({k:r[k] for k in ("active","live","blur","mask","looking")})
    return p

def related(uid,ref):
    me=mini_profile(uid)
    r=one("SELECT m.* FROM mini m JOIN users u ON u.id=m.uid WHERE m.ref=? AND NOT u.banned AND m.active",ref)
    if not me or not me["active"] or not r or uid==r["uid"] or not age_ok(me["age"],r["age"]) or 'block' in (vote(uid,r["uid"]),vote(r["uid"],uid)):
        raise ValueError("Анкета недоступна")
    return r

def clean(d,key,n,required=True):
    s=str(d.get(key,'')).strip()
    if len(s)>n or (required and not s) or blocked(s):
        raise ValueError("Проверьте длину полей и уберите ссылки и @имена")
    return s

async def save_profile(uid,d,now):
    old=mini_profile(uid)
    age=int(d['age'])
    if not MIN_AGE<=age<=MAX_AGE or (old and old['age']!=age) or (get(uid)['age'] and get(uid)['age']!=age):
        raise ValueError("Проверьте возраст в анкете")
    if d['gender'] not in ('m','f') or d['looking'] not in ('m','f','any'):
        raise ValueError("Укажите пол и кого ищете")
    blur=max(35,min(100,int(d['blur'])))
    if d.get('photo'):
        raw=base64.b64decode(d['photo'].split(',')[-1],validate=True)
    elif old:
        raw=old['photo']
    else:
        raise ValueError("Добавьте фото")
    pic,soft=await asyncio.to_thread(images,raw,blur)
    if get(uid)['banned'] or (old and not mini_profile(uid)) or (get(uid)['age'] and get(uid)['age']!=age):
        raise ValueError("Анкета недоступна")
    with db:
        db.execute("INSERT OR REPLACE INTO mini VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid,old['ref'] if old else secrets.token_urlsafe(16),clean(d,'name',32),age,clean(d,'city',70),
             d['gender'],d['looking'],clean(d,'bio',400,False),clean(d,'tags',90,False),
             bool(d['anon']),blur,bool(d['live']),bool(d['mask']),1,now,pic,soft))
        db.execute("UPDATE users SET revision=revision+1,changed=?,published=COALESCE(published,?) WHERE id=?",(now,now,uid))

rates=defaultdict(deque)
def limit(uid,op,maximum,seconds):
    q=rates[uid,op]
    now=time.monotonic()
    while q and q[0]<now-seconds:
        q.popleft()
    if len(q)>=maximum:
        raise ValueError("Слишком часто. Подождите немного")
    q.append(now)

async def action(uid,d):
    op=d['op']
    now=int(time.time())
    user=get(uid)
    me=mini_profile(uid)
    if op=='ping':
        total=one('SELECT count(*) FROM mini m JOIN users u ON u.id=m.uid WHERE m.active AND NOT u.banned AND m.seen>?',now-55)[0]
        refs=d.get('refs',[])
        if not isinstance(refs,list) or not all(isinstance(x,str) for x in refs[:160]):
            raise ValueError('Проверьте запрос')
        refs=refs[:160]
        marks=','.join('?' for _ in refs)
        online=[x[0] for x in db.execute(f'SELECT ref FROM mini m JOIN users u ON u.id=m.uid WHERE m.active AND NOT u.banned AND m.seen>? AND m.ref IN ({marks})',(now-55,*refs))] if refs else []
        return dict(total=counter(total),demo=show_demo,online=online)
    if op=='init':
        draft=dict(name=user['name'] or '',age=user['age'] or '',city=user['city'] or DEFAULT_CITY,
                   gender=user['gender'] or 'f',looking=user['looking'] or 'any',bio=user['about'] or '',
                   classic=bool(user['active']),canImport=any(x['t']=='photo' for x in json.loads(user['media'] or '[]')))
        return dict(me=public(me,uid,now) if me else None,draft=draft,prefs=prefs(uid))
    if op=='import':
        limit(uid,op,4,60)
        photo=next((x for x in json.loads(user['media'] or '[]') if x['t']=='photo'),None)
        if not photo:
            raise ValueError("Нет фото")
        buf=await bot.download(photo['id'])
        return dict(photo=uri((await asyncio.to_thread(images,buf.read(),75))[0]))
    if op=='save':
        limit(uid,op,8,60)
        await save_profile(uid,d,now)
        return await action(uid,{'op':'init'})
    if not me:
        raise ValueError("Сначала создайте анкету")
    if op=='delete':
        with db:
            erase_mini(uid)
            db.execute("UPDATE users SET revision=revision+1 WHERE id=?",(uid,))
        return {}
    if op=='pause':
        with db:
            db.execute("UPDATE mini SET active=? WHERE uid=?",(not me['active'],uid))
        return {}
    if op=='photo' and d['ref']==me['ref']:
        return dict(photo=uri(me['photo']))
    if not me['active']:
        raise ValueError("Возобновите показ анкеты в профиле")
    if op in ('feed','likes','chats'):
        sql="""SELECT m.ref,m.uid,i.v incoming,o.v outgoing FROM mini m JOIN users u ON u.id=m.uid
            LEFT JOIN votes i ON i.a=m.uid AND i.b=:id LEFT JOIN votes o ON o.a=:id AND o.b=m.uid
            WHERE m.active AND NOT u.banned AND m.uid!=:id AND coalesce(i.v,'')!='block'
            AND coalesce(o.v,'')!='block' AND m.age BETWEEN :lo AND :hi"""
        lo,hi=limits(me,0)
        args=dict(id=uid,lo=lo,hi=hi)
        if op=='feed':
            if d.get('sync'):
                set_prefs(uid,d.get('city',''),d.get('mode'),d)
            sql+=""" AND o.v IS NULL AND m.anon=:mode AND (:wanted='any' OR m.gender=:wanted)
             AND m.looking IN ('any',:gender) AND (NOT m.live OR m.seen>:cut)
             AND (:city='' OR city_key(m.city)=:city)
             AND m.age BETWEEN :low AND :high ORDER BY m.seen DESC,m.uid LIMIT 1"""
            args.update(city=city_key(clean(d,'city',70,False)),mode=bool(d.get('mode')),wanted=d.get('wanted') or me['looking'],gender=me['gender'],
                        cut=now-55,low=int(d.get('low') or lo),high=int(d.get('high') or hi))
        else:
            sql+=" AND i.v IN ('like','star') AND "+("o.v IS NULL" if op=='likes' else "o.v IN ('like','star')")
            sql+=" ORDER BY (i.v='star') DESC,m.seen DESC LIMIT 150"
        result=[]
        for item in db.execute(sql,args):
            r=mini_profile(item['uid'])
            p=public(r,uid,now)
            p['star']=item['incoming']=='star'
            result.append(p)
        if op=='feed' and result:
            card=related(uid,result[0]['ref'])
            result[0]['cover']=uri(card['soft'] if result[0]['hidden'] else card['photo'])
        return dict(items=result)
    r=related(uid,d['ref'])
    tid=r['uid']
    if op=='photo':
        p=public(r,uid,now)
        return dict(photo=uri(r['soft'] if p['hidden'] else r['photo']) if p['available'] else None)
    if op in ('skip','like','star','block','report'):
        limit(uid,'vote',60,60)
        if op=='report':
            limit(uid,'report',5,3600)
            for admin in ADMIN_IDS:
                asyncio.create_task(safe_send(admin,f"🚩 Жалоба в dwin на анкету <code>{tid}</code>. Проверьте через поиск в /admin."))
            op='block'
        if op!='block' and vote(uid,tid):
            raise ValueError("Вы уже оценили эту анкету")
        with db:
            db.execute("INSERT OR REPLACE INTO votes VALUES (?,?,?)",(uid,tid,op))
        if op in ('star','like'):
            ok=mutual(uid,tid)
            asyncio.create_task(safe_send(tid,"❤️ Взаимная симпатия в dwin! Откройте /chats" if ok else ("⭐ Суперлайк" if op=='star' else "❤️ Новая симпатия")+" в dwin · /likes"))
            if ok:
                return dict(match=public(r,uid,now))
        return {}
    if op in ('chat','send') and mutual(uid,tid):
        if op=='send':
            limit(uid,'send',15,10)
            with db:
                db.execute("INSERT INTO conversation(a,b,body,ts) VALUES(?,?,?,?)",(uid,tid,clean(d,'body',900),now))
        msgs=db.execute("""SELECT id,a,body,ts FROM conversation WHERE ((a=? AND b=?) OR (a=? AND b=?))
         AND id>? ORDER BY id DESC LIMIT 100""",(uid,tid,tid,uid,int(d.get('after',0)))).fetchall()
        return dict(peer=public(r,uid,now),messages=[dict(id=x['id'],mine=x['a']==uid,body=x['body'],ts=x['ts']) for x in reversed(msgs)])
    raise ValueError("Действие недоступно")

async def api(req):
    try:
        auth=safe_parse_webapp_init_data(TOKEN,req.headers.get('X-Telegram-Init-Data',''))
        uid=auth.user.id
        now=int(time.time())
        if not -30<=now-auth.auth_date.timestamp()<3600:
            raise ValueError()
    except Exception:
        return web.json_response({'error':'Откройте приложение заново через /app'},status=401)
    try:
        limit(uid,'all',220,60)
        data=await req.json()
        with db:
            if not get(uid):
                db.execute("INSERT INTO users(id,city,created,username,tg_name) VALUES(?,?,?,?,?)",
                           (uid,DEFAULT_CITY,now,auth.user.username,auth.user.first_name))
            if get(uid)['banned']:
                raise ValueError("Аккаунт заблокирован")
            db.execute("UPDATE mini SET seen=? WHERE uid=? AND seen<?",(now,uid,now-10))
            db.execute("UPDATE users SET last_seen=? WHERE id=? AND coalesce(last_seen,0)<?",(now,uid,now-30))
        return web.json_response(await action(uid,data),headers={'Cache-Control':'no-store'})
    except (ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,OverflowError) as e:
        msg=str(e)
        return web.json_response({'error':msg if isinstance(e,ValueError) and re.match('[А-ЯЁ]',msg) else 'Проверьте данные анкеты'},status=400)

async def serve():
    app=web.Application(client_max_size=4*1024**2)
    async def index(req):
        return web.FileResponse(ROOT/'web'/'index.html',headers={'Cache-Control':'no-cache','Referrer-Policy':'no-referrer'})
    async def health(req):
        db.execute('SELECT 1')
        return web.json_response({'ok':True})
    app.router.add_get('/health',health)
    app.router.add_get('/',index)
    app.router.add_post('/api',api)
    app.router.add_static('/static/',ROOT/'web')
    runner=web.AppRunner(app,access_log=None)
    await runner.setup()
    await web.TCPSite(runner,os.getenv('HOST','0.0.0.0'),int(os.getenv('PORT','8080'))).start()
    return runner

if __name__=="__main__":
    asyncio.run(main())
