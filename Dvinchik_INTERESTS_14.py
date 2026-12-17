#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ДВИНЧИК — Telegram-бот для знакомств (самостоятельный бот знакомств) в едином готовом файле.
Запуск на ПК и хостинге:
    python -u main.py

Панель владельца в Telegram:
    /owner (владелец из OWNER_IDS), либо /owner <OWNER_SECRET>
"""

import asyncio
import inspect
import tempfile
import atexit
import shutil
import datetime
import hmac
import html
import os
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path
from typing import Any


# ================= АВТОУСТАНОВКА ЗАВИСИМОСТЕЙ =================
def _ensure_packages() -> None:
    required = [
        ("aiogram", "aiogram>=3.20.0,<4"),
        ("aiosqlite", "aiosqlite>=0.20.0,<1"),
    ]
    missing: list[str] = []
    for mod_name, pkg_spec in required:
        try:
            __import__(mod_name)
        except ImportError:
            missing.append(pkg_spec)
    if missing:
        print(f"[Двинчик] Установка недостающих библиотек: {', '.join(missing)}...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input", "--retries", "2", "--timeout", "15", *missing], timeout=180)


if sys.version_info < (3, 10):
    raise SystemExit("Требуется Python 3.10 или новее (рекомендуется 3.11/3.12).")

try:
    _ensure_packages()
except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
    print("Не удалось установить библиотеки. Выполни: python -m pip install 'aiogram>=3.20' 'aiosqlite>=0.20'", flush=True)
    raise SystemExit(1) from None

import logging
import aiosqlite
from aiogram import Bot, Dispatcher, F, Router, BaseMiddleware
from aiogram.filters import Command, CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import SimpleEventIsolation
from aiogram.exceptions import (TelegramBadRequest, TelegramForbiddenError,
    TelegramConflictError, TelegramUnauthorizedError, TelegramRetryAfter,
    TelegramNetworkError, TelegramServerError)
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    ChatJoinRequest,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup, KeyboardButton, ReplyKeyboardRemove,
    InputMediaPhoto,
    InputMediaVideo,
    Message,
)


# ================= НАСТРОЙКИ БОТА =================
# На хостинге BOT_TOKEN имеет приоритет; встроенный токен только в личной версии.
DEFAULT_TOKEN = ''
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "").strip() or DEFAULT_TOKEN
BOT_TITLE: str = os.getenv("BOT_TITLE", "Двинчик | Улан-Удэ").strip()
LOCAL_CITY = "Улан-Удэ"
LOCAL_CITY_NORM = "улан-удэ"
OWNER_SECRET: str = os.getenv("OWNER_SECRET", "").strip()
STATIC_OWNER_IDS: set[int] = {
    int(x) for x in re.split(r"[,;\s]+", os.getenv("OWNER_IDS", "").strip()) if x.isascii() and x.isdigit() and int(x)>0
}

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("DVINCHIK_DATA_DIR") or (BASE_DIR / "dvinchik_data")).resolve()
if "--self-test" in sys.argv:
    DATA_DIR = Path(tempfile.mkdtemp(prefix="dvinchik_test_"))
    atexit.register(shutil.rmtree, DATA_DIR, ignore_errors=True)
DB_PATH = DATA_DIR / "dvinchik.db"

DATA_DIR.mkdir(parents=True, exist_ok=True)



logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(message)s",
)
logger = logging.getLogger("dvinchik")
# INFO по каждому Update — это не ошибка. Оставляем настоящие предупреждения.
logging.getLogger("aiogram.event").setLevel(logging.WARNING)


# ================= УМНЫЕ КНОПКИ В СТИЛЕ ФОТО 2 =================
_SUPPORTS_BTN_STYLE = "style" in getattr(InlineKeyboardButton, "model_fields", {})
_SUPPORTS_BTN_ICON = "icon_custom_emoji_id" in getattr(InlineKeyboardButton, "model_fields", {})


def make_btn(
    text: str,
    callback_data: str | None = None,
    url: str | None = None,
    style: str | None = None,
    icon_id: str | None = None,
) -> InlineKeyboardButton:
    """
    Создаёт кнопку в стиле 2-го фото (поддержка цветных кнопок primary/success/danger
    в Telegram Bot API 9.4+ с безопасным откатом на старых версиях aiogram).
    """
    kwargs: dict[str, Any] = {"text": " ".join(text.split())}
    if callback_data is not None:
        kwargs["callback_data"] = callback_data
    if url is not None:
        kwargs["url"] = url
    if style and _SUPPORTS_BTN_STYLE:
        kwargs["style"] = style
    if icon_id and _SUPPORTS_BTN_ICON:
        kwargs["icon_custom_emoji_id"] = icon_id
    return InlineKeyboardButton(**kwargs)




# ================= БАЗА ДАННЫХ SQLITE =================
_RUNTIME_OWNERS: set[int] = set(STATIC_OWNER_IDS)


def is_owner(user_id: int) -> bool:
    return user_id in _RUNTIME_OWNERS


async def init_db() -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.executescript(
            """
            PRAGMA journal_mode=WAL;

            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT DEFAULT '',
                full_name TEXT DEFAULT '',
                is_owner INTEGER DEFAULT 0,
                is_banned INTEGER DEFAULT 0,
                is_demo INTEGER DEFAULT 0,
                referrer_id INTEGER DEFAULT 0,
                created_at INTEGER DEFAULT 0,
                last_active INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS profiles (
                user_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                age INTEGER NOT NULL,
                gender TEXT NOT NULL,        -- 'm' | 'f'
                looking_for TEXT NOT NULL,   -- 'm' | 'f' | 'any'
                city TEXT NOT NULL,
                city_norm TEXT NOT NULL,
                bio TEXT DEFAULT '',
                media_type TEXT DEFAULT 'photo',  -- 'photo' | 'video' | 'local_photo'
                media_id TEXT DEFAULT '',
                min_age INTEGER DEFAULT 16,
                max_age INTEGER DEFAULT 45,
                any_city INTEGER DEFAULT 0,
                is_active INTEGER DEFAULT 1,
                likes_received INTEGER DEFAULT 0,
                matches_count INTEGER DEFAULT 0,
                updated_at INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                from_user INTEGER NOT NULL,
                to_user INTEGER NOT NULL,
                action TEXT NOT NULL,        -- 'like' | 'pass'
                message_text TEXT DEFAULT '',
                status TEXT DEFAULT 'pending', -- 'pending' | 'matched' | 'declined'
                created_at INTEGER DEFAULT 0,
                UNIQUE(from_user, to_user)
            );

            CREATE TABLE IF NOT EXISTS feed_seen (
                viewer_id INTEGER NOT NULL,
                candidate_id INTEGER NOT NULL,
                PRIMARY KEY (viewer_id, candidate_id)
            );
            CREATE TABLE IF NOT EXISTS matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user1_id INTEGER NOT NULL,
                user2_id INTEGER NOT NULL,
                created_at INTEGER DEFAULT 0,
                UNIQUE(user1_id, user2_id)
            );

            CREATE TABLE IF NOT EXISTS reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reporter_id INTEGER NOT NULL,
                target_id INTEGER NOT NULL,
                reason TEXT NOT NULL,
                status TEXT DEFAULT 'open',
                created_at INTEGER DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS teen_accounts (user_id INTEGER PRIMARY KEY, age INTEGER NOT NULL CHECK(age BETWEEN 14 AND 17), interest INTEGER CHECK(interest BETWEEN 0 AND 7));
            CREATE TABLE IF NOT EXISTS teen_seen (viewer INTEGER NOT NULL, candidate INTEGER NOT NULL, PRIMARY KEY(viewer,candidate));
            CREATE TABLE IF NOT EXISTS teen_likes (viewer INTEGER NOT NULL, candidate INTEGER NOT NULL, PRIMARY KEY(viewer,candidate));
            CREATE TABLE IF NOT EXISTS news_subscriptions (user_id INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS banner_cache (
                section_key TEXT PRIMARY KEY,
                file_id TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS global_op (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_ref TEXT NOT NULL,
                title TEXT NOT NULL,
                invite_url TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS join_requests_seen (
                chat_id INTEGER NOT NULL,
                user_id INTEGER NOT NULL,
                seen_at INTEGER DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            );
            """
        )
        await db.execute("INSERT OR IGNORE INTO teen_accounts(user_id,age) SELECT p.user_id,p.age FROM profiles p JOIN users u ON u.user_id=p.user_id WHERE p.age BETWEEN 14 AND 17 AND u.is_demo=0")
        await db.execute("UPDATE profiles SET is_active=0 WHERE age<18 OR user_id IN (SELECT user_id FROM users WHERE is_demo=1 UNION SELECT user_id FROM teen_accounts)")
        await db.execute("UPDATE profiles SET age=(SELECT age FROM teen_accounts t WHERE t.user_id=profiles.user_id),is_active=0 WHERE user_id IN (SELECT user_id FROM teen_accounts)")
        await db.execute("DELETE FROM news_subscriptions WHERE user_id IN (SELECT user_id FROM teen_accounts)")
        await db.execute("UPDATE profiles SET min_age=MAX(18,min_age), max_age=MAX(18,max_age), any_city=0")
        # Normalize old spellings of Ulan-Ude only; never relocate other users.
        async with db.execute("SELECT user_id,city FROM profiles") as cur:
            local_ids = [(LOCAL_CITY, LOCAL_CITY_NORM, r[0]) for r in await cur.fetchall() if normalize_city(r[1]) == LOCAL_CITY_NORM]
        if local_ids:
            await db.executemany("UPDATE profiles SET city=?,city_norm=? WHERE user_id=?", local_ids)
        await db.execute("UPDATE profiles SET likes_received=(SELECT COUNT(*) FROM interactions i JOIN users u ON u.user_id=i.from_user WHERE i.to_user=profiles.user_id AND i.action='like' AND u.is_demo=0), matches_count=(SELECT COUNT(*) FROM matches m JOIN users a ON a.user_id=m.user1_id JOIN users b ON b.user_id=m.user2_id WHERE (m.user1_id=profiles.user_id OR m.user2_id=profiles.user_id) AND a.is_demo=0 AND b.is_demo=0) WHERE user_id>0")
        await db.commit()

        async with db.execute("SELECT user_id FROM users WHERE is_owner = 1") as cur:
            async for row in cur:
                _RUNTIME_OWNERS.add(int(row[0]))


def normalize_city(city: str) -> str:
    clean = " ".join(city.strip().lower().replace("ё", "е").split())
    if clean.replace(" ", "").replace("-", "").replace("–", "").replace("—", "") == "уланудэ":
        return LOCAL_CITY_NORM
    return clean


def local_profile(prof):
    return bool(prof and prof.get("city_norm") == LOCAL_CITY_NORM and prof["age"] >= 18 and not prof.get("is_demo"))


async def upsert_user(
    user_id: int, username: str, full_name: str, referrer_id: int = 0
) -> None:
    now = int(time.time())
    owner_flag = 1 if user_id in _RUNTIME_OWNERS else 0
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            """
            INSERT INTO users (user_id, username, full_name, is_owner, referrer_id, created_at, last_active)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                full_name = excluded.full_name,
                is_owner = MAX(users.is_owner, excluded.is_owner),
                last_active = excluded.last_active
            """,
            (user_id, (username or "").lstrip("@"), full_name, owner_flag, referrer_id, now, now),
        )
        await db.commit()


async def is_user_banned(user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute(
            "SELECT is_banned FROM users WHERE user_id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
            return bool(row and int(row[0]) == 1)


async def set_user_banned(user_id: int, banned: bool) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            "UPDATE users SET is_banned = ? WHERE user_id = ?",
            (1 if banned else 0, user_id),
        )
        if banned:
            await db.execute("UPDATE profiles SET is_active = 0 WHERE user_id = ?", (user_id,))
        await db.commit()


async def grant_owner(user_id: int) -> None:
    _RUNTIME_OWNERS.add(user_id)
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute("UPDATE users SET is_owner = 1 WHERE user_id = ?", (user_id,))
        await db.commit()


async def get_user_row(user_id: int) -> dict[str, Any] | None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def get_all_real_user_ids() -> list[int]:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute(
            "SELECT user_id FROM users WHERE is_demo = 0 ORDER BY created_at ASC"
        ) as cur:
            return [int(r[0]) for r in await cur.fetchall()]


async def get_profile(user_id: int) -> dict[str, Any] | None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT p.*, u.username, u.full_name, u.is_demo, u.last_active
            FROM profiles p
            LEFT JOIN users u ON u.user_id = p.user_id
            WHERE p.user_id = ? AND NOT EXISTS (SELECT 1 FROM teen_accounts t WHERE t.user_id=p.user_id)
            """,
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def save_profile(
    user_id: int,
    name: str,
    age: int,
    gender: str,
    looking_for: str,
    city: str,
    bio: str,
    media_type: str,
    media_id: str,
) -> None:
    if not 18 <= age <= 99 or await teen_account(user_id): raise ValueError("Знакомства доступны только взрослым")
    if normalize_city(city) != LOCAL_CITY_NORM: raise ValueError("Доступен только Улан-Удэ")
    city = LOCAL_CITY
    now = int(time.time())
    min_a = max(18, age - 4)
    max_a = min(99, age + 6)
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            """
            INSERT INTO profiles (
                user_id, name, age, gender, looking_for, city, city_norm, bio,
                media_type, media_id, min_age, max_age, is_active, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                name = excluded.name,
                age = excluded.age,
                gender = excluded.gender,
                looking_for = excluded.looking_for,
                city = excluded.city,
                city_norm = excluded.city_norm,
                bio = excluded.bio,
                media_type = excluded.media_type,
                media_id = excluded.media_id,
                any_city = 0,
                is_active = 1,
                updated_at = excluded.updated_at
            """,
            (
                user_id,
                name.strip(),
                age,
                gender,
                looking_for,
                city.strip(),
                normalize_city(city),
                bio.strip(),
                media_type,
                media_id,
                min_a,
                max_a,
                now,
            ),
        )
        await db.commit()


async def update_profile_field(user_id: int, field: str, value: Any) -> None:
    allowed = {
        "name",
        "age",
        "gender",
        "looking_for",
        "city",
        "bio",
        "media_type",
        "media_id",
        "min_age",
        "max_age",
        "any_city",
        "is_active",
    }
    if field not in allowed:
        return
    if field == "city":
        if normalize_city(str(value)) != LOCAL_CITY_NORM: return
        value = LOCAL_CITY
    if field == "any_city": value = 0
    if field in ("age", "min_age", "max_age") and not 18 <= int(value) <= 99:
        return
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        if field == "city":
            await db.execute(
                "UPDATE profiles SET city = ?, city_norm = ?, updated_at = ? WHERE user_id = ?",
                (str(value).strip(), normalize_city(str(value)), int(time.time()), user_id),
            )
        else:
            await db.execute(
                f"UPDATE profiles SET {field} = ?, updated_at = ? WHERE user_id = ?",
                (value, int(time.time()), user_id),
            )
        await db.commit()


async def fetch_next_candidate(viewer_id: int) -> dict[str, Any] | None:
    """Случайная лента: один показ за круг; оценки хранятся отдельно."""
    me = await get_profile(viewer_id)
    if not local_profile(me) or not me["is_active"] or await is_user_banned(viewer_id):
        return None
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("BEGIN IMMEDIATE")
        params = [viewer_id, max(18,int(me['min_age'])), int(me['max_age'])]
        gender_clause = ""
        if me['looking_for'] in ('m','f'):
            gender_clause = 'AND p.gender = ?'
            params.append(me['looking_for'])
        params.extend([me['gender'], LOCAL_CITY_NORM, viewer_id, viewer_id, viewer_id, viewer_id])
        base = f"""
            SELECT p.*, u.username, u.full_name, u.is_demo, u.last_active,
                EXISTS (SELECT 1 FROM interactions i WHERE i.from_user=? AND i.to_user=p.user_id AND i.action='like') AS already_liked
            FROM profiles p JOIN users u ON u.user_id=p.user_id
            WHERE p.user_id != ? AND p.is_active=1 AND u.is_banned=0 AND u.is_demo=0
              AND p.age>=18 AND p.age BETWEEN ? AND ?
              {gender_clause}
              AND (p.looking_for='any' OR p.looking_for=?) AND p.city_norm=?
              AND NOT EXISTS (SELECT 1 FROM reports r WHERE r.reporter_id=? AND r.target_id=p.user_id)
              AND NOT EXISTS (SELECT 1 FROM reports r WHERE r.target_id=? AND r.reporter_id=p.user_id)
              AND NOT EXISTS (SELECT 1 FROM interactions i WHERE i.from_user=? AND i.to_user=p.user_id AND i.status='declined')
              AND NOT EXISTS (SELECT 1 FROM interactions i WHERE i.to_user=? AND i.from_user=p.user_id AND i.status='declined')
        """
        params.insert(0,viewer_id)
        async def pick(last=None):
            sql=base+" AND NOT EXISTS (SELECT 1 FROM feed_seen f WHERE f.viewer_id=? AND f.candidate_id=p.user_id) ORDER BY CASE WHEN p.user_id=? THEN 1 ELSE 0 END, RANDOM() LIMIT 1"
            async with db.execute(sql, [*params,viewer_id,last]) as cur:
                return await cur.fetchone()
        row=await pick()
        if row is None:
            async with db.execute('SELECT candidate_id FROM feed_seen WHERE viewer_id=? ORDER BY rowid DESC LIMIT 1',(viewer_id,)) as cur:
                previous=await cur.fetchone()
            await db.execute('DELETE FROM feed_seen WHERE viewer_id=?',(viewer_id,))
            row=await pick(previous[0] if previous else None)
        if row is not None:
            await db.execute('INSERT OR IGNORE INTO feed_seen(viewer_id,candidate_id) VALUES (?,?)',(viewer_id,row['user_id']))
        await db.commit()
        return dict(row) if row is not None else None


async def clear_passed_candidates(viewer_id: int) -> int:
    # Сброс только истории показов. Лайки, пропуски и жалобы не удаляются.
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        cur=await db.execute('DELETE FROM feed_seen WHERE viewer_id=?',(viewer_id,))
        await db.commit()
        return cur.rowcount or 0


async def record_interaction(from_user, to_user, action, message_text=''):
    if from_user == to_user or min(from_user,to_user) <= 0 or action not in ('like','pass'):
        return False, False
    now = int(time.time())
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute('BEGIN IMMEDIATE')
        async with db.execute('SELECT COUNT(*) FROM profiles p JOIN users u ON u.user_id=p.user_id WHERE p.user_id IN (?,?) AND p.age>=18 AND p.is_active=1 AND u.is_banned=0 AND u.is_demo=0 AND p.city_norm=?', (from_user,to_user,LOCAL_CITY_NORM)) as cur:
            if (await cur.fetchone())[0] != 2:
                return False, False
        if action in ('like','pass'):
            async with db.execute("SELECT 1 FROM reports WHERE (reporter_id=? AND target_id=?) OR (reporter_id=? AND target_id=?) UNION ALL SELECT 1 FROM interactions WHERE status='declined' AND ((from_user=? AND to_user=?) OR (from_user=? AND to_user=?)) LIMIT 1", (from_user,to_user,to_user,from_user,from_user,to_user,to_user,from_user)) as cur:
                if await cur.fetchone(): return False,False
        async with db.execute('SELECT action FROM interactions WHERE from_user=? AND to_user=?', (from_user,to_user)) as cur:
            old = await cur.fetchone()
        if old and old[0]=='like': return False,False
        await db.execute("INSERT INTO interactions(from_user,to_user,action,message_text,status,created_at) VALUES(?,?,?,?,'pending',?) ON CONFLICT(from_user,to_user) DO UPDATE SET action=excluded.action,message_text=excluded.message_text,status='pending',created_at=excluded.created_at",(from_user,to_user,action,message_text.strip()[:200],now))
        if action!='like':
            await db.commit(); return False,False
        await db.execute('UPDATE profiles SET likes_received=likes_received+1 WHERE user_id=?',(to_user,))
        async with db.execute("SELECT id FROM interactions WHERE from_user=? AND to_user=? AND action='like'",(to_user,from_user)) as cur:
            mutual=bool(await cur.fetchone())
        if mutual:
            u1,u2=sorted([from_user,to_user])
            row=await db.execute('INSERT OR IGNORE INTO matches(user1_id,user2_id,created_at) VALUES(?,?,?)',(u1,u2,now))
            mutual=row.rowcount==1
            await db.execute("UPDATE interactions SET status='matched' WHERE (from_user=? AND to_user=?) OR (from_user=? AND to_user=?)",(from_user,to_user,to_user,from_user))
            if mutual: await db.execute('UPDATE profiles SET matches_count=matches_count+1 WHERE user_id IN (?,?)',(u1,u2))
        await db.commit()
        return True,mutual

async def count_pending_incoming_likes(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute(
            """
            SELECT COUNT(*)
            FROM interactions i
            JOIN users u ON u.user_id = i.from_user
            JOIN profiles p ON p.user_id = i.from_user
            WHERE i.to_user = ? AND i.action = 'like' AND i.status = 'pending' AND u.is_banned = 0 AND u.is_demo=0 AND p.age>=18 AND p.is_active=1 AND p.city_norm='улан-удэ' AND EXISTS (SELECT 1 FROM profiles me JOIN users mu ON mu.user_id=me.user_id WHERE me.user_id=i.to_user AND me.age>=18 AND me.city_norm='улан-удэ' AND mu.is_banned=0 AND mu.is_demo=0)
            """,
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def fetch_next_incoming_like(user_id: int) -> dict[str, Any] | None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT i.id AS interaction_id, i.message_text, i.created_at AS liked_at,
                   p.*, u.username, u.full_name, u.is_demo, u.last_active
            FROM interactions i
            JOIN profiles p ON p.user_id = i.from_user
            JOIN users u ON u.user_id = i.from_user
            WHERE i.to_user = ? AND i.action = 'like' AND i.status = 'pending' AND u.is_banned = 0 AND u.is_demo=0 AND p.age>=18 AND p.is_active=1 AND p.city_norm='улан-удэ' AND EXISTS (SELECT 1 FROM profiles me JOIN users mu ON mu.user_id=me.user_id WHERE me.user_id=i.to_user AND me.age>=18 AND me.city_norm='улан-удэ' AND mu.is_banned=0 AND mu.is_demo=0)
            ORDER BY i.created_at ASC
            LIMIT 1
            """,
            (user_id,),
        ) as cur:
            row = await cur.fetchone()
            return dict(row) if row else None


async def decline_incoming_like(viewer_id: int, sender_id: int) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            "UPDATE interactions SET status = 'declined' WHERE from_user = ? AND to_user = ?",
            (sender_id, viewer_id),
        )
        await db.execute(
            """
            INSERT OR REPLACE INTO interactions (from_user, to_user, action, message_text, status, created_at)
            VALUES (?, ?, 'pass', '', 'declined', ?)
            """,
            (viewer_id, sender_id, int(time.time())),
        )
        await db.commit()


async def list_user_matches(user_id: int, limit: int = 15) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT m.created_at AS matched_at,
                   p.user_id, p.name, p.age, p.city, p.gender,
                   u.username, u.is_demo
            FROM matches m
            JOIN profiles p ON p.user_id = CASE WHEN m.user1_id = ? THEN m.user2_id ELSE m.user1_id END
            JOIN users u ON u.user_id = p.user_id
            WHERE (m.user1_id = ? OR m.user2_id = ?) AND u.is_banned = 0 AND u.is_demo=0 AND p.age>=18 AND p.is_active=1 AND p.city_norm='улан-удэ'
            AND EXISTS (SELECT 1 FROM profiles me JOIN users mu ON mu.user_id=me.user_id WHERE me.user_id=? AND me.age>=18 AND me.city_norm='улан-удэ' AND mu.is_banned=0 AND mu.is_demo=0)
            ORDER BY m.created_at DESC
            LIMIT ?
            """,
            (user_id, user_id, user_id, user_id, limit),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def count_user_matches(user_id: int) -> int:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute(
            "SELECT COUNT(*) FROM matches WHERE user1_id = ? OR user2_id = ?",
            (user_id, user_id),
        ) as cur:
            row = await cur.fetchone()
            return int(row[0]) if row else 0


async def create_report(reporter_id: int, target_id: int, reason: str) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            "INSERT INTO reports (reporter_id, target_id, reason, status, created_at) VALUES (?, ?, ?, 'open', ?)",
            (reporter_id, target_id, reason.strip(), int(time.time())),
        )
        await db.commit()


async def fetch_open_reports(limit: int = 10) -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
            """
            SELECT r.*, p.name AS target_name, p.age AS target_age, p.city AS target_city
            FROM reports r
            LEFT JOIN profiles p ON p.user_id = r.target_id
            WHERE r.status = 'open'
            ORDER BY r.created_at ASC
            LIMIT ?
            """,
            (limit,),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]


async def resolve_report(report_id: int, status: str = "closed") -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            "UPDATE reports SET status = ? WHERE id = ?", (status, report_id)
        )
        await db.commit()


# --- Кэш фонов, ОП и демо-анкеты ---
async def get_cached_banner(section_key: str) -> str | None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute(
            "SELECT file_id FROM banner_cache WHERE section_key = ?", (section_key,)
        ) as cur:
            row = await cur.fetchone()
            return str(row[0]) if row else None


async def set_cached_banner(section_key: str, file_id: str) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            """
            INSERT INTO banner_cache (section_key, file_id) VALUES (?, ?)
            ON CONFLICT(section_key) DO UPDATE SET file_id = excluded.file_id
            """,
            (section_key, file_id),
        )
        await db.commit()


async def clear_all_cached_banners() -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute("DELETE FROM banner_cache")
        await db.commit()


async def list_global_op() -> list[dict[str, Any]]:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        db.row_factory = aiosqlite.Row
        async with db.execute("SELECT * FROM global_op ORDER BY id ASC") as cur:
            return [dict(r) for r in await cur.fetchall()]


async def add_global_op(chat_ref: str, title: str, invite_url: str) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            "INSERT INTO global_op (chat_ref, title, invite_url) VALUES (?, ?, ?)",
            (chat_ref.strip(), title.strip(), invite_url.strip()),
        )
        await db.commit()


async def delete_global_op(op_id: int) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute("DELETE FROM global_op WHERE id = ?", (op_id,))
        await db.commit()


async def record_join_request(chat_id: int, user_id: int) -> None:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute(
            "INSERT OR REPLACE INTO join_requests_seen (chat_id, user_id, seen_at) VALUES (?, ?, ?)",
            (chat_id, user_id, int(time.time())),
        )
        await db.commit()


async def has_seen_join_request(chat_id: int, user_id: int) -> bool:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute(
            "SELECT 1 FROM join_requests_seen WHERE chat_id = ? AND user_id = ?",
            (chat_id, user_id),
        ) as cur:
            return (await cur.fetchone()) is not None




async def remove_demo_profiles() -> int:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute("DELETE FROM interactions WHERE from_user < 0 OR to_user < 0")
        await db.execute("DELETE FROM matches WHERE user1_id < 0 OR user2_id < 0")
        await db.execute("DELETE FROM profiles WHERE user_id < 0")
        cur = await db.execute("DELETE FROM users WHERE is_demo = 1")
        await db.commit()
        return cur.rowcount or 0


async def get_global_stats() -> dict[str, int]:
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        queries = {
            "users": "SELECT COUNT(*) FROM users WHERE is_demo = 0",
            "profiles_active": "SELECT COUNT(*) FROM profiles p JOIN users u ON u.user_id = p.user_id WHERE p.is_active = 1 AND u.is_demo = 0 AND u.is_banned = 0",
            "demo_profiles": "SELECT COUNT(*) FROM users WHERE is_demo = 1",
            "likes": "SELECT COUNT(*) FROM interactions i JOIN users a ON a.user_id=i.from_user JOIN users b ON b.user_id=i.to_user WHERE i.action='like' AND a.is_demo=0 AND b.is_demo=0",
            "matches": "SELECT COUNT(*) FROM matches m JOIN users a ON a.user_id=m.user1_id JOIN users b ON b.user_id=m.user2_id WHERE a.is_demo=0 AND b.is_demo=0",
            "open_reports": "SELECT COUNT(*) FROM reports WHERE status = 'open'",
        }
        out: dict[str, int] = {}
        for k, q in queries.items():
            async with db.execute(q) as cur:
                row = await cur.fetchone()
                out[k] = int(row[0]) if row else 0
        return out


# ================= ВСПОМОГАТЕЛЬНЫЕ UI-ФУНКЦИИ =================
def _normalize_chat_target(chat_ref: str) -> int | str:
    clean = chat_ref.strip()
    if clean.lstrip("-").isdigit():
        return int(clean)
    if clean.startswith("https://t.me/"):
        slug = clean.split("https://t.me/", 1)[1].split("/")[0].strip()
        if slug and not slug.startswith("+"):
            return f"@{slug}"
    return clean if clean.startswith("@") else f"@{clean}"


async def check_missing_global_op(bot: Bot, user_id: int) -> list[dict[str, Any]]:
    g_ops = await list_global_op()
    missing: list[dict[str, Any]] = []
    for sp in g_ops:
        target = _normalize_chat_target(sp["chat_ref"])
        if isinstance(target, int) and await has_seen_join_request(target, user_id):
            continue
        try:
            member = await bot.get_chat_member(chat_id=target, user_id=user_id)
            st = getattr(member.status, "value", member.status)
            ok = st in ("creator", "administrator", "member") or (
                st == "restricted" and bool(getattr(member, "is_member", False))
            )
            if not ok:
                missing.append(sp)
        except Exception:
            missing.append(sp)
    return missing


def _target_chat(target: Message | CallbackQuery) -> int:
    if isinstance(target, CallbackQuery):
        if target.message is not None:
            return target.message.chat.id
        return target.from_user.id
    return target.chat.id


async def _text_fallback(target, bot, caption, reply_markup, prefer_new=False):
    if isinstance(target, CallbackQuery) and target.message and not prefer_new:
        msg = target.message
        if getattr(msg, 'text', None) is not None:
            try:
                return await msg.edit_text(caption, parse_mode='HTML', reply_markup=reply_markup)
            except TelegramBadRequest as exc:
                if 'message is not modified' in str(exc).lower():
                    return msg
        sent = await bot.send_message(_target_chat(target), caption, parse_mode='HTML', reply_markup=reply_markup)
        try:
            await msg.delete()
        except Exception:
            pass
        return sent
    return await bot.send_message(_target_chat(target), caption, parse_mode='HTML', reply_markup=reply_markup)


async def send_or_edit_section(target, bot, section_key, caption, reply_markup=None, prefer_new=False):
    return await _text_fallback(target, bot, caption, reply_markup, prefer_new)

async def send_or_edit_profile_media(target, bot, prof, caption, reply_markup):
    m_id = prof.get('media_id') or ''
    m_type = prof.get('media_type')
    if not m_id or m_type not in ('photo', 'video') or len(caption) > 1024:
        return await _text_fallback(target, bot, caption, reply_markup, prefer_new=not isinstance(reply_markup, InlineKeyboardMarkup))
    media = (InputMediaVideo if m_type == 'video' else InputMediaPhoto)(media=m_id, caption=caption, parse_mode='HTML')
    old = target.message if isinstance(target, CallbackQuery) and isinstance(reply_markup, InlineKeyboardMarkup) else None
    if old and (getattr(old, 'photo', None) or getattr(old, 'video', None)):
        try:
            return await old.edit_media(media=media, reply_markup=reply_markup)
        except TelegramBadRequest as exc:
            if 'message is not modified' in str(exc).lower(): return old
    try:
        method = bot.send_video if m_type == 'video' else bot.send_photo
        sent = await method(chat_id=_target_chat(target), **{m_type: m_id}, caption=caption, parse_mode='HTML', reply_markup=reply_markup)
    except TelegramBadRequest:
        return await _text_fallback(target, bot, caption, reply_markup, prefer_new=not isinstance(reply_markup, InlineKeyboardMarkup))
    if old:
        try: await old.delete()
        except Exception: pass
    return sent

def format_profile_caption(prof, header='', extra_note=''):
    parts = [header] if header else []
    parts.append(f"{html.escape(prof['name'])}, {prof['age']}, {LOCAL_CITY}")
    if prof.get('bio'): parts.append(html.escape(str(prof['bio'])[:500]))
    if extra_note: parts.append(extra_note)
    return '\n\n'.join(parts)

def contact_button_for_user(
    user_id: int, username: str, label: str = "  Написать в Telegram"
) -> InlineKeyboardButton:
    un = (username or "").lstrip("@").strip()
    if un and user_id > 0:
        return make_btn(label, url=f"https://t.me/{un}", style="primary")
    if user_id > 0:
        return make_btn(label, url=f"tg://user?id={user_id}", style="primary")
    return make_btn("  Демо-профиль (тест)", callback_data="noop:demo", style="primary")


# ================= СОСТОЯНИЯ (FSM) И РОУТЕР =================
router = Router(name="dvinchik")
# Reply-клавиатура работает в контексте последнего открытого экрана.
_UI = {}
BACK = 'Вернуться назад'
AVATAR = 'Взять из моего профиля Telegram'

def reply_keys(*rows):
    return ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=x) for x in row] for row in rows], resize_keyboard=True, is_persistent=True)

async def reply_screen(target, bot, uid, screen, text, keys, candidate=None):
    _UI[uid] = (screen, candidate)
    return await bot.send_message(_target_chat(target), text, reply_markup=keys, parse_mode='HTML')

async def remove_keys(target, bot, text):
    return await bot.send_message(_target_chat(target), text, reply_markup=ReplyKeyboardRemove())



# ================= ОТДЕЛЬНЫЙ КЛУБ ИНТЕРЕСОВ 14–17 =================
# Возраст со слов пользователя, не проверен документами. Никаких контактов,
# фото, личных сообщений, свободного текста, точной геолокации или мэтчей.
TEEN_TOPICS = ('🎮 Игры', '🎵 Музыка', '🎨 Рисование', '📚 Книги', '🎬 Кино', '⚽ Спорт', '💻 Технологии', '🌿 Природа')
_TEEN_VIEW = {}

async def teen_account(uid):
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        async with db.execute('SELECT age,interest FROM teen_accounts WHERE user_id=?',(uid,)) as cur:
            return await cur.fetchone()

async def teen_register(uid, age):
    if not 14 <= age <= 17: raise ValueError('Недопустимый возраст')
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute('BEGIN IMMEDIATE')
        await db.execute('INSERT OR IGNORE INTO teen_accounts(user_id,age) VALUES(?,?)',(uid,age))
        await db.execute('UPDATE profiles SET age=?,is_active=0 WHERE user_id=?',(age,uid))
        await db.execute('DELETE FROM news_subscriptions WHERE user_id=?',(uid,))
        await db.commit()
    _UI.pop(uid,None)

async def teen_set_interest(uid, interest):
    if interest not in range(len(TEEN_TOPICS)): return False
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        cur=await db.execute('UPDATE teen_accounts SET interest=? WHERE user_id=?',(interest,uid))
        await db.commit()
        return cur.rowcount==1

async def teen_pick(uid):
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        await db.execute('BEGIN IMMEDIATE')
        async with db.execute('SELECT 1 FROM teen_accounts WHERE user_id=? AND interest IS NOT NULL',(uid,)) as cur:
            if not await cur.fetchone(): return None
        sql="""SELECT t.user_id,t.interest FROM teen_accounts t JOIN users u ON u.user_id=t.user_id
          WHERE t.user_id<>? AND t.interest IS NOT NULL AND u.is_banned=0 AND u.is_demo=0
          AND NOT EXISTS (SELECT 1 FROM teen_seen s WHERE s.viewer=? AND s.candidate=t.user_id)
          ORDER BY CASE WHEN t.user_id=? THEN 1 ELSE 0 END,RANDOM() LIMIT 1"""
        async with db.execute(sql,(uid,uid,0)) as cur: row=await cur.fetchone()
        if row is None:
            async with db.execute('SELECT candidate FROM teen_seen WHERE viewer=? ORDER BY rowid DESC LIMIT 1',(uid,)) as cur: last=await cur.fetchone()
            await db.execute('DELETE FROM teen_seen WHERE viewer=?',(uid,))
            async with db.execute(sql,(uid,uid,last[0] if last else 0)) as cur: row=await cur.fetchone()
        if row: await db.execute('INSERT OR IGNORE INTO teen_seen VALUES(?,?)',(uid,row[0]))
        await db.commit()
        return row

async def teen_like(uid, candidate):
    if uid==candidate: return False
    async with aiosqlite.connect(DB_PATH, timeout=20) as db:
        cur=await db.execute("""INSERT OR IGNORE INTO teen_likes(viewer,candidate) SELECT ?,? WHERE
           (SELECT COUNT(*) FROM teen_accounts t JOIN users u ON u.user_id=t.user_id WHERE t.user_id IN (?,?) AND t.interest IS NOT NULL AND u.is_banned=0 AND u.is_demo=0)=2""",(uid,candidate,uid,candidate))
        await db.commit()
        return cur.rowcount==1

async def teen_home(bot, uid):
    _TEEN_VIEW.pop(uid,None)
    _UI.pop(uid,None)
    account=await teen_account(uid)
    if account is None: return
    text='Клуб интересов 14–17\n\nЗдесь только анонимные карточки увлечений. Без фотографий, контактов и переписки. Возраст указан самими пользователями.'
    rows=[]
    if account[1] is not None:
        text+='\n\nТвоя тема: '+TEEN_TOPICS[account[1]]
        rows.append([make_btn('Смотреть карточки',callback_data='teen:feed')])
    rows.append([make_btn('Выбрать увлечение',callback_data='teen:edit')])
    rows.append([make_btn('Скрыть карточку',callback_data='teen:hide')])
    await bot.send_message(uid,text,reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

async def teen_dispatch(event,bot,state=None):
    uid=event.from_user.id
    if state is not None: await state.clear()
    if not isinstance(event,CallbackQuery):
        await bot.send_message(uid,'Клуб интересов',reply_markup=ReplyKeyboardRemove())
        return await teen_home(bot,uid)
    await event.answer()
    action=event.data or ''
    if action=='teen:edit':
        _TEEN_VIEW.pop(uid,None)
        rows=[[make_btn(t,callback_data=f'teen:topic:{i}')] for i,t in enumerate(TEEN_TOPICS)]
        rows.append([make_btn('Назад',callback_data='teen:home')])
        return await bot.send_message(uid,'Выбери одно увлечение.',reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    if action.startswith('teen:topic:'):
        i=action.rsplit(':',1)[-1]
        if i.isascii() and i.isdigit(): await teen_set_interest(uid,int(i))
        return await teen_home(bot,uid)
    if action=='teen:hide':
        async with aiosqlite.connect(DB_PATH,timeout=20) as db:
            await db.execute('UPDATE teen_accounts SET interest=NULL WHERE user_id=?',(uid,))
            await db.commit()
        return await teen_home(bot,uid)
    if action.startswith(('teen:like:','teen:pass:')):
        current=_TEEN_VIEW.pop(uid,None)
        if not current or action.rsplit(':',1)[-1]!=current[1]: return await teen_home(bot,uid)
        if action.startswith('teen:like:'): await teen_like(uid,current[0])
        action='teen:feed'
    if action=='teen:feed':
        _TEEN_VIEW.pop(uid,None)
        row=await teen_pick(uid)
        if row is None:
            await bot.send_message(uid,'Пока нет других карточек.')
            return await teen_home(bot,uid)
        nonce=secrets.token_hex(6)
        _TEEN_VIEW[uid]=(row[0],nonce)
        rows=[[make_btn('❤️',callback_data='teen:like:'+nonce),make_btn('👎',callback_data='teen:pass:'+nonce)],[make_btn('Назад',callback_data='teen:home')]]
        return await bot.send_message(uid,'Анонимная карточка интересов\n\n'+TEEN_TOPICS[row[1]],reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
    return await teen_home(bot,uid)


class PrivateAccessMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        msg = event if isinstance(event, Message) else getattr(event, 'message', None)
        user = getattr(event, 'from_user', None)
        if not msg or not user or msg.chat.type != 'private':
            if isinstance(event, CallbackQuery): await event.answer('Открой личный чат с ботом.')
            return
        if await is_user_banned(user.id):
            if isinstance(event, CallbackQuery): await event.answer('Доступ ограничен.', show_alert=True)
            else: await msg.answer('Доступ ограничен.')
            return
        if await teen_account(user.id):
            return await teen_dispatch(event,data['bot'],data.get('state'))
        if isinstance(event, CallbackQuery): _UI.pop(user.id, None)
        return await handler(event, data)

router.message.outer_middleware(PrivateAccessMiddleware())
router.callback_query.outer_middleware(PrivateAccessMiddleware())

@router.message(Command('id'))
async def command_id(message: Message):
    await message.answer(f'Твой Telegram ID: {message.from_user.id}')


class RegStates(StatesGroup):
    age = State()
    gender = State()
    looking_for = State()
    city = State()
    name = State()
    bio = State()
    media = State()


class EditStates(StatesGroup):
    edit_bio = State()
    edit_city = State()
    edit_media = State()
    edit_age_range = State()
    like_letter = State()
    owner_global_op = State()
    owner_broadcast = State()
    owner_search = State()
    owner_broadcast_confirm = State()


POPULAR_CITIES = [LOCAL_CITY]


# ================= ПРОВЕРКА ГЛОБАЛЬНОЙ ОП И БАНА =================
async def ensure_access(
    target: Message | CallbackQuery, bot: Bot, user_id: int
) -> bool:
    if await is_user_banned(user_id):
        msg_txt = "⛔ Ваш профиль заблокирован администрацией Двинчика за нарушение правил."
        if isinstance(target, CallbackQuery):
            await target.answer(msg_txt, show_alert=True)
        else:
            await target.answer(msg_txt)
        return False

    missing = await check_missing_global_op(bot, user_id)
    if not missing:
        return True

    rows: list[list[InlineKeyboardButton]] = [
        [make_btn(f"  Подписаться: {sp['title']}", url=sp["invite_url"])]
        for sp in missing
    ]
    rows.append(
        [make_btn("  Я подписался — Проверить", callback_data="gate:check", style="primary")]
    )
    await send_or_edit_section(
        target,
        bot,
        "gate",
        f"<b>Доступ к {html.escape(BOT_TITLE)}</b>\n\n"
        f"Подпишитесь на каналы ниже, чтобы открыть доступ к анкетам и знакомствам:",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )
    return False


@router.chat_join_request()
async def on_join_req(event: ChatJoinRequest) -> None:
    await record_join_request(event.chat.id, event.from_user.id)


@router.callback_query(F.data == "gate:check")
async def cb_gate_check(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not await ensure_access(call, bot, call.from_user.id):
        await call.answer("Подпишитесь на все каналы из списка!", show_alert=True)
        return
    await call.answer(" Подписка подтверждена!")
    await render_main_menu(call, bot, call.from_user.id, state)


# ================= ГЛАВНОЕ МЕНЮ (ТОЧНЫЙ ФОРМАТ КНОПОК КАК НА 2-М ФОТО) =================
async def build_main_menu_kb(user_id, has_profile):
    if not has_profile:
        rows = [[make_btn('Создать анкету', callback_data='reg:start', style='success')]]
    else:
        likes = await count_pending_incoming_likes(user_id)
        rows = [[make_btn('1. Смотреть анкеты', callback_data='nav:feed')],
                [make_btn('2. Моя анкета', callback_data='nav:profile')],
                [make_btn(f'3. Симпатии ({likes})', callback_data='nav:likes')],
                [make_btn('4. Взаимные симпатии', callback_data='nav:matches')],
                [make_btn('5. Настройки поиска', callback_data='nav:filters')]]
    rows.append([make_btn('Уведомления', callback_data='news:settings')])
    if is_owner(user_id): rows.append([make_btn('Админ-панель', callback_data='nav:owner', style='primary')])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def render_main_menu(target, bot, user_id, state, sleeping=False):
    await state.clear()
    prof = await get_profile(user_id)
    if not local_profile(prof):
        _UI.pop(user_id, None)
        await remove_keys(target, bot, 'Знакомства в Улан-Удэ, 18+. Клуб интересов — с 14 лет.')
        return await send_or_edit_section(target, bot, 'main', 'Создай анкету, чтобы начать знакомиться.', await build_main_menu_kb(user_id, False), prefer_new=True)
    if sleeping:
        await bot.send_message(user_id, 'Подождём, пока кто-то увидит твою анкету.')
    active = bool(prof['is_active'])
    text = '1. Смотреть анкеты.\n2. Моя анкета.\n3. ' + ('Я больше не хочу никого искать.' if active else 'Включить мою анкету.') + '\n4. Симпатии и настройки.'
    likes = await count_pending_incoming_likes(user_id)
    if likes: text += f'\n\n❤️ Новые симпатии: {likes}'
    await reply_screen(target, bot, user_id, 'main', text, reply_keys(['1 🚀','2','3','4']))

@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, bot: Bot, state: FSMContext
) -> None:
    if not message.from_user:
        return
    u = message.from_user
    ref_id = 0
    arg = (command.args or "").strip()
    if arg.startswith("ref_") and arg[4:].isdigit():
        cand_ref = int(arg[4:])
        if cand_ref != u.id:
            ref_id = cand_ref
    await upsert_user(u.id, u.username or "", u.full_name or "", referrer_id=ref_id)
    if not await ensure_access(message, bot, u.id):
        return
    await render_main_menu(message, bot, u.id, state)


@router.message(Command("owner", "admin"))
async def cmd_owner_top(
    message: Message, command: CommandObject, bot: Bot, state: FSMContext
) -> None:
    if not message.from_user:
        return
    await state.clear()
    await upsert_user(
        message.from_user.id,
        message.from_user.username or "",
        message.from_user.full_name or "",
    )
    arg = (command.args or "").strip()
    if is_owner(message.from_user.id) or (OWNER_SECRET and arg and hmac.compare_digest(arg, OWNER_SECRET)):
        await grant_owner(message.from_user.id)
        _UI.pop(message.from_user.id,None)
        await remove_keys(message,bot,"Панель управления")
        await render_owner_panel(message, bot)
    else:
        await message.answer("⛔ Неверный секретный ключ владельца.")


@router.callback_query(F.data == "nav:main")
async def cb_nav_main(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not await ensure_access(call, bot, call.from_user.id):
        await call.answer()
        return
    await render_main_menu(call, bot, call.from_user.id, state)
    await call.answer()


@router.callback_query(F.data == "noop:demo")
async def cb_noop_demo(call: CallbackQuery) -> None:
    await call.answer(
        "Это тестовая демо-анкета для проверки бота на ПК. С реальными пользователями здесь откроется прямой чат Telegram!",
        show_alert=True,
    )


# ================= РЕГИСТРАЦИЯ АНКЕТЫ (ПОШАГОВО КАК В ДАЙВИНЧИКЕ) =================
@router.callback_query(F.data == "reg:start")
async def cb_reg_start(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not await ensure_access(call, bot, call.from_user.id):
        return
    await state.clear()
    await state.set_state(RegStates.age)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [make_btn("  Отмена", callback_data="nav:main")]
        ]
    )
    await send_or_edit_section(
        call,
        bot,
        "register",
        "<b>Сколько тебе лет?</b>\n\n"
        "Введи возраст от 14 до 99. Для 14–17 лет — отдельный клуб интересов; знакомства с 18 лет.",
        kb,
    )
    await call.answer()


@router.message(RegStates.age, F.text)
async def msg_reg_age(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    txt = message.text.strip()
    if not txt.isascii() or not txt.isdigit() or len(txt)>2 or not (14 <= int(txt) <= 99):
        await message.answer("Введи возраст от 14 до 99.")
        return
    if int(txt)<18:
        await teen_register(message.from_user.id,int(txt))
        await state.clear()
        await remove_keys(message,bot,'Для 14–17 лет доступен отдельный клуб интересов.')
        return await teen_home(bot,message.from_user.id)
    await state.update_data(age=int(txt))
    await state.set_state(RegStates.gender)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn("  Я парень", callback_data="reg:g:m", style="primary"),
                make_btn("  Я девушка", callback_data="reg:g:f", style="primary"),
            ],
            [make_btn("  Отмена", callback_data="nav:main")],
        ]
    )
    await send_or_edit_section(
        message,
        bot,
        "register",
        f"<b>Твой пол</b>\n\nВыбери:",
        kb,
        prefer_new=True,
    )


@router.callback_query(RegStates.gender, F.data.startswith("reg:g:"))
async def cb_reg_gender(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    g = call.data.split(":")[2]
    await state.update_data(gender=g)
    await state.set_state(RegStates.looking_for)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [make_btn("  Всё равно", callback_data="reg:lf:any", style="primary")],
            [
                make_btn("  Девушек", callback_data="reg:lf:f"),
                make_btn("  Парней", callback_data="reg:lf:m"),
            ],
        ]
    )
    await send_or_edit_section(
        call,
        bot,
        "register",
        "<b>Кого ищем?</b>\n\n",
        kb,
    )
    await call.answer()


@router.callback_query(RegStates.looking_for, F.data.startswith("reg:lf:"))
async def cb_reg_looking(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    lf = call.data.split(":")[2]
    await state.update_data(looking_for=lf)
    await state.set_state(RegStates.city)
    rows: list[list[InlineKeyboardButton]] = []
    for i in range(0, len(POPULAR_CITIES), 2):
        rows.append(
            [
                make_btn(f"  {c}", callback_data=f"reg:city:{c}")
                for c in POPULAR_CITIES[i : i + 2]
            ]
        )
    await send_or_edit_section(
        call,
        bot,
        "register",
        "Ты из Улан-Удэ? Подтверди город, чтобы продолжить.",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )
    await call.answer()


async def _ask_reg_name(
    target: Message | CallbackQuery, bot: Bot, state: FSMContext, tg_name: str
) -> None:
    await state.set_state(RegStates.name)
    clean_tg = (tg_name or "Пользователь").strip()[:32]
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn(
                    f"  Оставить имя: {clean_tg}",
                    callback_data="reg:use_tg_name",
                    style="primary",
                )
            ]
        ]
    )
    await send_or_edit_section(
        target,
        bot,
        "register",
        "<b>Как тебя зовут?</b>\n\nНапиши имя или используй своё из Telegram.",
        kb,
    )


@router.callback_query(RegStates.city, F.data.startswith("reg:city:"))
async def cb_reg_city(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    city = call.data.split("reg:city:", 1)[1]
    if normalize_city(city) != LOCAL_CITY_NORM:
        await call.answer("Доступен только Улан-Удэ", show_alert=True)
        return
    await state.update_data(city=LOCAL_CITY)
    await _ask_reg_name(call, bot, state, call.from_user.first_name or call.from_user.full_name)
    await call.answer()


@router.message(RegStates.city, F.text)
async def msg_reg_city(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    if normalize_city(message.text) != LOCAL_CITY_NORM:
        await message.answer("Доступен только Улан-Удэ.")
        return
    await state.update_data(city=LOCAL_CITY)
    await _ask_reg_name(
        message, bot, state, message.from_user.first_name or message.from_user.full_name
    )


async def _ask_reg_bio(
    target: Message | CallbackQuery, bot: Bot, state: FSMContext
) -> None:
    await state.set_state(RegStates.bio)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [make_btn("⇢  Пропустить описание", callback_data="reg:skip_bio")]
        ]
    )
    await send_or_edit_section(
        target,
        bot,
        "register",
        ""
        "Расскажи о себе и кого хочешь найти.",
        kb,
    )


@router.callback_query(RegStates.name, F.data == "reg:use_tg_name")
async def cb_reg_use_tg_name(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    nm = (call.from_user.first_name or call.from_user.full_name or "Пользователь")[:32]
    await state.update_data(name=nm)
    await _ask_reg_bio(call, bot, state)
    await call.answer()


@router.message(RegStates.name, F.text)
async def msg_reg_name(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    nm = message.text.strip()[:32]
    if len(nm) < 2:
        await message.answer("⚠️ Имя должно быть не короче 2 символов.")
        return
    await state.update_data(name=nm)
    await _ask_reg_bio(message, bot, state)


async def _ask_reg_media(
    target: Message | CallbackQuery, bot: Bot, state: FSMContext
) -> None:
    await state.set_state(RegStates.media)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn(
                    "  Взять фото из профиля Telegram",
                    callback_data="reg:use_avatar",
                    style="primary",
                )
            ]
        ]
    )
    await send_or_edit_section(
        target,
        bot,
        "register",
        ""
        "Пришли своё фото или видео (до 15 сек).",
        kb,
    )


@router.callback_query(RegStates.bio, F.data == "reg:skip_bio")
async def cb_reg_skip_bio(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.update_data(bio="")
    await _ask_reg_media(call, bot, state)
    await call.answer()


@router.message(RegStates.bio, F.text)
async def msg_reg_bio(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    await state.update_data(bio=message.text.strip()[:400])
    await _ask_reg_media(message, bot, state)


async def _finalize_registration(
    target: Message | CallbackQuery,
    bot: Bot,
    user_id: int,
    state: FSMContext,
    media_type: str,
    media_id: str,
) -> None:
    data = await state.get_data()
    await save_profile(
        user_id=user_id,
        name=data.get("name", "Пользователь"),
        age=int(data.get("age", 18)),
        gender=data.get("gender", "m"),
        looking_for=data.get("looking_for", "any"),
        city=data.get("city", ""),
        bio=data.get("bio", ""),
        media_type=media_type,
        media_id=media_id,
    )
    await state.clear()
    await render_my_profile(target, bot, user_id, just_created=True)


@router.callback_query(RegStates.media, F.data == "reg:use_avatar")
async def cb_reg_use_avatar(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    try:
        photos = await bot.get_user_profile_photos(call.from_user.id, limit=1)
        if photos.photos:
            fid = photos.photos[0][-1].file_id
            await call.answer(" Фото профиля загружено!")
            await _finalize_registration(call, bot, call.from_user.id, state, "photo", fid)
            return
    except Exception:
        pass
    await call.answer(
        "Не удалось получить фото профиля (возможно, оно скрыто настройками приватности). Пришлите фото вручную!",
        show_alert=True,
    )


@router.message(RegStates.media, F.photo | F.video)
async def msg_reg_media(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    if message.photo:
        await _finalize_registration(
            message, bot, message.from_user.id, state, "photo", message.photo[-1].file_id
        )
    elif message.video:
        if (message.video.duration or 0) > 15:
            await message.answer("⚠️ Видео должно быть не длиннее 15 секунд. Пришлите более короткое видео или фото.")
            return
        await _finalize_registration(
            message, bot, message.from_user.id, state, "video", message.video.file_id
        )


# ================= МОЯ АНКЕТА И РЕДАКТИРОВАНИЕ =================
async def render_my_profile(target, bot, user_id, just_created=False):
    prof = await get_profile(user_id)
    if not local_profile(prof):
        _UI.pop(user_id, None)
        await remove_keys(target, bot, 'Сначала создай анкету.')
        return await send_or_edit_section(target, bot, 'register', 'Знакомства в Улан-Удэ, 18+. Клуб интересов — с 14 лет.', await build_main_menu_kb(user_id, False), prefer_new=True)
    await bot.send_message(user_id, 'Твоя анкета готова!' if just_created else 'Так выглядит твоя анкета:')
    await send_or_edit_profile_media(target, bot, prof, format_profile_caption(prof), None)
    text = '1. Смотреть анкеты.\n2. Заполнить анкету заново.\n3. Изменить фото/видео.\n4. Изменить текст анкеты.'
    if not prof['is_active']: text += '\n\nАнкета скрыта из поиска.'
    await reply_screen(target, bot, user_id, 'profile', text, reply_keys(['1 🚀','2','3','4'],[BACK]))

@router.callback_query(F.data == "nav:profile")
async def cb_nav_profile(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    await render_my_profile(call, bot, call.from_user.id)
    await call.answer()


@router.callback_query(F.data == "prof:toggle")
async def cb_prof_toggle(call: CallbackQuery, bot: Bot) -> None:
    prof = await get_profile(call.from_user.id)
    if not local_profile(prof):
        await call.answer("Анкета недоступна.", show_alert=True)
        return
    new_val = 0 if int(prof["is_active"]) == 1 else 1
    await update_profile_field(call.from_user.id, "is_active", new_val)
    await call.answer(" Анкета включена!" if new_val else " Анкета скрыта из поиска")
    await render_my_profile(call, bot, call.from_user.id)


async def ask_edit_bio(target,bot,state,uid):
    await state.clear()
    await state.set_state(EditStates.edit_bio)
    await reply_screen(target,bot,uid,'edit_bio','Расскажи о себе, кого хочешь найти и чем предлагаешь заняться. (До 400 символов.)',reply_keys(['Без описания'],[BACK]))

@router.callback_query(F.data == "prof:edit_bio")
async def cb_prof_edit_bio(call: CallbackQuery, bot: Bot, state: FSMContext):
    await call.answer()
    await ask_edit_bio(call,bot,state,call.from_user.id)

@router.message(EditStates.edit_bio, F.text)
async def msg_prof_edit_bio(message: Message, bot: Bot, state: FSMContext):
    uid=message.from_user.id
    if message.text != BACK:
        await update_profile_field(uid,'bio','' if message.text=='Без описания' else message.text.strip()[:400])
    await state.clear()
    await render_my_profile(message,bot,uid)

@router.callback_query(F.data == "prof:edit_city")
async def cb_prof_edit_city(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    await call.answer("Город знакомств — только Улан-Удэ.", show_alert=True)
    await render_my_profile(call, bot, call.from_user.id)


async def ask_edit_media(target,bot,state,uid):
    await state.clear()
    await state.set_state(EditStates.edit_media)
    await reply_screen(target,bot,uid,'edit_media','Пришли своё фото или видео (до 15 сек).\n\n❤️ Лучше выбрать фото, где видно лицо.\n\nЧужие фото и картинки из интернета не подходят.',reply_keys([AVATAR],[BACK]))

@router.callback_query(F.data == "prof:edit_media")
async def cb_prof_edit_media(call: CallbackQuery, bot: Bot, state: FSMContext):
    await call.answer()
    await ask_edit_media(call,bot,state,call.from_user.id)

async def replace_media(uid,kind,fid):
    async with aiosqlite.connect(DB_PATH,timeout=20) as db:
        await db.execute('UPDATE profiles SET media_type=?, media_id=?, updated_at=? WHERE user_id=?',(kind,fid,int(time.time()),uid))
        await db.commit()

@router.message(EditStates.edit_media, F.text)
async def edit_media_text(message: Message,bot: Bot,state: FSMContext):
    uid=message.from_user.id
    if message.text==AVATAR:
        photos=await bot.get_user_profile_photos(uid,limit=1)
        if not photos.photos:
            return await message.answer('Фото профиля недоступно. Пришли фото вручную.')
        await replace_media(uid,'photo',photos.photos[0][-1].file_id)
    elif message.text!=BACK:
        return await message.answer('Пришли фото или видео до 15 секунд.')
    await state.clear()
    await render_my_profile(message,bot,uid)

@router.message(EditStates.edit_media, F.photo | F.video)
async def msg_prof_edit_media(message: Message,bot: Bot,state: FSMContext):
    uid=message.from_user.id
    if message.video and message.video.duration>15:
        return await message.answer('Видео должно быть не длиннее 15 секунд.')
    kind,fid=('photo',message.photo[-1].file_id) if message.photo else ('video',message.video.file_id)
    await replace_media(uid,kind,fid)
    await state.clear()
    await render_my_profile(message,bot,uid)

# ================= ЛЕНТА АНКЕТ (КАК В ДАЙВИНЧИКЕ) =================
async def render_feed_next(target, bot, user_id):
    prof = await get_profile(user_id)
    if not local_profile(prof):
        _UI.pop(user_id,None)
        await remove_keys(target,bot,'Сначала создай анкету.')
        return await send_or_edit_section(target,bot,'register','Знакомства в Улан-Удэ, 18+. Клуб интересов — с 14 лет.',await build_main_menu_kb(user_id,False),prefer_new=True)
    if not prof['is_active']:
        return await reply_screen(target,bot,user_id,'hidden','Твоя анкета скрыта. Включить её?',reply_keys(['Включить анкету'],[BACK]))
    cand=await fetch_next_candidate(user_id)
    if not cand:
        return await reply_screen(target,bot,user_id,'empty','Пока нет подходящих анкет в Улан-Удэ.',reply_keys(['Смотреть заново','Настройки поиска'],['💤',BACK]))
    _UI[user_id]=('feed',int(cand['user_id']))
    await send_or_edit_profile_media(target,bot,cand,format_profile_caption(cand,extra_note='❤️ Лайк уже поставлен' if cand.get('already_liked') else ''),reply_keys(['❤️','👎','💌','💤'],['Пожаловаться']))

@router.callback_query(F.data == "nav:feed")
async def cb_nav_feed(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not await ensure_access(call, bot, call.from_user.id):
        await call.answer()
        return
    await state.clear()
    await render_feed_next(call, bot, call.from_user.id)
    await call.answer()




async def _notify_match_and_continue(
    target: Message | CallbackQuery,
    bot: Bot,
    viewer_id: int,
    partner_id: int,
    from_likes_screen: bool = False,
) -> None:
    me_prof = await get_profile(viewer_id)
    partner_prof = await get_profile(partner_id)
    if not local_profile(partner_prof) or not local_profile(me_prof):
        return

    # Уведомляем партнёра (если это реальный пользователь Telegram)
    if partner_id > 0:
        try:
            p_kb = InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        contact_button_for_user(
                            viewer_id,
                            me_prof.get("username") or "",
                            f"  Написать — {me_prof['name']}",
                        )
                    ],
                    [make_btn("  Смотреть ещё анкеты", callback_data="nav:feed")],
                ]
            )
            await bot.send_message(
                chat_id=partner_id,
                text=(
                    f" <b>Есть взаимная симпатия!</b>\n\n"
                    f"Вы понравились <b>{html.escape(me_prof['name'])}, {me_prof['age']}</b> ({html.escape(me_prof['city'])}).\n"
                    f"Начинайте общение прямо сейчас 👇"
                ),
                parse_mode="HTML",
                reply_markup=p_kb,
            )
        except Exception:
            pass

    # Показываем карточку мэтча текущему пользователю
    next_cb = "nav:likes" if from_likes_screen else "nav:feed"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                contact_button_for_user(
                    partner_id,
                    partner_prof.get("username") or "",
                    f"  Написать — {partner_prof['name']}",
                )
            ],
            [
                make_btn("  Смотреть дальше", callback_data=next_cb),
                make_btn("  Все пары", callback_data="nav:matches"),
            ],
        ]
    )
    _UI.pop(viewer_id,None)
    await remove_keys(target,bot,"❤️ Взаимная симпатия!")
    await send_or_edit_section(
        target,
        bot,
        "matches",
        f" <b>Взаимная симпатия!</b>\n\n"
        f"Вы и <b>{html.escape(partner_prof['name'])}, {partner_prof['age']}</b> ({html.escape(partner_prof['city'])}) понравились друг другу!\n"
        f"Нажмите кнопку ниже, чтобы перейти в личный чат 👇",
        kb,
    )


async def _notify_incoming_like(bot: Bot, target_uid: int, sender_prof: dict[str, Any], letter: str) -> None:
    if target_uid <= 0 or await teen_account(target_uid) or (sender_prof.get('user_id') and await teen_account(sender_prof['user_id'])):
        return
    try:
        cnt = await count_pending_incoming_likes(target_uid)
        extra = f"\n✉ Сообщение для вас: <i>«{html.escape(letter[:180])}»</i>" if letter else ""
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [make_btn(f"  Посмотреть симпатии ({cnt})", callback_data="nav:likes", style="primary")],
                [make_btn("  В главное меню", callback_data="nav:main")],
            ]
        )
        await bot.send_message(
            chat_id=target_uid,
            text=(
                f" <b>Вы понравились {cnt} человеку!</b>{extra}\n\n"
                f"Откройте раздел «Симпатии», чтобы посмотреть анкету и ответить взаимностью."
            ),
            parse_mode="HTML",
            reply_markup=kb,
        )
    except Exception:
        pass


@router.callback_query(F.data.startswith("act:like:"))
async def cb_act_like(call: CallbackQuery, bot: Bot) -> None:
    tid = int(call.data.split(":")[2])
    added, is_mutual = await record_interaction(call.from_user.id, tid, "like")
    if not added:
        await call.answer("Лайк уже поставлен или анкета недоступна.")
        return await render_feed_next(call,bot,call.from_user.id)
    if is_mutual:
        await call.answer(" Взаимная симпатия!")
        await _notify_match_and_continue(call, bot, call.from_user.id, tid, from_likes_screen=False)
        return
    sender_prof = await get_profile(call.from_user.id)
    if sender_prof:
        await _notify_incoming_like(bot, tid, sender_prof, "")
    await call.answer("♥ Лайк отправлен!")
    await render_feed_next(call, bot, call.from_user.id)


@router.callback_query(F.data.startswith("act:pass:"))
async def cb_act_pass(call: CallbackQuery, bot: Bot) -> None:
    tid = int(call.data.split(":")[2])
    await record_interaction(call.from_user.id, tid, "pass")
    await call.answer("Пропущено")
    await render_feed_next(call, bot, call.from_user.id)


@router.callback_query(F.data.startswith("act:msg:"))
async def cb_act_like_letter(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    tid = int(call.data.split(":")[2])
    await state.set_state(EditStates.like_letter)
    await state.update_data(letter_target_id=tid)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[make_btn("  Отмена", callback_data="nav:feed")]]
    )
    await send_or_edit_section(
        call,
        bot,
        "feed",
        "✉ <b>Лайк с письмом</b>\n\nНапишите короткое сообщение этому пользователю (до 200 символов) — оно придёт ему вместе с вашим лайком:",
        kb,
    )
    await call.answer()


@router.message(EditStates.like_letter, F.text)
async def msg_send_like_letter(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    data = await state.get_data()
    tid = int(data.get("letter_target_id") or 0)
    await state.clear()
    if message.text == BACK:
        return await render_feed_next(message,bot,message.from_user.id)
    letter = message.text.strip()[:200]
    added, is_mutual = await record_interaction(message.from_user.id, tid, "like", message_text=letter)
    if not added:
        await message.answer("Лайк уже поставлен или анкета недоступна.")
        return await render_feed_next(message,bot,message.from_user.id)
    if is_mutual:
        await _notify_match_and_continue(message, bot, message.from_user.id, tid, from_likes_screen=False)
        return
    sender_prof = await get_profile(message.from_user.id)
    if sender_prof:
        await _notify_incoming_like(bot, tid, sender_prof, letter)
    await message.answer("✉ Лайк с письмом отправлен!")
    await render_feed_next(message, bot, message.from_user.id)


@router.callback_query(F.data.startswith("act:rep:"))
async def cb_act_report(call: CallbackQuery, bot: Bot) -> None:
    tid = int(call.data.split(":")[2])
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn("  Фейк / Бот", callback_data=f"rep_do:{tid}:fake"),
                make_btn("  Спам / Реклама", callback_data=f"rep_do:{tid}:spam"),
            ],
            [
                make_btn("  Неприемлемый контент", callback_data=f"rep_do:{tid}:nsfw"),
                make_btn("  Отмена", callback_data="nav:feed"),
            ],
        ]
    )
    await send_or_edit_section(
        call,
        bot,
        "feed",
        " <b>Пожаловаться на анкету</b>\n\nВыберите причину жалобы:",
        kb,
    )
    await call.answer()


@router.callback_query(F.data.startswith("rep_do:"))
async def cb_rep_submit(call: CallbackQuery, bot: Bot) -> None:
    _, tid_s, r_code = call.data.split(":")
    reasons = {"fake": "Фейк / Бот", "spam": "Спам / Реклама", "nsfw": "Неприемлемый контент"}
    tid = int(tid_s)
    await create_report(call.from_user.id, tid, reasons.get(r_code, "Нарушение"))
    await record_interaction(call.from_user.id, tid, "pass")
    await call.answer(" Жалоба отправлена модераторам", show_alert=True)
    await render_feed_next(call, bot, call.from_user.id)


# ================= ВХОДЯЩИЕ СИМПАТИИ И ВЗАИМНЫЕ ПАРЫ =================
async def render_incoming_likes(
    target: Message | CallbackQuery, bot: Bot, user_id: int
) -> None:
    item = await fetch_next_incoming_like(user_id)
    if not item:
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [make_btn("  Смотреть анкеты", callback_data="nav:feed", style="primary")],
                [
                    make_btn("  Взаимные пары", callback_data="nav:matches"),
                    make_btn("  Главное меню", callback_data="nav:main"),
                ],
            ]
        )
        await send_or_edit_section(
            target,
            bot,
            "likes",
            "<b>Новых симпатий пока нет</b> \n\n"
            "Ставьте лайки другим анкетам в ленте — и ответные симпатии появятся здесь!",
            kb,
        )
        return

    cnt = await count_pending_incoming_likes(user_id)
    sender_id = int(item["user_id"])
    letter = (item.get("message_text") or "").strip()
    note = f"✉ <b>Письмо для вас:</b> <i>«{html.escape(letter)}»</i>" if letter else ""
    cap = format_profile_caption(
        item,
        header=f" <b>Кому-то понравилась ваша анкета!</b> (осталось: {cnt})",
        extra_note=note,
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn("♥  Взаимно", callback_data=f"lik:yes:{sender_id}", style="success"),
                make_btn("  Отклонить", callback_data=f"lik:no:{sender_id}", style="danger"),
            ],
            [
                make_btn("  Жалоба", callback_data=f"act:rep:{sender_id}"),
                make_btn("  Главное меню", callback_data="nav:main"),
            ],
        ]
    )
    await send_or_edit_profile_media(target, bot, item, cap, kb)


@router.callback_query(F.data == "nav:likes")
async def cb_nav_likes(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    await render_incoming_likes(call, bot, call.from_user.id)
    await call.answer()


@router.callback_query(F.data.startswith("lik:yes:"))
async def cb_like_back(call: CallbackQuery, bot: Bot) -> None:
    sid = int(call.data.split(":")[2])
    added, mutual = await record_interaction(call.from_user.id, sid, "like")
    if not mutual:
        await call.answer("Симпатия больше недоступна.")
        return
    await call.answer(" Взаимная симпатия!")
    await _notify_match_and_continue(call, bot, call.from_user.id, sid, from_likes_screen=True)


@router.callback_query(F.data.startswith("lik:no:"))
async def cb_like_decline(call: CallbackQuery, bot: Bot) -> None:
    sid = int(call.data.split(":")[2])
    await decline_incoming_like(call.from_user.id, sid)
    await call.answer("Отклонено")
    await render_incoming_likes(call, bot, call.from_user.id)


@router.callback_query(F.data == "nav:matches")
async def cb_nav_matches(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    prof = await get_profile(call.from_user.id)
    if not local_profile(prof) or await is_user_banned(call.from_user.id):
        await call.answer("Раздел недоступен", show_alert=True)
        return
    items = await list_user_matches(call.from_user.id, limit=12)
    rows: list[list[InlineKeyboardButton]] = []
    if not items:
        text = (
            "<b>Взаимных пар пока нет</b> \n\n"
            "Когда вы и другой человек поставите лайк друг другу — здесь сразу появится ссылка на его Telegram!"
        )
        rows.append([make_btn("  Смотреть анкеты", callback_data="nav:feed", style="primary")])
    else:
        lines = [" <b>Ваши взаимные симпатии:</b>\n"]
        for m in items:
            g_sym = "" if m["gender"] == "f" else ""
            lines.append(
                f" <b>{html.escape(m['name'])}, {m['age']}</b> {g_sym} — <i>{html.escape(m['city'])}</i>"
            )
            rows.append(
                [
                    contact_button_for_user(
                        int(m["user_id"]),
                        m.get("username") or "",
                        f"  {m['name']}, {m['age']} ({m['city']})",
                    )
                ]
            )
        text = "\n".join(lines)
    rows.append([make_btn("  В главное меню", callback_data="nav:main")])
    await send_or_edit_section(
        call, bot, "matches", text, InlineKeyboardMarkup(inline_keyboard=rows)
    )
    await call.answer()


# ================= ФИЛЬТРЫ ПОИСКА =================
async def render_filters(
    target: Message | CallbackQuery, bot: Bot, user_id: int
) -> None:
    prof = await get_profile(user_id)
    if not prof:
        return
    lf_map = {"f": "Девушек ", "m": "Парней ", "any": "Всех "}
    city_mode = LOCAL_CITY
    text = (
        f"⚙ <b>Настройки подбора анкет</b>\n\n"
        f"⚥ Кого ищем: <b>{lf_map.get(prof['looking_for'], 'Всех')}</b>\n"
        f" Возраст: <b>от {prof['min_age']} до {prof['max_age']} лет</b>\n"
        f" Город поиска: <b>{html.escape(city_mode)}</b>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [make_btn("  Перейти к анкетам", callback_data="nav:feed", style="primary")],
            [
                make_btn("⚥  Сменить пол поиска", callback_data="flt:lf"),
                make_btn("  Возраст", callback_data="flt:age"),
            ],
            [
                make_btn("  Сбросить просмотры", callback_data="flt:reset"),
            ],
            [make_btn("  В главное меню", callback_data="nav:main")],
        ]
    )
    await send_or_edit_section(target, bot, "filters", text, kb)


@router.callback_query(F.data == "nav:filters")
async def cb_nav_filters(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.clear()
    await render_filters(call, bot, call.from_user.id)
    await call.answer()


@router.callback_query(F.data == "flt:lf")
async def cb_flt_lf(call: CallbackQuery, bot: Bot) -> None:
    prof = await get_profile(call.from_user.id)
    if not prof:
        return
    cycle = {"f": "m", "m": "any", "any": "f"}
    nxt = cycle.get(prof["looking_for"], "any")
    await update_profile_field(call.from_user.id, "looking_for", nxt)
    await render_filters(call, bot, call.from_user.id)
    await call.answer("Фильтр пола обновлён")


@router.callback_query(F.data.in_({"flt:toggle_city", "flt:any_city_go"}))
async def cb_old_city_filter(call: CallbackQuery, bot: Bot) -> None:
    await call.answer("Поиск только по Улан-Удэ.", show_alert=True)
    await render_filters(call, bot, call.from_user.id)


@router.callback_query(F.data == "flt:reset")
async def cb_flt_reset(call: CallbackQuery, bot: Bot) -> None:
    n = await clear_passed_candidates(call.from_user.id)
    await call.answer(f" Сброшено показов анкет: {n}", show_alert=True)
    await render_filters(call, bot, call.from_user.id)


@router.callback_query(F.data == "flt:reset_go")
async def cb_flt_reset_go(call: CallbackQuery, bot: Bot) -> None:
    await clear_passed_candidates(call.from_user.id)
    await call.answer(" Просмотры сброшены!")
    await render_feed_next(call, bot, call.from_user.id)


@router.callback_query(F.data == "flt:age")
async def cb_flt_age(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await state.set_state(EditStates.edit_age_range)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn("18 – 21", callback_data="flt:aset:18:21"),
                make_btn("18 – 22", callback_data="flt:aset:18:22"),
            ],
            [
                make_btn("18 – 26", callback_data="flt:aset:18:26"),
                make_btn("22 – 35", callback_data="flt:aset:22:35"),
            ],
            [make_btn("  Любой (18 – 99)", callback_data="flt:aset:18:99", style="primary")],
            [make_btn("  Назад", callback_data="nav:filters")],
        ]
    )
    await send_or_edit_section(
        call,
        bot,
        "filters",
        " <b>Возрастной диапазон</b>\n\nВыберите готовый диапазон или напишите свой в формате <code>18-25</code>:",
        kb,
    )
    await call.answer()


@router.callback_query(F.data.startswith("flt:aset:"))
async def cb_flt_aset(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    _, _, lo_s, hi_s = call.data.split(":")
    if not 18 <= int(lo_s) <= int(hi_s) <= 99:
        await call.answer("Выбери возраст от 18 лет",show_alert=True)
        return
    await state.clear()
    await update_profile_field(call.from_user.id, "min_age", int(lo_s))
    await update_profile_field(call.from_user.id, "max_age", int(hi_s))
    await call.answer(f"Возраст: {lo_s}–{hi_s}")
    await render_filters(call, bot, call.from_user.id)


@router.message(EditStates.edit_age_range, F.text)
async def msg_flt_age_custom(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user:
        return
    raw = message.text.replace(" ", "").replace("–", "-")
    if "-" not in raw:
        await message.answer("⚠️ Введите диапазон через дефис, например: <code>18-24</code>", parse_mode="HTML")
        return
    a, b = raw.split("-", 1)
    if not (a.isdigit() and b.isdigit()):
        await message.answer("⚠️ Введите два числа, например: <code>18-24</code>", parse_mode="HTML")
        return
    lo, hi = sorted([max(18, min(99, int(a))), max(18, min(99, int(b)))])
    await state.clear()
    await update_profile_field(message.from_user.id, "min_age", lo)
    await update_profile_field(message.from_user.id, "max_age", hi)
    await render_filters(message, bot, message.from_user.id)


# Old leaderboard buttons redirect to the main menu.
@router.callback_query(F.data.startswith("top:"))
async def cb_old_top(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    await call.answer("Раздел удалён")
    await render_main_menu(call, bot, call.from_user.id, state)


# ================= ПАНЕЛЬ ВЛАДЕЛЬЦА (/owner dvinchik) =================
@router.callback_query(F.data == "nav:owner")
async def cb_nav_owner(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not is_owner(call.from_user.id):
        await call.answer("Доступно только владельцу", show_alert=True)
        return
    await state.clear()
    await render_owner_panel(call, bot)
    await call.answer()


async def render_owner_panel(target, bot):
    if not is_owner(target.from_user.id): return
    gs=await get_global_stats()
    text=(f'<b>Админ-панель</b>\n\nПользователи: {gs["users"]}\nАктивные анкеты: {gs["profiles_active"]}\nЛайки: {gs["likes"]}\nВзаимные симпатии: {gs["matches"]}\nЖалобы: {gs["open_reports"]}')
    rows=[[make_btn('Пользователи',callback_data='own:users:0'),make_btn('Поиск по ID',callback_data='own:search')],
          [make_btn('Жалобы',callback_data='own:reports'),make_btn('Рассылка',callback_data='own:bcast',style='primary')],
          [make_btn('Каналы подписки',callback_data='own:channels'),make_btn('Обновить',callback_data='nav:owner')],
          [make_btn('Главное меню',callback_data='nav:main')]]
    await send_or_edit_section(target,bot,'owner',text,InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith('own:users:'))
async def owner_users(call: CallbackQuery, bot: Bot):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    page=max(0,int(call.data.split(':')[-1])); size=10
    async with aiosqlite.connect(DB_PATH,timeout=20) as db:
        db.row_factory=aiosqlite.Row
        async with db.execute('SELECT user_id,full_name,is_banned FROM users WHERE is_demo=0 ORDER BY created_at DESC,user_id DESC LIMIT ? OFFSET ?',(size+1,page*size)) as cur:
            items=await cur.fetchall()
    rows=[[make_btn(('Заблокирован: ' if r['is_banned'] else '')+str(r['full_name'] or r['user_id'])[:40],callback_data=f'own:user:{r["user_id"]}')] for r in items[:size]]
    nav=[]
    if page: nav.append(make_btn('Назад',callback_data=f'own:users:{page-1}'))
    if len(items)>size: nav.append(make_btn('Далее',callback_data=f'own:users:{page+1}'))
    if nav: rows.append(nav)
    rows.append([make_btn('Админ-панель',callback_data='nav:owner')])
    await send_or_edit_section(call,bot,'owner',f'<b>Пользователи</b>\nСтраница {page+1}',InlineKeyboardMarkup(inline_keyboard=rows)); await call.answer()

async def owner_user_card(target,bot,uid):
    r=await get_user_row(uid)
    rows=[]
    if not r: text='Пользователь не найден.'
    else:
        p=await get_profile(uid)
        text=f'<b>{html.escape(r["full_name"] or str(uid))}</b>\nID: <code>{uid}</code>\nСтатус: '+('Заблокирован' if r['is_banned'] else 'Доступ разрешён')
        if p: text+=f'\nАнкета: {html.escape(p["name"])}, {p["age"]}\nГород: {html.escape(p["city"])}'
        if not is_owner(uid): rows.append([make_btn('Разблокировать' if r['is_banned'] else 'Заблокировать',callback_data=f'own:status:{uid}:{0 if r["is_banned"] else 1}',style='danger' if not r['is_banned'] else 'success')])
    rows.append([make_btn('Пользователи',callback_data='own:users:0'),make_btn('Админ-панель',callback_data='nav:owner')])
    await send_or_edit_section(target,bot,'owner',text,InlineKeyboardMarkup(inline_keyboard=rows))

@router.callback_query(F.data.startswith('own:user:'))
async def owner_user(call: CallbackQuery,bot: Bot):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    await owner_user_card(call,bot,int(call.data.split(':')[-1])); await call.answer()

@router.callback_query(F.data.startswith('own:status:'))
async def owner_status(call: CallbackQuery,bot: Bot):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    _,_,uid,flag=call.data.split(':'); uid=int(uid)
    if is_owner(uid) or flag not in ('0','1'): return await call.answer('Действие недоступно',show_alert=True)
    await set_user_banned(uid,flag=='1'); await owner_user_card(call,bot,uid); await call.answer('Сохранено')

@router.callback_query(F.data=='own:search')
async def owner_search(call: CallbackQuery,bot: Bot,state: FSMContext):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    await state.set_state(EditStates.owner_search)
    await send_or_edit_section(call,bot,'owner','Отправь Telegram ID пользователя.',InlineKeyboardMarkup(inline_keyboard=[[make_btn('Отмена',callback_data='nav:owner')]])); await call.answer()

@router.message(EditStates.owner_search,F.text)
async def owner_search_message(message: Message,bot: Bot,state: FSMContext):
    if not is_owner(message.from_user.id): return
    raw=message.text.strip()
    if not raw.isdigit() or len(raw)>16: return await message.answer('Введи числовой Telegram ID.')
    await state.clear(); await owner_user_card(message,bot,int(raw))

@router.callback_query(F.data=='own:channels')
async def owner_channels(call: CallbackQuery,bot: Bot):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    rows=[[make_btn('Добавить канал',callback_data='own:add_op')]]
    for g in (await list_global_op())[:80]: rows.append([make_btn('Удалить: '+g['title'][:45],callback_data=f'own:del_op:{g["id"]}')])
    rows.append([make_btn('Админ-панель',callback_data='nav:owner')]); await send_or_edit_section(call,bot,'owner','<b>Каналы подписки</b>',InlineKeyboardMarkup(inline_keyboard=rows)); await call.answer()


@router.callback_query(F.data == "own:reports")
async def cb_own_reports(call: CallbackQuery, bot: Bot) -> None:
    if not is_owner(call.from_user.id):
        return
    reps = await fetch_open_reports(limit=1)
    if not reps:
        await call.answer("Открытых жалоб нет!", show_alert=True)
        return
    r = reps[0]
    text = (
        f" <b>Жалоба #{r['id']}</b>\n\n"
        f"👤 На кого: <b>{html.escape(r.get('target_name') or str(r['target_id']))}</b> "
        f"(ID <code>{r['target_id']}</code>)\n"
        f"📌 Причина: <b>{html.escape(r['reason'])}</b>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                make_btn("⛔  Забанить профиль", callback_data=f"own:ban:{r['id']}:{r['target_id']}", style="danger"),
                make_btn("  Отклонить жалобу", callback_data=f"own:okrep:{r['id']}", style="success"),
            ],
            [make_btn("  В панель владельца", callback_data="nav:owner")],
        ]
    )
    await send_or_edit_section(call, bot, "owner", text, kb)
    await call.answer()


@router.callback_query(F.data.startswith("own:ban:"))
async def cb_own_ban(call: CallbackQuery, bot: Bot) -> None:
    if not is_owner(call.from_user.id):
        return
    _, _, rid_s, tid_s = call.data.split(":")
    if is_owner(int(tid_s)):
        await call.answer("Нельзя заблокировать владельца.",show_alert=True)
        return
    await set_user_banned(int(tid_s), True)
    await resolve_report(int(rid_s), "banned")
    await call.answer("Пользователь заблокирован!")
    await render_owner_panel(call, bot)


@router.callback_query(F.data.startswith("own:okrep:"))
async def cb_own_okrep(call: CallbackQuery, bot: Bot) -> None:
    if not is_owner(call.from_user.id):
        return
    await resolve_report(int(call.data.split(":")[2]), "closed")
    await call.answer("Жалоба закрыта")
    await render_owner_panel(call, bot)


@router.callback_query(F.data == "own:add_op")
async def cb_own_add_op(call: CallbackQuery, bot: Bot, state: FSMContext) -> None:
    if not is_owner(call.from_user.id):
        return
    await state.set_state(EditStates.owner_global_op)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[make_btn("  Отмена", callback_data="nav:owner")]]
    )
    await send_or_edit_section(
        call,
        bot,
        "owner",
        "📢 <b>Добавление обязательной подписки на /start</b>\n\n"
        "Отправьте одной строкой:\n"
        "<code>@channel | Название кнопки | https://t.me/channel</code>",
        kb,
    )
    await call.answer()


@router.message(EditStates.owner_global_op, F.text)
async def msg_own_save_op(message: Message, bot: Bot, state: FSMContext) -> None:
    if not message.from_user or not is_owner(message.from_user.id):
        return
    parts = [p.strip() for p in message.text.split("|")]
    if len(parts) < 3 or not parts[2].startswith("http"):
        await message.answer("Формат: <code>@channel | Наш канал | https://t.me/channel</code>", parse_mode="HTML")
        return
    await state.clear()
    await add_global_op(parts[0], parts[1], parts[2])
    await render_owner_panel(message, bot)


@router.callback_query(F.data.startswith("own:del_op:"))
async def cb_own_del_op(call: CallbackQuery, bot: Bot) -> None:
    if not is_owner(call.from_user.id):
        return
    await delete_global_op(int(call.data.split(":")[2]))
    await call.answer("ОП удалена")
    await render_owner_panel(call, bot)


async def news_settings(target,bot,uid):
    async with aiosqlite.connect(DB_PATH,timeout=20) as db:
        async with db.execute('SELECT 1 FROM news_subscriptions WHERE user_id=?',(uid,)) as cur: enabled=bool(await cur.fetchone())
    await send_or_edit_section(target,bot,'main','<b>Новости бота</b>\n\n'+('Подписка включена.' if enabled else 'Подписка выключена.')+'\nУведомления о симпатиях не зависят от этой настройки.',InlineKeyboardMarkup(inline_keyboard=[[make_btn('Отписаться' if enabled else 'Подписаться',callback_data='news:off' if enabled else 'news:on')],[make_btn('Главное меню',callback_data='nav:main')]]))

@router.callback_query(F.data.startswith('news:'))
async def news_callback(call: CallbackQuery,bot: Bot):
    uid=call.from_user.id
    if call.data in ('news:on','news:off'):
        async with aiosqlite.connect(DB_PATH,timeout=20) as db:
            await db.execute('INSERT OR IGNORE INTO news_subscriptions VALUES (?)' if call.data=='news:on' else 'DELETE FROM news_subscriptions WHERE user_id=?',(uid,)); await db.commit()
    await news_settings(call,bot,uid); await call.answer()

@router.callback_query(F.data=='own:bcast')
async def cb_own_bcast(call: CallbackQuery,bot: Bot,state: FSMContext):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    await state.set_state(EditStates.owner_broadcast)
    await send_or_edit_section(call,bot,'owner','<b>Новая рассылка</b>\n\nПришли сообщение, фото, видео или GIF. Получат только подписчики новостей.',InlineKeyboardMarkup(inline_keyboard=[[make_btn('Отмена',callback_data='nav:owner')]])); await call.answer()

@router.message(EditStates.owner_broadcast)
async def msg_own_bcast_go(message: Message,bot: Bot,state: FSMContext):
    if not is_owner(message.from_user.id): return
    if message.media_group_id or not (message.text or message.photo or message.video or message.animation or message.document): return await message.answer('Пришли одно сообщение без альбома.')
    preview=await bot.copy_message(chat_id=message.chat.id,from_chat_id=message.chat.id,message_id=message.message_id)
    async with aiosqlite.connect(DB_PATH,timeout=20) as db:
        async with db.execute('SELECT COUNT(*) FROM news_subscriptions n JOIN users u ON u.user_id=n.user_id WHERE u.is_banned=0 AND u.is_demo=0') as cur: count=(await cur.fetchone())[0]
    nonce=secrets.token_hex(5)
    await state.set_state(EditStates.owner_broadcast_confirm); await state.update_data(preview=preview.message_id,nonce=nonce)
    await message.answer(f'<b>Предпросмотр готов</b>\nПолучателей: {count}',parse_mode='HTML',reply_markup=InlineKeyboardMarkup(inline_keyboard=[[make_btn('Отправить',callback_data='own:send:'+nonce,style='success')],[make_btn('Отмена',callback_data='nav:owner')]]))

@router.callback_query(F.data.startswith('own:send:'))
async def owner_broadcast_send(call: CallbackQuery,bot: Bot,state: FSMContext):
    if not is_owner(call.from_user.id): return await call.answer('Нет доступа',show_alert=True)
    data=await state.get_data()
    if await state.get_state()!=EditStates.owner_broadcast_confirm.state or data.get('nonce')!=call.data.split(':')[-1]: return await call.answer('Подтверждение устарело',show_alert=True)
    await state.clear(); await call.answer('Рассылка запущена')
    async with aiosqlite.connect(DB_PATH,timeout=20) as db:
        async with db.execute('SELECT n.user_id FROM news_subscriptions n JOIN users u ON u.user_id=n.user_id WHERE u.is_banned=0 AND u.is_demo=0') as cur: ids=[r[0] for r in await cur.fetchall()]
    ok=failed=0
    for uid in ids:
        async with aiosqlite.connect(DB_PATH,timeout=20) as db:
            async with db.execute('SELECT 1 FROM news_subscriptions n JOIN users u ON u.user_id=n.user_id WHERE n.user_id=? AND u.is_banned=0',(uid,)) as cur:
                if not await cur.fetchone(): continue
        for attempt in range(2):
            try:
                await bot.copy_message(chat_id=uid,from_chat_id=call.message.chat.id,message_id=data['preview'],reply_markup=InlineKeyboardMarkup(inline_keyboard=[[make_btn('Отписаться',callback_data='news:off')]])); ok+=1; break
            except TelegramRetryAfter as e:
                if attempt==0: await asyncio.sleep(e.retry_after+1)
                else: failed+=1
            except Exception: failed+=1; break
        await asyncio.sleep(.15)
    await call.message.answer(f'Рассылка завершена.\nДоставлено: {ok}\nНе доставлено: {failed}'); await render_owner_panel(call,bot)


# ================= НИЖНЯЯ КЛАВИАТУРА =================
async def extras(message,bot,uid):
    _UI.pop(uid,None)
    await remove_keys(message,bot,'Дополнительно')
    likes=await count_pending_incoming_likes(uid)
    rows=[[make_btn(f'❤️ Симпатии ({likes})',callback_data='nav:likes')],
          [make_btn('Взаимные симпатии',callback_data='nav:matches')],
          [make_btn('Настройки поиска',callback_data='nav:filters')],
          [make_btn('Уведомления',callback_data='news:settings')]]
    if is_owner(uid): rows.append([make_btn('Админ-панель',callback_data='nav:owner')])
    rows.append([make_btn('Назад',callback_data='nav:main')])
    await message.answer('Выбери действие.',reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

@router.message(Command('menu','profile','likes'))
async def quick_menu(message: Message,bot: Bot,state: FSMContext):
    uid=message.from_user.id
    if not await ensure_access(message,bot,uid): return
    await state.clear()
    cmd=message.text.split()[0].split('@')[0]
    if cmd=='/profile': return await render_my_profile(message,bot,uid)
    if cmd=='/likes':
        _UI.pop(uid,None)
        await remove_keys(message,bot,'❤️ Симпатии')
        return await render_incoming_likes(message,bot,uid)
    await render_main_menu(message,bot,uid,state)

@router.message(StateFilter(None),F.text)
async def reply_navigation(message: Message,bot: Bot,state: FSMContext):
    uid=message.from_user.id
    text=message.text.strip()
    screen,cid=_UI.get(uid,('',None))
    if not await ensure_access(message,bot,uid):
        _UI.pop(uid,None)
        return
    if text in (BACK,'💤'):
        return await render_main_menu(message,bot,uid,state,sleeping=text=='💤')
    if screen in ('main','profile'):
        if text in ('1','1 🚀'):
            await message.answer('✨🔍')
            return await render_feed_next(message,bot,uid)
        if screen=='profile':
            if text=='2':
                _UI.pop(uid,None)
                await state.clear()
                await state.set_state(RegStates.age)
                return await remove_keys(message,bot,'Сколько тебе лет? Введи возраст от 14 до 99. Для 14–17 лет — отдельный клуб интересов; знакомства с 18 лет.')
            if text=='3': return await ask_edit_media(message,bot,state,uid)
            if text=='4': return await ask_edit_bio(message,bot,state,uid)
        else:
            if text=='2': return await render_my_profile(message,bot,uid)
            if text=='3':
                prof=await get_profile(uid)
                if local_profile(prof) and not prof['is_active']:
                    await update_profile_field(uid,'is_active',1)
                    return await render_main_menu(message,bot,uid,state)
                return await reply_screen(message,bot,uid,'hide','Скрыть анкету из поиска?',reply_keys(['Да, скрыть'],[BACK]))
            if text=='4': return await extras(message,bot,uid)
    if screen=='hide' and text=='Да, скрыть':
        await update_profile_field(uid,'is_active',0)
        return await render_main_menu(message,bot,uid,state)
    if screen=='hidden' and text=='Включить анкету':
        await update_profile_field(uid,'is_active',1)
        return await render_feed_next(message,bot,uid)
    if screen=='empty':
        if text=='Смотреть заново':
            await clear_passed_candidates(uid)
            return await render_feed_next(message,bot,uid)
        if text=='Настройки поиска':
            _UI.pop(uid,None)
            await remove_keys(message,bot,'Настройки')
            return await render_filters(message,bot,uid)
    if screen=='feed' and cid and text in ('❤️','👎','💌','Пожаловаться'):
        # Только текущая анкета; повторный лайк отсекается базой.
        prof=await get_profile(cid)
        if not local_profile(prof) or not prof['is_active'] or await is_user_banned(cid):
            return await render_feed_next(message,bot,uid)
        if text=='💌':
            await state.set_state(EditStates.like_letter)
            await state.update_data(letter_target_id=cid)
            return await reply_screen(message,bot,uid,'letter','Напиши короткое сообщение (до 200 символов).',reply_keys([BACK]))
        if text=='Пожаловаться':
            return await reply_screen(message,bot,uid,'report','Выбери причину жалобы.',reply_keys(['Фейк / Бот','Спам / Реклама'],['Неприемлемый контент'],[BACK]),cid)
        added,mutual=await record_interaction(uid,cid,'like' if text=='❤️' else 'pass')
        if mutual:
            return await _notify_match_and_continue(message,bot,uid,cid)
        if text=='❤️' and not added:
            await message.answer('Лайк уже поставлен или анкета недоступна.')
        if added:
            sender=await get_profile(uid)
            if sender: await _notify_incoming_like(bot,cid,sender,'')
        return await render_feed_next(message,bot,uid)
    if screen=='report' and cid and text in ('Фейк / Бот','Спам / Реклама','Неприемлемый контент'):
        await create_report(uid,cid,text)
        await record_interaction(uid,cid,'pass')
        await message.answer('Жалоба отправлена.')
        return await render_feed_next(message,bot,uid)
    await render_main_menu(message,bot,uid,state)

# ================= ЗАПУСК БОТА =================
async def main() -> None:
    logger.info('Запуск: подготовка базы данных…')
    logger.info('База данных: %s', DB_PATH)
    await init_db()
    if '--self-test' in sys.argv:
        await upsert_user(101,'test_a','Test A')
        await upsert_user(102,'test_b','Test B')
        await save_profile(101,'А',20,'m','any',LOCAL_CITY,'','photo','')
        await save_profile(102,'Б',20,'f','any',LOCAL_CITY,'','photo','')
        await upsert_user(103,'test_c','Test C')
        await save_profile(103,'В',20,'f','any',LOCAL_CITY,'','photo','')
        async with aiosqlite.connect(DB_PATH) as db:
            await db.execute("UPDATE profiles SET city='Москва',city_norm='москва',any_city=1 WHERE user_id=103")
            await db.execute("UPDATE profiles SET any_city=1 WHERE user_id=101")
            await db.commit()
        assert (await fetch_next_candidate(101))['user_id']==102
        assert await fetch_next_candidate(103) is None
        assert await record_interaction(101,103,'like')==(False,False)
        await update_profile_field(101,'city','Москва')
        assert (await get_profile(101))['city']==LOCAL_CITY
        await update_profile_field(101,'any_city',1)
        assert (await get_profile(101))['any_city']==0
        try:
            await save_profile(104,'Г',20,'m','any','Москва','','photo','')
        except ValueError:
            pass
        else:
            raise AssertionError('other city accepted')
        assert await record_interaction(101,102,'like')==(True,False)
        assert await record_interaction(102,101,'like')==(True,True)
        assert await record_interaction(102,101,'like')==(False,False)
        assert len(await list_user_matches(101))==1
        await set_user_banned(102,True)
        assert not await list_user_matches(101)
        print('DVINCHIK_SELF_TEST_OK')
        return


    token = BOT_TOKEN
    if not token:
        token_path = BASE_DIR / 'token.txt'
        if token_path.is_file():
            token = token_path.read_text(encoding='utf-8-sig').strip()
    if not token and sys.stdin is not None and sys.stdin.isatty():
        import getpass
        token = getpass.getpass('Введи токен от @BotFather: ').strip()
        if token:
            try:
                token_path.write_text(token,encoding='utf-8')
                if os.name!='nt': token_path.chmod(0o600)
            except OSError: pass
    if not token:
        logger.error('Укажи BOT_TOKEN в переменных окружения хостинга или в локальном token.txt.')
        raise SystemExit(1)
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
        logger.error('Неверный формат BOT_TOKEN. Укажи токен от BotFather без кавычек и пробелов.')
        raise SystemExit(1)
    bot = Bot(token=token)
    # Последовательная обработка событий одного пользователя защищает FSM.
    dp = Dispatcher(events_isolation=SimpleEventIsolation())
    dp.include_router(router)

    try:
        # На контейнере сеть может быть недоступна сразу после старта.
        delay = 2
        drop = os.getenv('DROP_PENDING_UPDATES', '0') == '1'
        while True:
            try:
                me = await bot.get_me()
                await bot.delete_webhook(drop_pending_updates=drop)
                break
            except TelegramRetryAfter as exc:
                logger.warning('Telegram ограничил запросы. Повтор через %s сек.', exc.retry_after)
                await asyncio.sleep(max(1, exc.retry_after))
            except (TelegramNetworkError, TelegramServerError, asyncio.TimeoutError, OSError):
                logger.warning('Нет связи с Telegram. Повтор через %s сек.', delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
        logger.info("Бот %s (@%s) успешно запущен!", BOT_TITLE, me.username)
        if not STATIC_OWNER_IDS and not OWNER_SECRET and not _RUNTIME_OWNERS:
            logger.warning('Владелец не настроен: укажи OWNER_IDS (свой Telegram ID) или OWNER_SECRET в окружении.')
        else:
            logger.info('Панель владельца: /owner')
        # Сохраняем накопленные обновления по умолчанию. Сброс — только по явной настройке.
        if drop:
            logger.warning('Очередь старых обновлений сброшена по настройке DROP_PENDING_UPDATES=1.')
        kwargs = dict(allowed_updates=['message', 'callback_query', 'chat_join_request'])
        # Старые версии aiogram не имеют tasks_concurrency_limit: безопасный откат.
        if 'tasks_concurrency_limit' in inspect.signature(dp.start_polling).parameters:
            kwargs['tasks_concurrency_limit'] = 16
        else:
            kwargs['handle_as_tasks'] = False
        logger.info('Polling активен. Подробные INFO по каждому Update скрыты.')
        await dp.start_polling(bot, **kwargs)

    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print('Бот остановлен.', flush=True)
    except TelegramUnauthorizedError:
        logger.error('Токен отклонён Telegram. Проверь BOT_TOKEN и получи новый в BotFather.')
        sys.exit(1)
    except TelegramConflictError:
        logger.error('Конфликт 409: останови другие копии бота с этим токеном.')
        sys.exit(1)
    except Exception as exc:
        logger.error('Ошибка запуска: %s. Проверь настройки, сеть, права на папку и зависимости.', type(exc).__name__)
        if sys.stdin is not None and sys.stdin.isatty():
            try:
                input('Нажми Enter для выхода…')
            except (EOFError, KeyboardInterrupt):
                pass
        sys.exit(1)
