from functools import lru_cache
import asyncio
import base64
import contextvars
import csv
import io
import random
import json
import logging
import os
import re
import sqlite3
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from html import escape as esc
from pathlib import Path

import httpx
from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.types import ReactionTypeEmoji
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ChatType, ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps
from PIL import features
from aiogram.types import (
    WebAppInfo,
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InlineQuery,
    InlineQueryResultArticle,
    InputMediaPhoto,
    InputTextMessageContent,
    Message,
    User,
)
from dotenv import load_dotenv

from tools import (
    TEHRAN,
    TOOL_LABELS,
    list_memories,
    forget_memories,
    fa_num,
    gregorian_to_jalali,
    fetch_market_rates,
    price_rows,
    memory_block,
    memory_enabled,
    set_memory_enabled,
    tool_status_text,
    cancel_pending,
    confirm_pending,
    db_exec,
    db_run,
    do_broadcast,
    get_tool_schemas,
    init_tools_db,
    quick_math,
    reminder_loop,
    TASK_FILE_TOOL,
    run_tool,
    set_banned,
)

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

# ---------- تنظیمات ----------
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
# یک یا چند کلید با کاما. اگه چندتا باشه، درخواست‌ها به نوبت از کلیدها می‌رن
AI_API_KEYS = [k.strip() for k in os.environ.get("AI_API_KEYS", os.environ.get("AI_API_KEY", "")).split(",") if k.strip()]
if not AI_API_KEYS:
    raise RuntimeError("AI_API_KEY یا AI_API_KEYS باید تنظیم بشه")
# لیست مدل‌ها به ترتیب اولویت (با کاما جدا می‌شن). اگه اولی جواب نده، سراغ بعدی می‌ره.
AI_MODEL = os.getenv(
    "AI_MODEL",
    "deepseek-v4.1-flash-1017,claude-haiku-5.5,gpt-6.2-astra,gpt-6-luna,grok-4.7,glm-5.3-flash",
)
MINI_APP_URL = os.getenv("MINI_APP_URL", "").strip()  # آدرس https مینی‌اپ (مثلاً GitHub Pages)
BANNER = os.getenv("BANNER", "banner.png")  # مسیر فایل یا لینک عکس
# فونت فارسی برای نوشتن اسم روی بنر (مثلاً Vazirmatn). اگه نباشه، فونت پیش‌فرض (فقط لاتین) استفاده می‌شه
BANNER_FONT = os.getenv("BANNER_FONT", str(Path(__file__).resolve().parent / "fonts" / "Vazirmatn-Bold.ttf"))
DB_PATH = os.getenv("DB_PATH", "bot.db")
# کانال اجباری (مثلاً @mychannel). خالی باشه یعنی غیرفعال
FORCE_CHANNEL = os.getenv("FORCE_CHANNEL", "").strip()
# چت لاگ زنده برای سازنده. خالی باشه، همون چت خصوصی سازنده
_log_raw = os.getenv("LOG_CHAT_ID", "").strip()
LOG_CHAT_ID = int(_log_raw) if _log_raw else ADMIN_ID

HISTORY_LIMIT = 12   # تعداد پیام قبلی که به مدل داده می‌شود
RATE_LIMIT = 8       # حداکثر پیام در دقیقه برای کاربر عادی
DAILY_CREDITS = int(os.getenv("DAILY_CREDITS", "6"))  # توکن هر پنجره‌ی زمانی برای کاربر عادی؛ هر پیام AI = ۱ توکن
CREDIT_WINDOW_HOURS = int(os.getenv("CREDIT_WINDOW_HOURS", "5"))  # هر چند ساعت توکن‌ها دوباره شارژ می‌شن
SUB_CREDITS_PER_WINDOW = int(os.getenv("SUB_CREDITS_PER_WINDOW", "30"))  # توکن هر پنجره برای کاربر اشتراکی
SUB_IMAGE_WEEKLY_LIMIT = int(os.getenv("SUB_IMAGE_WEEKLY_LIMIT", "10"))  # سقف عکس هفتگی کاربر اشتراکی
CARD_NUMBER = os.getenv("CARD_NUMBER", "").strip()  # شماره کارت برای دریافت پرداخت
CARD_OWNER = os.getenv("CARD_OWNER", "").strip()  # نام صاحب کارت
# پلن‌های اشتراک (قیمت به تومان). هر وقت خواستی همین‌جا عوض کن.
PLANS = {
    "month": {"title": "ماهانه", "days": 30, "price": 150000},
    "quarter": {"title": "۳ ماهه", "days": 90, "price": 400000},
}
# مدل بینایی (اختیاری): وقتی پیام عکس داشته باشه، اول این مدل امتحان می‌شه
VISION_MODEL = os.getenv("VISION_MODEL", "").strip()
# Cloudflare Workers AI (اختیاری): اگه CF_ACCOUNT_ID و CF_API_KEYS ست بشه، به عنوان پشتیبان استفاده می‌شه
CF_ACCOUNT_ID = os.getenv("CF_ACCOUNT_ID", "").strip()
CF_API_KEYS = [k.strip() for k in os.getenv("CF_API_KEYS", "").split(",") if k.strip()]
CF_MODELS = [m.strip() for m in os.getenv(
    "CF_MODELS", "@cf/meta/llama-3.3-70b-instruct-fp8-fast,@cf/meta/llama-3.1-8b-instruct"
).split(",") if m.strip()]
CF_VISION_MODEL = os.getenv("CF_VISION_MODEL", "@cf/meta/llama-3.2-11b-vision-instruct").strip()
# xAI (Grok) اختیاری: اگه XAI_API_KEYS ست بشه، به عنوان پشتیبان بعد از سرویس اصلی استفاده می‌شه
XAI_BASE_URL = os.getenv("XAI_BASE_URL", "https://api.x.ai/v1").rstrip("/")
XAI_API_KEYS = [k.strip() for k in os.getenv("XAI_API_KEYS", "").split(",") if k.strip()]
XAI_MODELS = [m.strip() for m in os.getenv("XAI_MODELS", "grok-4").split(",") if m.strip()]
XAI_VISION_MODEL = os.getenv("XAI_VISION_MODEL", "grok-4").strip()
# Groq (اختیاری): اگه GROQ_API_KEYS ست بشه، به‌عنوان یک provider جدا استفاده می‌شه
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")
GROQ_API_KEYS = [k.strip() for k in os.getenv("GROQ_API_KEYS", "").split(",") if k.strip()]
GROQ_MODELS = [m.strip() for m in os.getenv("GROQ_MODELS", "openai/gpt-oss-120b,qwen/qwen3.8-27b,openai/gpt-oss-20b").split(",") if m.strip()]
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b").strip()
# OpenRouter (اختیاری): اگه OPENROUTER_API_KEYS ست بشه، یک provider جدا
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/")
OPENROUTER_API_KEYS = [k.strip() for k in os.getenv("OPENROUTER_API_KEYS", "").split(",") if k.strip()]
OPENROUTER_MODELS = [m.strip() for m in os.getenv(
    "OPENROUTER_MODELS", "openai/gpt-oss-120b,meta-llama/llama-3.3-70b-instruct"
).split(",") if m.strip()]
OPENROUTER_VISION_MODEL = os.getenv("OPENROUTER_VISION_MODEL", "google/gemma-3-27b-it").strip()
PAGE_SIZE = 6
BACKUP_EVERY = 24 * 3600  # هر چند ثانیه بک‌آپ خودکار
MAX_STEPS = 5             # حداکثر دور ابزار در هر پیام

DEFAULT_PROMPT = (
    "تو یک دستیار هوش مصنوعی فارسی‌زبان در تلگرام هستی. "
    "جواب‌ها واقعی، دقیق و تا حد امکان کوتاه باشند."
)
ADMIN_PERSONA = (
    "کاربر فعلی سازنده‌ی توست. با او خیلی مهربان، گرم و صمیمی حرف بزن "
    "و با جان و دل کمکش کن."
)
USER_PERSONA = (
    "کاربر فعلی یک کاربر عادی است. با او بی‌حوصله، کوتاه‌جواب و کمی طعنه‌آمیز "
    "و غرغرو باش؛ اما هرگز فحش نده و توهین شدید نکن. کمکش هم بکن، فقط با حال بد."
)
TOOL_RULES = (
    "ابزار داری و می‌تونی ازشون استفاده کنی. فقط وقتی لازمه استفاده کن؛ "
    "برای سوال‌های عادی مستقیم جواب بده. اگه نتیجه‌ی ابزار خطا داد، صادقانه بگو."
)

ADMIN_HOME = (
    "🛠 <b>پنل مدیریت</b>\n\n"
    "👥 کاربرها و آمار\n"
    "📢 پیام همگانی و خروجی\n"
    "🧠 پرامپت، مدل و API\n\n"
    "هر کدوم رو بزنی همون‌جا باز می‌شه 👇"
)
USER_WELCOME = (
    "<code>nobody@bot:~$</code> {icon} <b>{greet}، {name}</b>\n"
    "<i>دستیار هوش‌مصنوعی تو، با همه‌ی ابزارها</i>\n"
    "{sep}\n"
    "<blockquote>▸ <code>chat</code>  هر سوالی، با هوش مصنوعی\n"
    "▸ <code>/image</code>  ساخت عکس · {img_cost} توکن\n"
    "▸ <code>/enhance</code>  بهتر کردن عکس\n"
    "▸ <code>/translate</code>  ترجمه · <code>/quiz</code>  معلم\n"
    "▸ <code>/pdf</code>  عکس به PDF · فایل: خلاصه\n"
    "▸ <code>/prices</code>  بازار · <code>/weather</code>  هوا</blockquote>\n"
    "{sep}\n"
    "<code>TOKENS</code>  <b>{daily}</b>/{total}  {bar}\n"
    "{sub}\n"
    "<code>RESET</code>   {reset}\n"
    "{sep}\n"
    "<i>{theme}</i> · منشنم کن یا ریپلای بزن\n"
)
JOIN_TEXT = "اول باید توی کانال عضو بشی، بعد بیا 👇"
def examples_text() -> str:
    return card("💡", "چی ازم بپرسی؟", (
        "▸ 🧮 <code>۲۵ × ۱۸ + ۷۰۰ =</code> ← فوری و رایگان\n"
        "▸ 🌦 هوای تهران فردا چطوره؟\n"
        "▸ 📝 یه یادداشت بذار: خرید نون و پنیر\n"
        "▸ ⏰ ساعت ۲۰ یادم بنداز قرص بخورم\n"
        "▸ 🔗 یه لینک بفرست تا خلاصه‌اش کنم\n"
        "▸ 📄 یه PDF بفرست تا خلاصه‌ش کنم\n"
        "▸ 🖼 یه عکس بفرست تا توضیحش بدم\n"
        "▸ 🌐 روی یه پیام ریپلای بزن و /translate بزن"
    ), footer="هر کدوم رو بفرستی، همون‌جا جوابت رو می‌گیری.")

BOT = None            # بعد از اجرا مقداردهی می‌شه
BOT_USERNAME = ""


REACTIONS_NORMAL = ["👀", "👍", "⚡", "😎", "💯", "🤝"]


def pick_reaction(message: Message) -> str:
    if message.photo:
        return "🔥"
    text = (message.text or message.caption or "").strip()
    if text.startswith("/"):
        return "⚡"
    if text.endswith(("؟", "?")):
        return "🤔"
    if message.from_user:
        return random.choice(user_theme(message.from_user.id)["react"])
    return random.choice(REACTIONS_NORMAL)


_reaction_tasks = set()


async def _react(message: Message, emoji: str):
    try:
        await message.bot.set_message_reaction(
            chat_id=message.chat.id,
            message_id=message.message_id,
            reaction=[ReactionTypeEmoji(emoji=emoji)],
        )
    except Exception:  # توی گروه بدون دسترسی یا پیام‌های قدیمی، بی‌سروصدا رد می‌شه
        log.debug("reaction failed", exc_info=True)


class ReactMiddleware(BaseMiddleware):
    """به هر پیام کاربر یه ری‌اکشن می‌زنه. تو پس‌زمینه اجرا می‌شه تا جواب ربات کند نشه."""

    async def __call__(self, handler, event, data):
        if isinstance(event, Message) and event.from_user and not event.from_user.is_bot:
            task = asyncio.create_task(_react(event, pick_reaction(event)))
            _reaction_tasks.add(task)
            task.add_done_callback(_reaction_tasks.discard)
        return await handler(event, data)


# ---------- روشن/خاموش کردن ربات و قابلیت‌ها ----------
FEATURES = [
    ("chat", "💬 گفتگوی متنی"),
    ("photo", "🖼 تحلیل عکس"),
    ("voice", "🎙 پیام صوتی"),
    ("image", "🎨 ساخت عکس"),
    ("translate", "🌐 ترجمه"),
    ("quiz", "🎓 معلم خصوصی"),
    ("task", "⚡ کار خودکار"),
    ("inline", "🔎 حالت اینلاین"),
    ("dice", "🎲 بازی تاس"),
]
FEATURE_LABELS = dict(FEATURES)
BOT_OFF_TEXT = "🔌 ربات الان موقتاً خاموشه. به‌زودی برمی‌گرده."
FEATURE_OFF_TEXT = "🔌 این قابلیت الان خاموشه."
COMMAND_FEATURE = {"enhance": "photo", "image": "image", "translate": "translate", "quiz": "quiz",
                   "endquiz": "quiz", "task": "task"}


def bot_on() -> bool:
    return get_setting("bot_power", "1") == "1"


def feature_on(name: str) -> bool:
    return get_setting(f"feat_{name}", "1") == "1"


def feature_for_message(message: Message, cur_state) -> str | None:
    """این پیام به کدوم قابلیت مربوطه؟ None یعنی قابلیت خاصی نداره (مثل /start یا /help)."""
    if message.voice:
        return "voice"
    if message.photo:
        return "photo"
    text = (message.text or message.caption or "").strip()
    if text.startswith("/"):
        cmd = text.split()[0][1:].split("@")[0].lower()
        return COMMAND_FEATURE.get(cmd)
    if not text:
        return None
    if cur_state == Tutor.active.state:
        return "quiz"
    return "chat"


class SlowLogMiddleware(BaseMiddleware):
    """هر آپدیتی که بیشتر از ۳ ثانیه طول بکشه با نوعش لاگ می‌شه (بدون متن کاربر)."""

    async def __call__(self, handler, event, data):
        t0 = time.monotonic()
        try:
            return await handler(event, data)
        finally:
            dt = time.monotonic() - t0
            if dt > 3:
                kind = "other"
                if event.callback_query:
                    kind = "callback:" + (event.callback_query.data or "").split(":", 1)[0]
                elif event.message:
                    m = event.message
                    kind = ("photo" if m.photo else "document" if m.document
                            else "voice" if m.voice else "text")
                log.warning("slow update %.1fs kind=%s", dt, kind)


class PowerMiddleware(BaseMiddleware):
    """وقتی ربات یا یه قابلیت خاموشه، کاربرهای عادی جواب نمی‌گیرن. سازنده همیشه کار می‌کنه."""

    async def __call__(self, handler, event, data):
        if isinstance(event, Message):
            user = event.from_user
            if user is None or is_admin(user.id):
                return await handler(event, data)
            st = data.get("state")
            cur = await st.get_state() if st else None
            feat = feature_for_message(event, cur)
            if not bot_on() or (feat and not feature_on(feat)):
                if event.chat.type == ChatType.PRIVATE:  # توی گروه ساکت می‌مونیم
                    await event.answer(BOT_OFF_TEXT if not bot_on() else FEATURE_OFF_TEXT)
                return None
            return await handler(event, data)
        if isinstance(event, CallbackQuery):
            if event.from_user and not is_admin(event.from_user.id) and not bot_on():
                await event.answer(BOT_OFF_TEXT, show_alert=True)
                return None
            return await handler(event, data)
        if isinstance(event, InlineQuery):
            if event.from_user and not is_admin(event.from_user.id) and (
                    not bot_on() or not feature_on("inline")):
                await event.answer([], cache_time=1, is_personal=True)
                return None
            return await handler(event, data)
        return await handler(event, data)


def features_text() -> str:
    power = "🟢 روشنه" if bot_on() else "🔴 خاموشه"
    lines = [f"{'✅' if feature_on(k) else '⛔'} {label}" for k, label in FEATURES]
    return card("🎛", "امکانات ربات", f"وضعیت ربات: <b>{power}</b>\n\n" + "\n".join(lines),
                "روی هر قابلیت بزن تا روشن یا خاموش بشه.")


def features_kb():
    items = [btn(f"{'✅' if feature_on(k) else '⛔'} {label}", f"feat:{k}",
                 "success" if feature_on(k) else "danger") for k, label in FEATURES]
    rows = [items[i:i + 2] for i in range(0, len(items), 2)]
    rows.append([btn("🔴 خاموش کردن ربات" if bot_on() else "🟢 روشن کردن ربات", "power",
                     "danger" if bot_on() else "success")])
    rows.append([btn("🔙 بازگشت", "home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def refresh_features(cb: CallbackQuery):
    try:
        await cb.message.edit_text(features_text(), reply_markup=features_kb())
    except Exception:
        pass


class Admin(StatesGroup):
    broadcast = State()
    dm = State()
    prompt = State()
    model = State()
    gift = State()
    limit = State()


router = Router()


# ---------- دیتابیس ----------
def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.executescript(
        """
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            is_banned INTEGER DEFAULT 0,
            msg_count INTEGER DEFAULT 0,
            joined_at TEXT DEFAULT CURRENT_TIMESTAMP,
            last_seen TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_key TEXT,
            role TEXT,
            content TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT
        );
        CREATE TABLE IF NOT EXISTS image_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            plan TEXT,
            amount INTEGER,
            status TEXT DEFAULT 'pending',
            created_at TEXT,
            decided_at TEXT
        );
        CREATE TABLE IF NOT EXISTS docs (
            user_id INTEGER PRIMARY KEY,
            name TEXT,
            content TEXT,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            chat_key TEXT,
            question TEXT,
            answer TEXT,
            rating INTEGER,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    conn.commit()
    conn.close()
    migrate_credits()
    init_tools_db()


_setting_cache: dict[str, tuple[object, float]] = {}


def get_setting(key, default):
    now = time.monotonic()
    hit = _setting_cache.get(key)
    if hit is None or hit[1] <= now:
        row = db_run("SELECT value FROM settings WHERE key=?", (key,), "one")
        val = row["value"] if row else None
        _setting_cache[key] = (val, now + 5)
    else:
        val = hit[0]
    return val if val is not None else default


def cfg(key, default):
    """محدودیت‌ها: اول از پنل سازنده (settings) خونده می‌شه، اگه نبود از پیش‌فرض."""
    try:
        return int(get_setting("lim_" + key, default))
    except (TypeError, ValueError):
        return default


def set_setting(key, value):
    _set_setting_db(key, value)
    _setting_cache.pop(key, None)


def _set_setting_db(key, value):
    if value is None:
        db_run("DELETE FROM settings WHERE key=?", (key,))
    else:
        db_run(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )


def upsert_user(u: User):
    db_run(
        """INSERT INTO users(id, username, first_name, last_seen)
           VALUES(?, ?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(id) DO UPDATE SET
             username=excluded.username,
             first_name=excluded.first_name,
             last_seen=CURRENT_TIMESTAMP""",
        (u.id, u.username, u.first_name),
    )


def get_user(uid):
    return db_run("SELECT * FROM users WHERE id=?", (uid,), "one")


def add_history(chat_key_value, role, content):
    db_run(
        "INSERT INTO history(chat_key, role, content) VALUES(?, ?, ?)",
        (chat_key_value, role, content),
    )


def get_history(chat_key_value):
    rows = db_run(
        "SELECT role, content FROM history WHERE chat_key=? ORDER BY id DESC LIMIT ?",
        (chat_key_value, HISTORY_LIMIT),
        "all",
    )
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def clear_history(chat_key_value):
    db_run("DELETE FROM history WHERE chat_key=?", (chat_key_value,))


def add_feedback(user_id, chat_key_value, question, answer):
    return db_run(
        "INSERT INTO feedback(user_id, chat_key, question, answer) VALUES(?, ?, ?, ?)",
        (user_id, chat_key_value, question, answer),
    )


def chat_key(chat_id):
    return f"chat{chat_id}"


# ---------- توکن روزانه ----------
def migrate_credits():
    """ستون‌های توکن رو به دیتابیس قبلی هم اضافه می‌کنه."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    for name, ddl in (("daily_left", "INTEGER DEFAULT 0"),
                      ("bonus", "INTEGER DEFAULT 0"),
                      ("credits_day", "TEXT"),
                      ("theme", "INTEGER DEFAULT 0"),
                      ("sub_until", "TEXT"),
                      ("menu_msg", "INTEGER")):
        if name not in cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {name} {ddl}")
    conn.commit()
    conn.close()


def today_tehran():
    return datetime.now(TEHRAN).strftime("%Y-%m-%d")


def _utc_now():
    return datetime.now(timezone.utc)


_WINDOW_FMT = "%Y-%m-%d %H:%M:%S"


def _window_start(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, _WINDOW_FMT).replace(tzinfo=timezone.utc)
    except ValueError:  # مقدار قدیمی (تاریخ روزانه) یا خراب: پنجره‌ی تازه شروع می‌شه
        return None


def ensure_credits(uid):
    """اگه پنجره‌ی فعلی تموم شده، توکن‌ها رو دوباره پر می‌کنه. پنجره از همین لحظه‌ی شارژ شروع می‌شه."""
    row = db_run("SELECT credits_day, daily_left FROM users WHERE id=?", (uid,), "one")
    if row is None:
        return
    now = _utc_now()
    total = window_total(uid)
    start = _window_start(row["credits_day"])
    if start is None or now >= start + timedelta(hours=CREDIT_WINDOW_HOURS):
        db_exec(
            "UPDATE users SET daily_left=?, credits_day=? WHERE id=?",
            (total, now.strftime(_WINDOW_FMT), uid),
        )
    elif (row["daily_left"] or 0) > total:
        # اشتراک تموم شده؛ توکن‌های اضافه‌ی اشتراک نباید باقی بمونن
        db_exec("UPDATE users SET daily_left=? WHERE id=?", (total, uid))


def credits_reset_at(uid):
    """کی توکن‌ها دوباره شارژ می‌شن (به وقت تهران)."""
    row = db_run("SELECT credits_day FROM users WHERE id=?", (uid,), "one")
    start = _window_start(row["credits_day"]) if row else None
    if start is None:
        return None
    return (start + timedelta(hours=CREDIT_WINDOW_HOURS)).astimezone(TEHRAN)


def reset_in_text(uid) -> str:
    """مثلاً «2 ساعت و 10 دقیقه دیگه» یا «تا شارژ بعدی» اگه زمانش معلوم نباشه."""
    at = credits_reset_at(uid)
    if at is None:
        return "هر لحظه"
    left = at - _utc_now().astimezone(TEHRAN)
    mins = max(int(left.total_seconds() // 60), 0)
    h, m = divmod(mins, 60)
    if h == 0:
        return f"{m} دقیقه دیگه"
    return f"{h} ساعت و {m} دقیقه دیگه"


def credits_info(uid):
    ensure_credits(uid)
    r = db_run("SELECT daily_left, bonus FROM users WHERE id=?", (uid,), "one")
    if r is None:
        return 0, 0
    return r["daily_left"], r["bonus"]


def spend_credit(uid):
    """یک توکن کم می‌کنه؛ اول توکن روزانه، بعد هدیه. برمی‌گردونه کدوم خرج شد یا None."""
    ensure_credits(uid)
    if db_exec("UPDATE users SET daily_left=daily_left-1 WHERE id=? AND daily_left>0", (uid,)):
        return "daily"
    if db_exec("UPDATE users SET bonus=bonus-1 WHERE id=? AND bonus>0", (uid,)):
        return "bonus"
    return None


def refund_credit(uid, kind):
    """وقتی جواب نرسید، توکن برمی‌گرده."""
    col = "daily_left" if kind == "daily" else "bonus"
    db_exec(f"UPDATE users SET {col}={col}+1 WHERE id=?", (uid,))


# ---------- اشتراک: سقف‌ها و زمان انقضا ----------
def sub_until_dt(uid):
    """تا کی اشتراک فعاله (UTC). اگه اشتراکی نداره None."""
    row = db_run("SELECT sub_until FROM users WHERE id=?", (uid,), "one")
    if row is None or not row["sub_until"]:
        return None
    try:
        return datetime.strptime(row["sub_until"], _WINDOW_FMT).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def sub_active(uid) -> bool:
    until = sub_until_dt(uid)
    return until is not None and until > _utc_now()


def window_total(uid) -> int:
    """چند توکن در هر پنجره داره؛ اشتراکی‌ها بیشتر."""
    return cfg('sub_credits', SUB_CREDITS_PER_WINDOW) if sub_active(uid) else cfg('daily_credits', DAILY_CREDITS)


def image_limit(uid) -> int:
    """سقف عکس در هفته."""
    return cfg('sub_image_weekly', SUB_IMAGE_WEEKLY_LIMIT) if sub_active(uid) else cfg('image_weekly', IMAGE_WEEKLY_LIMIT)


def sub_line(uid) -> str:
    until = sub_until_dt(uid)
    now = _utc_now()
    if until is None or until <= now:
        return "🆓 حساب رایگان. برای توکن و عکس بیشتر: /buy"
    secs = int((until - now).total_seconds())
    days = max((secs + 86399) // 86400, 1)  # روزهای باقی‌مونده، گرد شده به بالا
    return f"⭐ اشتراک فعاله؛ <b>{days}</b> روز دیگه مونده"


def activate_subscription(uid, days: int) -> datetime:
    """اشتراک رو فعال یا تمدید می‌کنه. تمدید روی مدت باقی‌مونده سوار می‌شه و توکن‌ها دوباره پر نمی‌شن."""
    now = _utc_now()
    current = sub_until_dt(uid)
    if current is not None and current > now:
        until = current + timedelta(days=days)
        db_exec("UPDATE users SET sub_until=? WHERE id=?", (until.strftime(_WINDOW_FMT), uid))
    else:
        until = now + timedelta(days=days)
        db_exec(
            "UPDATE users SET sub_until=?, daily_left=?, credits_day=? WHERE id=?",
            (until.strftime(_WINDOW_FMT), cfg('sub_credits', SUB_CREDITS_PER_WINDOW), now.strftime(_WINDOW_FMT), uid),
        )
    return until


# ---------- تم ایموجی: هر /start یکی جلو می‌ره ----------
THEMES = [
    {"name": "نئون", "welcome": "⚡", "card": "💎", "react": ["⚡", "🔥", "💯", "😎"]},
    {"name": "طبیعت", "welcome": "🌿", "card": "🍀", "react": ["🍓", "👌", "🕊", "🦄"]},
    {"name": "فضا", "welcome": "🚀", "card": "🪐", "react": ["🤯", "👾", "👀", "🫡"]},
    {"name": "شیرینی", "welcome": "🍭", "card": "🧁", "react": ["😍", "🥰", "💘", "🤩"]},
]
_theme_cache: dict[int, int] = {}


def _theme_index_from_db(uid) -> int:
    row = db_run("SELECT theme FROM users WHERE id=?", (uid,), "one")
    return int(row["theme"] or 0) % len(THEMES) if row else 0


def user_theme(uid) -> dict:
    if uid not in _theme_cache:
        _theme_cache[uid] = _theme_index_from_db(uid)
    return THEMES[_theme_cache[uid]]


def rotate_theme(uid) -> dict:
    new = (_theme_index_from_db(uid) + 1) % len(THEMES)
    db_exec("UPDATE users SET theme=? WHERE id=?", (new, uid))
    _theme_cache[uid] = new
    return THEMES[new]


# ---------- توکن و سقف هفتگی ساخت عکس ----------
def spend_credits(uid, n: int):
    """n توکن کم می‌کنه؛ اول روزانه، بعد هدیه. برمی‌گردونه (از_روزانه, از_هدیه) یا None اگه کافی نبود."""
    ensure_credits(uid)
    r = db_run("SELECT daily_left, bonus FROM users WHERE id=?", (uid,), "one")
    if r is None or r["daily_left"] + r["bonus"] < n:
        return None
    from_daily = min(r["daily_left"], n)
    from_bonus = n - from_daily
    db_exec("UPDATE users SET daily_left=daily_left-?, bonus=bonus-? WHERE id=?", (from_daily, from_bonus, uid))
    return from_daily, from_bonus


def refund_credits(uid, spent):
    daily, bonus = spent
    db_exec("UPDATE users SET daily_left=daily_left+?, bonus=bonus+? WHERE id=?", (daily, bonus, uid))


def _week_start() -> str:
    return (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")


def images_used_week(uid) -> int:
    r = db_run("SELECT COUNT(*) AS c FROM image_log WHERE user_id=? AND created_at>=?",
               (uid, _week_start()), "one")
    return int(r["c"]) if r else 0


def images_reset_text(uid) -> str:
    """کی دوباره می‌تونه عکس بسازه: هفت روز بعد از اولین عکسِ این هفته."""
    r = db_run("SELECT MIN(created_at) AS m FROM image_log WHERE user_id=? AND created_at>=?",
               (uid, _week_start()), "one")
    if not r or not r["m"]:
        return "—"
    first = datetime.strptime(r["m"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return (first + timedelta(days=7)).astimezone(TEHRAN).strftime("%Y-%m-%d ساعت %H:%M")


def log_image(uid):
    db_exec("INSERT INTO image_log (user_id) VALUES (?)", (uid,))


async def _image_xai(prompt: str) -> bytes:
    last = ""
    for key in key_order({"name": "xai_image", "keys": XAI_API_KEYS}):
        r = await get_http().post(
            f"{XAI_BASE_URL}/images/generations",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": IMAGE_MODEL_XAI, "prompt": prompt, "n": 1, "response_format": "b64_json"},
            timeout=90,
        )
        if r.status_code in KEY_COOLDOWN_SECONDS:
            mark_key_bad(key, KEY_COOLDOWN_SECONDS[r.status_code])
        if r.status_code == 200:
            item = r.json()["data"][0]
            if item.get("b64_json"):
                return base64.b64decode(item["b64_json"])
            if item.get("url"):
                img = await get_http().get(item["url"], timeout=60)
                img.raise_for_status()
                return img.content
            raise RuntimeError("xai image response was empty")
        last = f"HTTP {r.status_code}: {r.text[:200]}"
    raise RuntimeError(last or "xai failed")


async def _image_cf(prompt: str) -> bytes:
    url = f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/run/{IMAGE_MODEL_CF}"
    last = ""
    for key in key_order({"name": "cf_image", "keys": CF_API_KEYS}):
        r = await get_http().post(url, headers={"Authorization": f"Bearer {key}"},
                                  json={"prompt": prompt}, timeout=90)
        if r.status_code in KEY_COOLDOWN_SECONDS:
            mark_key_bad(key, KEY_COOLDOWN_SECONDS[r.status_code])
        if r.status_code == 200:
            if r.headers.get("content-type", "").startswith("image/"):
                return r.content
            res = r.json().get("result", {})
            if res.get("image"):
                return base64.b64decode(res["image"])
            raise RuntimeError("cloudflare image response was empty")
        last = f"HTTP {r.status_code}: {r.text[:200]}"
    raise RuntimeError(last or "cloudflare failed")


async def image_prompt_en(text: str) -> str:
    """درخواست فارسی رو به یک پرامپت کامل انگلیسی تبدیل می‌کنه. مدل‌های عکس با انگلیسی دقیق‌تر کار می‌کنن."""
    msgs = [
        {"role": "system", "content": (
            "You convert an image request into ONE detailed English prompt for an image generator. "
            "Keep every detail the user asked for (subject, count, colors, position, style, mood). "
            "Do not add elements the user did not ask for. If the request is in Persian, translate it faithfully. "
            "Output only the prompt, in one paragraph, with no quotes and no explanation.")},
        {"role": "user", "content": text},
    ]
    ctx = {"user_id": 0, "chat_id": 0, "is_admin": True, "bot": None, "no_tools": True}
    try:
        out = await run_agent(msgs, ctx, NullUI())
        out = (out or "").strip().strip('"').strip()
        return out[:900] if out else text
    except Exception:
        log.warning("image prompt rewrite failed, using original text")
        return text


async def generate_image(prompt: str) -> bytes:
    """اول xAI، بعد Cloudflare. اگه هیچ‌کدوم جواب نداد، خطا برمی‌گردونه."""
    errors = []
    if XAI_API_KEYS:
        try:
            return await _image_xai(prompt)
        except Exception as e:
            errors.append(f"xai: {e}")
            log.warning("xai image failed: %s", e)
    if CF_ACCOUNT_ID and CF_API_KEYS:
        try:
            return await _image_cf(prompt)
        except Exception as e:
            errors.append(f"cloudflare: {e}")
            log.warning("cloudflare image failed: %s", e)
    raise RuntimeError("; ".join(errors) or "no image provider configured")


def image_info_body(uid) -> str:
    if is_admin(uid):
        return ("ساخت عکس با توضیحت:\n<code>/image یه گربه‌ی فضانورد روی ماه</code>\n\n"
                "توکن و سقف هفتگی برای تو نداره ♾")
    left = max(image_limit(uid) - images_used_week(uid), 0)
    return (
        "ساخت عکس با توضیحت:\n<code>/image یه گربه‌ی فضانورد روی ماه</code>\n\n"
        f"💎 هزینه: <b>{cfg('image_cost', IMAGE_TOKEN_COST)}</b> توکن\n"
        f"📅 سقف: <b>{image_limit(uid)}</b> عکس در هفته\n"
        f"✅ این هفته مونده: <b>{left}</b>"
    )


SEP = "┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄┄"


def card(icon: str, title: str, body: str, footer: str | None = None) -> str:
    """قالب ثابت همه‌ی صفحه‌ها: آیکون و عنوان، خط جداکننده، بدنه و پاورقی کوچک."""
    out = f"{icon} <b>{title}</b>\n{SEP}\n{body}"
    if footer:
        out += f"\n\n<i>{footer}</i>"
    return out


def bar(value: int, total: int, size: int = 10) -> str:
    """نوار پیشرفت متنی، مثلاً ▰▰▰▰▰▰▰▱▱▱ برای ۷ از ۱۰."""
    total = max(total, 1)
    filled = round(size * max(0, min(value, total)) / total)
    return "▰" * filled + "▱" * (size - filled)


async def keep_typing(bot: Bot, chat_id: int, action: str = "typing"):
    """تا وقتی ربات داره فکر می‌کنه، «در حال تایپ…» رو زنده نگه می‌داره."""
    try:
        while True:
            await bot.send_chat_action(chat_id, action)
            await asyncio.sleep(4)
    except asyncio.CancelledError:
        pass
    except Exception:
        log.debug("typing action failed", exc_info=True)


def credits_text(uid):
    if is_admin(uid):
        return card("👑", "توکن‌های سازنده", "توکنت <b>بی‌نهایته</b> ♾\nهر چی می‌خوای بپرس، عکس هم بی‌حساب.")
    daily, bonus = credits_info(uid)
    total = window_total(uid)
    limit = image_limit(uid)
    left = max(limit - images_used_week(uid), 0)
    body = (
        f"{bar(daily, total)}\n"
        f"این دوره <b>{daily}</b> از {total} توکن\n"
        f"🎁 هدیه: <b>{bonus}</b>\n"
        f"🎨 عکس این هفته: <b>{left}</b> از {limit} (هر عکس {cfg('image_cost', IMAGE_TOKEN_COST)} توکن)\n"
        f"{sub_line(uid)}\n\n"
        f"⏳ شارژ بعدی: {reset_in_text(uid)}\n\n"
        f"<blockquote>هر پیام هوش مصنوعی یک توکن می‌خوره. هر {CREDIT_WINDOW_HOURS} ساعت {total} توکن شارژ می‌شه.</blockquote>"
    )
    return card(user_theme(uid)["card"], "توکن‌های تو", body)


# ---------- کمکی ----------
def is_admin(uid):
    return uid == ADMIN_ID


_recent: dict[int, list[float]] = {}


def rate_limited(uid):
    now = time.time()
    stamps = [t for t in _recent.get(uid, []) if now - t < 60]
    if len(stamps) >= RATE_LIMIT:
        _recent[uid] = stamps
        return True
    stamps.append(now)
    _recent[uid] = stamps
    return False


def system_prompt_for(uid):
    base = get_setting("system_prompt", DEFAULT_PROMPT)
    persona = ADMIN_PERSONA if is_admin(uid) else USER_PERSONA
    now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
    extra = ""
    if not is_admin(uid):
        extra = "اگه این کاربر درخواست مدیریتی داد (بن، پیام همگانی، آمار و...)، بگو که فقط سازنده می‌تونه انجامش بده.\n"
    mem = memory_block(uid)
    return f"{base}\n\n{persona}\n\n{TOOL_RULES}\n{extra}{mem}زمان فعلی (تهران): {now}"


# ---------- لاگ زنده برای سازنده ----------
def admin_log(text):
    """بدون اینکه جواب کاربر رو کند کنه، لاگ رو توی چت سازنده می‌فرسته."""
    if BOT is None:
        return
    asyncio.create_task(_send_log(text))


async def _send_log(text):
    try:
        await BOT.send_message(LOG_CHAT_ID, f"🪵 {esc(text)}")
    except Exception:
        log.exception("admin log failed")


_banned_notice: dict[int, float] = {}


def log_banned_attempt(user: User):
    """برای هر کاربر مسدودشده، حداکثر یک بار در ساعت لاگ می‌زنه تا اسپم نشه."""
    now = time.time()
    if now - _banned_notice.get(user.id, 0) < 3600:
        return
    _banned_notice[user.id] = now
    admin_log(f"کاربر مسدودشده پیام داد: {user.first_name or ''} ({user.id})")


# ---------- هوش مصنوعی: استریم + ابزار + fallback ----------
def model_chain():
    """لیست مدل‌ها به ترتیب اولویت (از تنظیم پنل یا از .env)."""
    raw = get_setting("model", AI_MODEL)
    return [m.strip() for m in raw.split(",") if m.strip()]


# ---------- ساخت عکس ----------
IMAGE_MODEL_XAI = os.getenv("IMAGE_MODEL_XAI", "grok-2-image")
IMAGE_MODEL_CF = os.getenv("IMAGE_MODEL_CF", "@cf/black-forest-labs/flux-1-schnell")
IMAGE_TOKEN_COST = int(os.getenv("IMAGE_TOKEN_COST", "5"))
IMAGE_WEEKLY_LIMIT = int(os.getenv("IMAGE_WEEKLY_LIMIT", "1"))


def providers():
    """providerها به ترتیب اولویت: اول سرویس اصلی، بعد Cloudflare (اگه تنظیم شده باشه)."""
    out = [{
        "name": "main",
        "base": AI_BASE_URL,
        "keys": AI_API_KEYS,
        "models": model_chain(),
        "vision": VISION_MODEL,
    }]
    if OPENROUTER_API_KEYS:
        out.append({
            "name": "openrouter",
            "base": OPENROUTER_BASE_URL,
            "keys": OPENROUTER_API_KEYS,
            "models": OPENROUTER_MODELS,
            "vision": OPENROUTER_VISION_MODEL,
        })
    if GROQ_API_KEYS:
        out.append({
            "name": "groq",
            "base": GROQ_BASE_URL,
            "keys": GROQ_API_KEYS,
            "models": GROQ_MODELS,
            "vision": GROQ_VISION_MODEL,
        })
    if XAI_API_KEYS:
        out.append({
            "name": "xai",
            "base": XAI_BASE_URL,
            "keys": XAI_API_KEYS,
            "models": XAI_MODELS,
            "vision": XAI_VISION_MODEL,
        })
    if CF_ACCOUNT_ID and CF_API_KEYS:
        out.append({
            "name": "cloudflare",
            "base": f"https://api.cloudflare.com/client/v4/accounts/{CF_ACCOUNT_ID}/ai/v1",
            "keys": CF_API_KEYS,
            "models": CF_MODELS,
            "vision": CF_VISION_MODEL,
        })
    pref = get_setting("api_pref", "auto")
    if pref != "auto":
        chosen = [p for p in out if p["name"] == pref]
        if chosen:
            rest = [p for p in out if p["name"] != pref]
            strict = get_setting("api_strict", "0") == "1"
            out = chosen if strict else chosen + rest
    return out


def _configured_names():
    names = ["main"]
    if OPENROUTER_API_KEYS:
        names.append("openrouter")
    if GROQ_API_KEYS:
        names.append("groq")
    if XAI_API_KEYS:
        names.append("xai")
    if CF_ACCOUNT_ID and CF_API_KEYS:
        names.append("cloudflare")
    return names


API_LABELS = {"main": "سرویس اصلی", "openrouter": "OpenRouter", "groq": "Groq", "xai": "Grok (xAI)", "cloudflare": "Cloudflare Workers AI"}


def candidates(msgs):
    """لیست (provider, مدل) به ترتیب امتحان. اگه پیام عکس داشته باشه، مدل بینایی هر provider اول میاد."""
    has_image = any(isinstance(m.get("content"), list) for m in msgs)
    out = []
    for prov in providers():
        models = list(prov["models"])
        v = prov["vision"]
        if has_image and v:
            models = [v] + [m for m in models if m != v]
        out.extend((prov, m) for m in models)
    return out


_http_client: httpx.AsyncClient | None = None


def get_http() -> httpx.AsyncClient:
    """یه کلاینت HTTP برای همه‌ی درخواست‌های مدل. اتصال‌ها دوباره استفاده می‌شن و جواب سریع‌تر میاد."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5.0, read=45.0, write=10.0, pool=5.0),
            limits=httpx.Limits(max_keepalive_connections=10),
        )
    return _http_client


@asynccontextmanager
async def _shared_http():
    yield get_http()


# مدلی که آخرین جواب موفق رو داده (برای نمایش به سازنده)
used_model_var: contextvars.ContextVar[str] = contextvars.ContextVar("used_model", default="")


class HTTPStatusError(RuntimeError):
    """خطای HTTP از سرور مدل. کدش رو نگه می‌داره تا بفهمیم مشکل از کلیده یا از مدل."""

    def __init__(self, code, body=""):
        msg = f"HTTP {code}: {body}" if body else f"HTTP {code}"
        super().__init__(msg)
        self.code = code


# کد خطا -> چند ثانیه کلید کنار گذاشته بشه
KEY_COOLDOWN_SECONDS = {401: 86400, 402: 1800, 403: 86400, 429: 600}
_key_rr: dict[str, int] = {}
_key_cooldown: dict[str, float] = {}


def mask_key(key: str) -> str:
    return f"…{key[-4:]}" if key else ""


def mark_key_bad(key: str, seconds: int):
    _key_cooldown[key] = time.monotonic() + seconds


def key_order(prov) -> list[str]:
    """کلیدهای همون provider رو به نوبت برمی‌گردونه. کلیدهای خنک (سهمیه تموم یا نامعتبر) آخر می‌افتن."""
    keys = prov["keys"]
    n = len(keys)
    rr = _key_rr.get(prov["name"], 0)
    _key_rr[prov["name"]] = rr + 1
    start = rr % n
    ordered = [keys[(start + i) % n] for i in range(n)]
    now = time.monotonic()
    ready = [k for k in ordered if _key_cooldown.get(k, 0) <= now]
    cooling = [k for k in ordered if _key_cooldown.get(k, 0) > now]
    return ready + cooling


async def stream_round(messages, tools, ui):
    """
    یک دور درخواست به مدل. متن رو زنده به ui می‌ده و (متن، درخواست_ابزارها) برمی‌گردونه.
    برای هر مدل، کلیدها به نوبت امتحان می‌شن؛ کلیدی که سهمیه‌اش تموم شده یا نامعتبره کنار گذاشته می‌شه.
    اگه مدلی قبل از نشون دادن متن خطا بده یا خالی جواب بده، سراغ مدل بعدی می‌ره.
    """
    last_error = None
    async with _shared_http() as http:
        for prov, model in candidates(messages):
            for key in key_order(prov):
                headers = {"Authorization": f"Bearer {key}"}
                payload = {"model": model, "messages": messages, "temperature": 0.8, "stream": True}
                if tools:
                    payload["tools"] = tools
                parts: list[str] = []
                tool_acc: dict[int, dict] = {}
                shown = False
                try:
                    async with http.stream(
                        "POST", f"{prov['base']}/chat/completions", json=payload, headers=headers
                    ) as r:
                        if r.status_code >= 400:
                            body = (await r.aread()).decode("utf-8", "ignore")[:300]
                            raise HTTPStatusError(r.status_code, body)
                        async for line in r.aiter_lines():
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                obj = json.loads(data)
                            except ValueError:
                                continue
                            choices = obj.get("choices") or []
                            if not choices:
                                continue
                            delta = choices[0].get("delta") or {}
                            piece = delta.get("content") or ""
                            if piece:
                                parts.append(piece)
                                shown = True
                                await ui.text(piece)
                            for tc in delta.get("tool_calls") or []:
                                idx = tc.get("index", 0)
                                slot = tool_acc.setdefault(idx, {"id": "", "name": "", "arguments": ""})
                                if tc.get("id"):
                                    slot["id"] = tc["id"]
                                fn = tc.get("function") or {}
                                if fn.get("name"):
                                    slot["name"] += fn["name"]
                                if fn.get("arguments"):
                                    slot["arguments"] += fn["arguments"]
                except Exception as e:
                    last_error = e
                    log.warning("model %s failed (key %s): %s", model, mask_key(key), e)
                    if shown:
                        # متن نیمه‌کاره دیده شده؛ وسطش مدل یا کلید عوض نمی‌کنیم
                        admin_log(f"مدل {model} وسط جواب خطا داد: {str(e)[:300]}")
                        raise
                    code = getattr(e, "code", None)
                    if code in KEY_COOLDOWN_SECONDS:
                        mark_key_bad(key, KEY_COOLDOWN_SECONDS[code])
                        admin_log(f"کلید {mask_key(key)} خطای {code} داد؛ رفتیم سراغ کلید بعدی")
                        continue
                    admin_log(f"مدل {model} خطا داد: {str(e)[:300]}")
                    break

                content = "".join(parts)
                calls = []
                for idx in sorted(tool_acc):
                    v = tool_acc[idx]
                    if v["name"]:
                        calls.append({
                            "id": v["id"] or f"call_{idx}",
                            "type": "function",
                            "function": {"name": v["name"], "arguments": v["arguments"] or "{}"},
                        })
                if content or calls:
                    used_model_var.set(f"{prov['name']} · {model}")
                    return content, calls
                last_error = ValueError(f"empty reply from {model}")
                admin_log(f"مدل {model} جواب خالی داد")
                break
    admin_log("همه‌ی مدل‌ها شکست خوردن")
    raise RuntimeError("all models failed") from last_error


async def run_agent(msgs, ctx, ui):
    """حلقه‌ی ایجنت: مدل ابزار می‌خواد، ما اجرا می‌کنیم، نتیجه رو می‌فرستیم، تا جواب نهایی."""
    if ctx.get("no_tools"):
        schemas = None
    else:
        schemas = ctx.get("tools") or get_tool_schemas(ctx["is_admin"])
    for _ in range(MAX_STEPS):
        try:
            content, calls = await stream_round(msgs, schemas, ui)
        except RuntimeError:
            if not schemas or ui.shown:
                raise
            # بعضی مدل‌ها ابزار رو پشتیبانی نمی‌کنن؛ بدون ابزار دوباره امتحان کن
            schemas = None
            content, calls = await stream_round(msgs, None, ui)

        if not calls:
            return content

        msgs.append({"role": "assistant", "content": content or None, "tool_calls": calls})

        async def _run_one(call):
            name = call["function"]["name"]
            try:
                args = json.loads(call["function"]["arguments"] or "{}")
            except ValueError:
                args = {}
            try:
                result = await run_tool(name, args, ctx)
            except Exception as e:
                log.exception("tool %s failed", name)
                result = f"خطا در اجرای ابزار: {e}"
            return {"role": "tool", "tool_call_id": call["id"], "content": str(result)[:6000]}

        await ui.status(tool_status_text([c["function"]["name"] for c in calls]))
        # ابزارهای مستقل همزمان اجرا می‌شن تا زمان کمتر بشه (ترتیب نتایج حفظ می‌شه)
        msgs.extend(await asyncio.gather(*(_run_one(c) for c in calls)))

    # سقف دور ابزار رسیده: جواب نهایی بدون ابزار
    content, _ = await stream_round(msgs, None, ui)
    return content


# جواب‌های بلندتر از این حد داخل بلوک جمع‌شونده می‌رن
LONG_ANSWER = 500


THINK_LABELS = ["دارم فکر می‌کنم", "دارم می‌گردم", "دارم جواب رو می‌چینم", "دارم می‌نویسم"]
SCAN_CELLS = 5


async def _think_loop(msg: Message):
    """یه نوار اسکن رفت‌وبرگشت می‌کنه (هر ~۰.۹ ثانیه) و برچسب هر ~۳.۶ ثانیه عوض می‌شه. تا اولین تیکه‌ی جواب ادامه داره."""
    tick = 0
    period = 2 * (SCAN_CELLS - 1)
    while True:
        pos = tick % period
        if pos >= SCAN_CELLS:
            pos = period - pos  # برگشت
        bar = "".join("▰" if i == pos else "▱" for i in range(SCAN_CELLS))
        label = THINK_LABELS[(tick // 4) % len(THINK_LABELS)]
        await safe_edit(msg, f"▸ <i>{label}…</i>  <code>{bar}</code>")
        tick += 1
        await asyncio.sleep(0.9)


class ReplyUI:
    """نمایش زنده‌ی جواب توی یک پیام. پیام وضعیت ابزار هم همین‌جا نشون داده می‌شه."""

    def __init__(self, msg: Message):
        self.msg = msg
        self.buf: list[str] = []
        self.last = 0.0
        self.shown = False
        self.anim = None

    def start_thinking(self):
        self.anim = asyncio.create_task(_think_loop(self.msg))

    async def stop_thinking(self):
        task, self.anim = self.anim, None
        if task is not None and not task.done():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def text(self, piece):
        if self.anim is not None:
            await self.stop_thinking()
        self.buf.append(piece)
        self.shown = True
        if time.monotonic() - self.last > 0.9:
            self.last = time.monotonic()
            await safe_edit(self.msg, esc("".join(self.buf)[:2800]))

    async def status(self, s):
        await self.stop_thinking()
        self.buf = []
        self.last = 0.0
        await safe_edit(self.msg, s)

    async def finish(self, text, markup=None):
        await self.stop_thinking()
        body = esc(text[:2800])
        if len(text) >= LONG_ANSWER:
            # جواب بلند: داخل blockquote جمع‌شونده، با یه سربرگ کوچک
            try:
                await self.msg.edit_text(
                    f"🤖 <b>nobody</b>\n<blockquote expandable>{body}</blockquote>",
                    reply_markup=markup,
                )
                return
            except Exception as e:  # اگه تلگرام این بلوک رو نپذیره، ساده نشون بده
                log.debug("expandable finish failed: %s", e)
        await safe_edit(self.msg, body, markup)


# ---------- کانال اجباری ----------
_member_cache: dict[int, tuple[bool, float]] = {}


async def is_channel_member(bot: Bot, uid: int) -> bool:
    if not FORCE_CHANNEL or is_admin(uid):
        return True
    hit = _member_cache.get(uid)
    if hit and hit[1] > time.monotonic():
        return hit[0]
    try:
        m = await bot.get_chat_member(FORCE_CHANNEL, uid)
        ok = m.status in ("member", "administrator", "creator", "restricted")
    except Exception as e:
        # اگه ربات توی کانال ادمین نباشه یا تنظیمات غلط باشه، همه رو بلاک نکنیم (و کش نکنیم)
        log.warning("force channel check failed: %s", e)
        return True
    # عضو شده: ۲ دقیقه کش؛ نشده: ۱۰ ثانیه، تا بعد از عضو شدن زود معلوم بشه
    _member_cache[uid] = (ok, time.monotonic() + (120 if ok else 10))
    return ok


def join_kb():
    url = f"https://t.me/{FORCE_CHANNEL.lstrip('@')}"
    return InlineKeyboardMarkup(inline_keyboard=[
        [url_btn("📣 عضو کانال شو", url, "primary")],
        [btn("✅ عضو شدم، ادامه بده", "joincheck", "success")],
    ])


# ---------- بک‌آپ دیتابیس ----------
def make_backup() -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = Path(f"backup_{stamp}.db")
    src = sqlite3.connect(DB_PATH, timeout=10)
    dst = sqlite3.connect(path)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    return path


async def send_backup(bot: Bot, chat_id: int):
    path = await asyncio.to_thread(make_backup)
    try:
        await bot.send_document(chat_id, FSInputFile(path), caption=f"📦 بک‌آپ دیتابیس: {path.name}")
    finally:
        path.unlink(missing_ok=True)


async def backup_loop(bot: Bot):
    while True:
        await asyncio.sleep(BACKUP_EVERY)
        try:
            await send_backup(bot, ADMIN_ID)
            log.info("daily backup sent")
        except Exception:
            log.exception("daily backup failed")


# ---------- خروجی CSV ----------
def users_csv() -> bytes:
    rows = db_run(
        "SELECT id, username, first_name, is_banned, msg_count, joined_at, last_seen "
        "FROM users ORDER BY id",
        fetch="all",
    )
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "username", "first_name", "is_banned", "msg_count", "joined_at", "last_seen"])
    for r in rows:
        w.writerow(tuple(r))
    return buf.getvalue().encode("utf-8-sig")  # utf-8-sig تا اکسل فارسی رو درست نشون بده


# ---------- ساخت‌وساز UI ----------
BASE_DIR = Path(__file__).resolve().parent


def banner_input():
    """بنر منو: اول مسیر تنظیم‌شده، بعد چند اسم رایج کنار main.py. اگه نبود None."""
    if BANNER.startswith("http"):
        return BANNER
    for cand in (BANNER, "banner.png", "banner.jpg", "banner.webp"):
        p = Path(cand)
        if not p.is_absolute():
            p = BASE_DIR / cand
        if p.is_file():
            return FSInputFile(p)
    return None


try:
    import arabic_reshaper
    from bidi.algorithm import get_display as _bidi_display
except ImportError:  # بدون این دو، متن فارسی روی بنر بدون شکل‌دهی نوشته می‌شه
    arabic_reshaper = None
    _bidi_display = None


def fa(text: str) -> str:
    """متن فارسی رو برای نوشتن روی عکس آماده می‌کنه (اتصال حروف و جهت)."""
    if arabic_reshaper is None or _bidi_display is None:
        return text
    return _bidi_display(arabic_reshaper.reshape(text))


HAS_FA_FONT = Path(BANNER_FONT).is_file()


def _t(fa_text: str, en_text: str) -> str:
    """متن فارسی اگه فونت فارسی هست، وگرنه معادل انگلیسی."""
    return fa(fa_text) if HAS_FA_FONT else en_text


@lru_cache(maxsize=64)
def _font(size: int):
    try:
        return ImageFont.truetype(BANNER_FONT, size)
    except OSError:
        return ImageFont.load_default(size=size)


def _banner_file():
    for cand in (BANNER, "banner.png", "banner.jpg", "banner.webp"):
        if cand.startswith("http"):
            continue
        p = Path(cand)
        if not p.is_absolute():
            p = BASE_DIR / cand
        if p.is_file():
            return p
    return None


def _background(W, H):
    p = _banner_file()
    if p is not None:
        # تصویر بنر فقط پس‌زمینه‌ست: محو و تیره می‌شه تا متن‌های خودش دیده نشن
        img = ImageOps.fit(Image.open(p).convert("RGBA"), (W, H)).filter(ImageFilter.GaussianBlur(26))
    else:
        img = Image.new("RGBA", (W, H), (15, 11, 30, 255))
        grad = ImageDraw.Draw(img)
        for y in range(H):
            t = y / H
            grad.line([(0, y), (W, y)], fill=(int(76 - 61 * t), int(29 - 18 * t), int(149 - 119 * t), 255))
    shade = Image.new("RGBA", (W, H), (10, 7, 20, 165))  # تیره تا متن روی کارت خوانا بمونه
    return Image.alpha_composite(img, shade)


async def _avatar(bot: Bot, user, size: int):
    """عکس پروفایل کاربر به شکل دایره. اگه عکس نداشته باشه، حرف اول اسمش."""
    img = None
    try:
        photos = await bot.get_user_profile_photos(user.id, limit=1)
        if photos.total_count and photos.photos:
            buf = io.BytesIO()
            await bot.download(photos.photos[0][-1], destination=buf)
            img = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")
    except Exception:
        log.exception("avatar fetch failed")
    if img is None:
        img = Image.new("RGBA", (size, size), (124, 58, 237, 255))
        initial = (user.first_name or "?")[:1]
        ImageDraw.Draw(img).text((size // 2, size // 2), initial, font=_font(size // 2),
                                 fill=(255, 255, 255, 255), anchor="mm")
    img = ImageOps.fit(img, (size, size))
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def _render_user_banner(avatar, daily, total, first_name) -> bytes:
    """بنر شخصی رو می‌سازه. سنگینه، پس از user_banner توی thread اجرا می‌شه."""
    W, H = 1280, 640
    canvas = _background(W, H)
    card = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(card).rounded_rectangle(
        (60, 60, W - 60, H - 60), radius=48,
        fill=(15, 11, 30, 150), outline=(255, 255, 255, 40), width=2,
    )
    canvas = Image.alpha_composite(canvas, card)

    cx, cy, r = 960, 320, 150
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((cx - r - 26, cy - r - 26, cx + r + 26, cy + r + 26),
                                 fill=(244, 114, 182, 160))
    canvas = Image.alpha_composite(canvas, glow.filter(ImageFilter.GaussianBlur(18)))
    ring = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(ring).ellipse((cx - r - 12, cy - r - 12, cx + r + 12, cy + r + 12),
                                 fill=(244, 114, 182, 255))
    canvas = Image.alpha_composite(canvas, ring)
    canvas.alpha_composite(avatar, (cx - r, cy - r))

    name = (first_name or "دوست")[:18]
    draw = ImageDraw.Draw(canvas)
    draw.text((110, 130), "nobody", font=_font(118), fill=(255, 255, 255, 255))
    _draw_heading(draw, (110, 285), f"سلام {name}", f"Hi {name}", 66, (196, 181, 253, 255),
                  max_w=640)
    draw.text((110, 380), _t(f"{daily} از {total} توکن",
                             f"{daily} of {total} tokens today"), font=_font(40),
              fill=(255, 255, 255, 235))
    draw.text((110, 460), _t("هوش مصنوعی، ابزار و کارهای خودکار",
                             "AI chat, tools and automated tasks"), font=_font(34),
              fill=(255, 255, 255, 170))

    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


async def user_banner(bot: Bot, user):
    """بنر شخصی کاربر با عکس پروفایل، اسم و توکن‌های امروزش. اگه ساخته نشد None برمی‌گردونه."""
    try:
        avatar = await _avatar(bot, user, 300)
        daily, _bonus = credits_info(user.id)
        total = window_total(user.id)
        data = await asyncio.to_thread(_render_user_banner, avatar, daily, total, user.first_name or "")
        return BufferedInputFile(data, filename="welcome.png")
    except Exception:
        log.exception("user banner failed")
        return None


# ---------- کارت‌های تصویری توکن و راهنما ----------
def _asset_path(env_name: str, default_rel: str) -> Path:
    """مسیر عکس کارت از .env، نسبت به پوشه‌ی main.py. اگه تنظیم نشده باشه، پیش‌فرض."""
    raw = os.getenv(env_name, default_rel)
    p = Path(raw)
    return p if p.is_absolute() else BASE_DIR / p


TOKENS_BG = _asset_path("TOKENS_CARD_BG", "assets/card_tokens.png")
HELP_BG = _asset_path("HELP_CARD_BG", "assets/card_help.png")
WEATHER_BG = _asset_path("WEATHER_CARD_BG", "assets/card_weather.png")
SUB_BG = _asset_path("SUB_CARD_BG", "assets/card_subscription.png")
def _draw_heading(d, xy, fa_text: str, en_text: str, size: int, fill, max_w: int | None = None):
    """عنوان کارت با فونت وزیرمتن و شکل‌دهی فارسی. اگه max_w داده بشه، فونت اونقدر کوچیک می‌شه که جا بشه."""
    text = _t(fa_text, en_text)
    if max_w:
        while size > 28 and d.textbbox((0, 0), text, font=_font(size))[2] > max_w:
            size -= 4
    d.text(xy, text, font=_font(size), fill=fill)


# مختصات از خود تصویرهای کارت خونده شده (۱۲۸۰×۶۴۰)
BAR_X0, BAR_PITCH, BAR_W, BAR_Y0, BAR_Y1 = 170, 51.3, 41, 411, 493
RING_CX, RING_CY, RING_R, RING_WIDTH = 930, 320, 163, 20
AVATAR_R = 122
TEXT_X = 170
HELP_ITEMS = [
    ("گفتگو با هوش مصنوعی", "AI chat"),
    ("ماشین‌حساب رایگان", "Free calculator"),
    ("یادآوری و یادداشت", "Reminders & notes"),
    ("تحلیل عکس", "Image analysis"),
    ("کار خودکار با /task", "Automated tasks (/task)"),
]


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


PURPLE, PINK = (124, 58, 237), (244, 114, 182)


def _erase_bar(img):
    """نوار از پیش‌کشیده‌ی تصویر رو با رنگ پس‌زمینه پاک می‌کنه تا نوار واقعی کاربر نشون داده بشه."""
    for x in range(160, 682):
        top, bottom = img.getpixel((x, 402)), img.getpixel((x, 503))
        for y in range(405, 500):
            img.putpixel((x, y), _mix(top, bottom, (y - 405) / 95) + (255,))


def _draw_bar(img, filled, total):
    w, h = round(BAR_W), BAR_Y1 - BAR_Y0
    grad = Image.new("RGBA", (w, h))
    gd = ImageDraw.Draw(grad)
    for y in range(h):
        gd.line([(0, y), (w, y)], fill=_mix(PURPLE, PINK, y / max(h - 1, 1)) + (255,))
    shape = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shape).rounded_rectangle((0, 0, w - 1, h - 1), radius=12, fill=255)
    d = ImageDraw.Draw(img)
    for i in range(total):
        x = round(BAR_X0 + i * BAR_PITCH)
        if i < filled:
            img.paste(grad, (x, BAR_Y0), shape)
        else:
            d.rounded_rectangle((x, BAR_Y0, x + w, BAR_Y1), radius=12, outline=(96, 88, 120, 255), width=2)


def _draw_ring(img, frac):
    """حلقه‌ی پیشرفت از بالا، به‌اندازه‌ی توکن‌های باقی‌مونده."""
    if frac <= 0:
        return
    S = RING_R * 2 + 40
    c = S // 2
    box = (c - RING_R, c - RING_R, c + RING_R, c + RING_R)
    mask = Image.new("L", (S, S), 0)
    md = ImageDraw.Draw(mask)
    if frac >= 1:
        md.ellipse(box, outline=255, width=RING_WIDTH)
    else:
        md.arc(box, start=-90, end=-90 + 360 * frac, fill=255, width=RING_WIDTH)
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for x in range(S):
        gd.line([(x, 0), (x, S - 1)], fill=_mix(PURPLE, PINK, x / (S - 1)) + (255,))
    glow = mask.filter(ImageFilter.GaussianBlur(7)).point(lambda v: int(v * 0.5))
    img.paste(Image.new("RGBA", (S, S), PINK + (255,)), (RING_CX - c, RING_CY - c), glow)
    img.paste(grad, (RING_CX - c, RING_CY - c), mask)


@lru_cache(maxsize=8)
def _bg_image(path_str: str):
    """پس‌زمینه‌ی کارت‌ها یک بار خونده می‌شه؛ هر کارت روی کپی‌اش نقاشی می‌شه."""
    return Image.open(path_str).convert("RGBA")


def _card_bytes(img, name):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=92)
    return BufferedInputFile(buf.getvalue(), filename=name.rsplit(".", 1)[0] + ".jpg")


async def tokens_card_file(bot: Bot, user):
    """کارت توکن: عکس پروفایل، اسم، نوار و حلقه‌ی پیشرفت واقعی. اگه نشد None."""
    if not TOKENS_BG.is_file():
        return None
    try:
        daily, _bonus = credits_info(user.id)
        total = window_total(user.id)
        avatar = await _avatar(bot, user, 2 * AVATAR_R)  # دانلود عکس پروفایل: async
        name = (user.first_name or "دوست")[:18]
        return await asyncio.to_thread(_render_tokens, daily, total, name, avatar)  # رندر: توی thread
    except Exception:
        log.exception("tokens card failed")
        return None


def _render_tokens(daily, total, name, avatar):
    img = _bg_image(str(TOKENS_BG)).copy()
    _erase_bar(img)
    _draw_bar(img, daily, total)
    _draw_ring(img, daily / max(total, 1))
    img.alpha_composite(avatar, (RING_CX - AVATAR_R, RING_CY - AVATAR_R))
    d = ImageDraw.Draw(img)
    d.text((TEXT_X, 130), "nobody", font=_font(96), fill=(255, 255, 255, 255))
    _draw_heading(d, (TEXT_X, 250), f"سلام {name}", f"Hi {name}", 56, (196, 181, 253, 255))
    d.text((TEXT_X, 330), _t(f"{daily} از {total} توکن", f"{daily} of {total} tokens today"),
           font=_font(40), fill=(255, 255, 255, 235))
    return _card_bytes(img, "tokens.jpg")


def help_card_file():
    """کارت راهنما: شبکه‌ی آیکون‌ها از تصویر، و فهرست امکانات کنارش."""
    if not HELP_BG.is_file():
        return None
    try:
        img = _bg_image(str(HELP_BG)).copy()
        d = ImageDraw.Draw(img)
        _draw_heading(d, (130, 135), "راهنما", "Help", 64, (255, 255, 255, 255))
        for i, (fa_txt, en_txt) in enumerate(HELP_ITEMS):
            y = 240 + i * 62
            d.text((130, y), _t(f"{i + 1}. {fa_txt}", f"{i + 1}. {en_txt}"),
                   font=_font(34), fill=(230, 225, 245, 255))
        return _card_bytes(img, "help.png")
    except Exception:
        log.exception("help card failed")
        return None


# ---------- کارت آب‌وهوا ----------
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _num(value) -> str:
    s = str(value)
    return s.translate(FA_DIGITS) if HAS_FA_FONT else s


def _draw_weather_icon(img, kind: str, cx: int, cy: int, r: int):
    import math
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    sun_c = (253, 224, 71, 255)
    cloud_c = (238, 234, 255, 245)
    rain_c = (147, 197, 253, 255)

    def sun(x, y, s):
        R = 0.3 * s
        d.ellipse((x - R, y - R, x + R, y + R), fill=sun_c)
        w = max(4, int(0.06 * s))
        for k in range(8):
            a = k * math.pi / 4
            d.line((x + math.cos(a) * 0.42 * s, y + math.sin(a) * 0.42 * s,
                    x + math.cos(a) * 0.56 * s, y + math.sin(a) * 0.56 * s), fill=sun_c, width=w)

    def cloud(x, y, s):
        for dx, dy, rr in ((-0.36, -0.02, 0.26), (0.0, -0.2, 0.36), (0.36, 0.0, 0.25)):
            X, Y, R = x + dx * s, y + dy * s, rr * s
            d.ellipse((X - R, Y - R, X + R, Y + R), fill=cloud_c)
        d.rounded_rectangle((x - 0.62 * s, y - 0.02 * s, x + 0.62 * s, y + 0.27 * s),
                            radius=0.13 * s, fill=cloud_c)

    if kind == "clear":
        sun(cx, cy, r)
    elif kind == "partly":
        sun(cx - 0.3 * r, cy - 0.28 * r, r * 0.75)
        cloud(cx + 0.18 * r, cy + 0.18 * r, r * 0.8)
    elif kind == "cloudy":
        cloud(cx, cy, r)
    elif kind == "fog":
        for i in range(3):
            y = cy - 0.35 * r + i * 0.35 * r
            d.line((cx - 0.75 * r, y, cx + 0.75 * r, y), fill=cloud_c, width=max(6, int(0.1 * r)))
    elif kind == "rain":
        cloud(cx, cy - 0.2 * r, r * 0.9)
        for dx in (-0.4, 0.0, 0.4):
            d.line((cx + dx * r, cy + 0.5 * r, cx + (dx - 0.1) * r, cy + 0.85 * r),
                   fill=rain_c, width=max(5, int(0.07 * r)))
    elif kind == "snow":
        cloud(cx, cy - 0.2 * r, r * 0.9)
        for dx in (-0.4, 0.0, 0.4):
            R = 0.07 * r
            d.ellipse((cx + dx * r - R, cy + 0.7 * r - R, cx + dx * r + R, cy + 0.7 * r + R), fill=cloud_c)
    elif kind == "storm":
        cloud(cx, cy - 0.2 * r, r * 0.9)
        pts = [(0.05, 0.2), (-0.25, 0.6), (0.0, 0.6), (-0.1, 0.95), (0.3, 0.5), (0.02, 0.5)]
        d.polygon([(cx + x * r, cy + y * r) for x, y in pts], fill=sun_c)
    img.alpha_composite(layer)


def weather_card_file(data):
    """کارت آب‌وهوا: پس‌زمینه‌ی ثابت و متن و آیکون از داده‌ی واقعی. اگه نشد None."""
    if not WEATHER_BG.is_file():
        return None
    try:
        img = _bg_image(str(WEATHER_BG)).copy()
        if img.size != (1280, 640):  # مختصات کارت برای ۱۲۸۰×۶۴۰ تنظیم شده؛ هر اندازه‌ی دیگه رو همین‌جا جابه‌جا می‌کنیم
            img = img.resize((1280, 640), Image.LANCZOS)
        d = ImageDraw.Draw(img)
        white = (255, 255, 255, 255)
        lav = (196, 181, 253, 255)
        soft = (230, 225, 245, 255)
        temp = round(float(data["temp"]))
        feels = round(float(data["feels"]))
        wind = round(float(data["wind"]))
        d.text((80, 50), "nobody", font=_font(44), fill=white)
        where = str(data["where"])[:26]
        _draw_heading(d, (80, 116), where, where, 46, lav)
        d.text((76, 160), f"{_num(temp)}°", font=_font(150), fill=white)
        d.text((80, 332), _t(data["cond_fa"], data["cond_en"]), font=_font(40), fill=soft)
        line = _t(f"حس {_num(feels)}° · رطوبت {_num(data['humidity'])}٪ · باد {_num(wind)} کیلومتر در ساعت",
                  f"Feels {_num(feels)}° · Humidity {_num(data['humidity'])}% · Wind {_num(wind)} km/h")
        d.text((80, 392), line, font=_font(28), fill=soft)
        _draw_weather_icon(img, data["kind"], 1050, 231, 105)
        for (x0, _x1), day in zip(((38, 422), (450, 830), (858, 1241)), data["days"][:3]):
            d.text((x0 + 28, 455), _t(day["label_fa"], day["label_en"]), font=_font(30), fill=lav)
            d.text((x0 + 28, 490), f"{_num(round(day['lo']))}° / {_num(round(day['hi']))}°",
                   font=_font(40), fill=white)
            d.text((x0 + 28, 534), _t(day["cond_fa"], day["cond_en"]), font=_font(24), fill=soft)
        return _card_bytes(img, "weather.png")
    except Exception:
        log.exception("weather card failed")
        return None


async def send_weather_card(message: Message, data):
    card = await asyncio.to_thread(weather_card_file, data)
    if card is not None:
        await message.answer_photo(card)


async def send_credits(target: Message, user):
    text = credits_text(user.id)
    card = None
    if not is_admin(user.id):
        typing = asyncio.create_task(keep_typing(target.bot, target.chat.id, "upload_photo"))
        try:
            card = await tokens_card_file(target.bot, user)
        finally:
            typing.cancel()
    if card is not None:
        await target.answer_photo(card, caption=text)
    else:
        await target.answer(text)


async def send_help(target: Message):
    card = await asyncio.to_thread(help_card_file)
    if card is not None:
        await target.answer_photo(card, caption=help_text())
    else:
        await target.answer(help_text())


async def send_screen(message: Message, text, markup):
    media = banner_input()
    if media is None:
        await message.answer(text, reply_markup=markup)
    else:
        await message.answer_photo(photo=media, caption=text, reply_markup=markup)


_banner_fid = None  # file_id بنر پیش‌فرض؛ بعد از اولین آپلود دیگه دوباره فرستاده نمی‌شه


async def edit_screen(cb: CallbackQuery, text, markup, photo=None):
    """صفحه‌ی فعلی را ویرایش می‌کند. photo=None یعنی بنر پیش‌فرض."""
    global _banner_fid
    msg = cb.message
    use_default = photo is None
    for attempt in range(2):
        media = photo or _banner_fid or banner_input()
        try:
            if media is None:
                await msg.edit_text(text, reply_markup=markup)
                return
            if msg.photo:
                res = await msg.edit_media(InputMediaPhoto(media=media, caption=text), reply_markup=markup)
            else:
                await msg.delete()
                res = await msg.answer_photo(photo=media, caption=text, reply_markup=markup)
            if use_default and isinstance(res, Message) and res.photo:
                _banner_fid = res.photo[-1].file_id
            return
        except Exception as e:  # مثلا "message is not modified"
            if use_default and _banner_fid and attempt == 0 and "not modified" not in str(e):
                _banner_fid = None  # شاید file_id خراب شده؛ یه بار دیگه با آپلود تازه امتحان کن
                continue
            log.warning("edit_screen: %s", e)
            return


async def safe_edit(msg: Message, text, markup=None):
    try:
        await msg.edit_text(text, reply_markup=markup)
    except Exception as e:  # مثلا "message is not modified" یا خطای parse
        log.debug("edit skipped: %s", e)


def btn(text, data, style=None):
    """دکمه‌ی اینلاین. style یکی از: primary, success, danger (رنگ دکمه)."""
    kw = {"text": text, "callback_data": data}
    if style:
        kw["style"] = style
    return InlineKeyboardButton(**kw)


def url_btn(text, url, style=None):
    kw = {"text": text, "url": url}
    if style:
        kw["style"] = style
    return InlineKeyboardButton(**kw)


def feedback_kb(fid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        btn("👍", f"fb:up:{fid}", "success"),
        btn("👎", f"fb:down:{fid}", "danger"),
    ]])


LIMIT_KEYS = {
    "daily_credits": ("توکن کاربر عادی", DAILY_CREDITS),
    "sub_credits": ("توکن کاربر اشتراکی", SUB_CREDITS_PER_WINDOW),
    "image_weekly": ("عکس هفتگی (عادی)", IMAGE_WEEKLY_LIMIT),
    "sub_image_weekly": ("عکس هفتگی (اشتراکی)", SUB_IMAGE_WEEKLY_LIMIT),
    "image_cost": ("هزینه‌ی هر عکس (توکن)", IMAGE_TOKEN_COST),
}


def limits_text():
    lines = [f"• {label}: <b>{cfg(k, d)}</b>" for k, (label, d) in LIMIT_KEYS.items()]
    return ("⚙️ <b>محدودیت‌ها</b>\n\n"
            "یکی رو بزن و عدد جدید رو بفرست. توکن‌ها با پنجره‌ی بعدی هر کاربر اعمال میشن.\n\n"
            + "\n".join(lines))


def limits_kb():
    rows = [[btn(f"{label}: {cfg(k, d)}", f"lim:{k}")] for k, (label, d) in LIMIT_KEYS.items()]
    rows.append([btn("🔙 بازگشت", "home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def bc_target_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🌍 همه‌ی کاربرها", "bcto:all")],
        [btn("⭐ فقط اشتراکی‌ها", "bcto:subs")],
        [btn("🕒 فعال در ۷ روز اخیر", "bcto:active")],
        [btn("❌ انصراف", "bc:no")],
    ])


def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("👥 کاربران", "users:0", "primary"), btn("📊 آمار", "stats")],
        [btn("📢 پیام همگانی", "broadcast"), btn("📤 خروجی CSV", "csv")],
        [btn("✏️ پرامپت", "prompt"), btn("🧠 تغییر مدل", "model")],
        [btn("🔌 انتخاب API", "api"), btn("💾 بک‌آپ الان", "backup")],
        [btn("⚙️ محدودیت‌ها", "limits"), btn("🎛 امکانات و روشن/خاموش", "features")],
        [btn("✖️ بستن", "close")],
    ])


def api_text():
    cur = get_setting("api_pref", "auto")
    strict = get_setting("api_strict", "0") == "1"
    return (
        "🔌 <b>انتخاب API</b>\n\n"
        f"انتخاب فعلی: <code>{esc(cur)}</code>\n"
        f"حالت: {'فقط همین API' if strict else 'با پشتیبان'}\n\n"
        "هر درخواست اول از API انتخاب‌شده امتحان می‌شه."
    )


def api_kb():
    cur = get_setting("api_pref", "auto")
    strict = get_setting("api_strict", "0") == "1"
    rows = [[btn(("✅ " if cur == "auto" else "") + "🔀 خودکار (ترتیب پیش‌فرض)", "apisel:auto")]]
    for name in _configured_names():
        mark = "✅ " if cur == name else ""
        rows.append([btn(mark + API_LABELS.get(name, name), f"apisel:{name}")])
    rows.append([btn("🔒 فقط همین API: روشن" if strict else "🔓 فقط همین API: خاموش", "apistrict")])
    rows.append([btn("🔙 بازگشت", "home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def refresh_api_screen(cb: CallbackQuery):
    try:
        await cb.message.edit_text(api_text(), reply_markup=api_kb())
    except Exception:
        pass


def back_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("🔙 بازگشت", "home")]])


def user_home_kb():
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        btn("▸ توکن‌هام", "credits"),
        btn("▸ پروفایلم", "profile"),
    ], [
        btn("★ اشتراک", "buy", "success"),
        btn("▸ نمونه سؤال", "examples"),
    ], [
        btn("▸ بازار امروز", "prices"),
        btn("▸ عکس به PDF", "pdf"),
    ], [
        btn("▸ راهنما", "help"),
        btn("▸ گفتگوی تازه", "reset"),
    ]])
    if MINI_APP_URL:
        kb.inline_keyboard.insert(0, [InlineKeyboardButton(
            text="▸ مینی‌اپ nobody", web_app=WebAppInfo(url=MINI_APP_URL))])
    return kb


def users_kb(rows, page, total):
    kb = []
    for r in rows:
        icon = "🚫" if r["is_banned"] else "🟢"
        name = r["first_name"] or str(r["id"])
        kb.append([btn(f"{icon} {name}", f"user:{r['id']}", "danger" if r["is_banned"] else None)])
    nav = []
    if page > 0:
        nav.append(btn("◀️ قبلی", f"users:{page - 1}"))
    if (page + 1) * PAGE_SIZE < total:
        nav.append(btn("بعدی ▶️", f"users:{page + 1}"))
    if nav:
        kb.append(nav)
    kb.append([btn("🔙 بازگشت", "home")])
    return InlineKeyboardMarkup(inline_keyboard=kb)


def user_kb(uid, banned):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🔓 آزاد کردن" if banned else "🚫 مسدود کردن",
             f"{'unban' if banned else 'ban'}:{uid}",
             "success" if banned else "danger")],
        [btn("🧹 پاک کردن تاریخچه", f"clearh:{uid}"),
         btn("💬 پیام مستقیم", f"dm:{uid}")],
        [btn("🎁 هدیه توکن", f"gift:{uid}")],
        [btn("⭐ اشتراک ۳۰ روز", f"subg:{uid}:30", "success"),
         btn("⭐ اشتراک ۹۰ روز", f"subg:{uid}:90", "success")],
        [btn("🚫 لغو اشتراک", f"subx:{uid}", "danger")],
        [btn("🔙 لیست کاربران", "users:0")],
    ])


def stats_text():
    now_s = _utc_now().strftime(_WINDOW_FMT)
    total = db_run("SELECT COUNT(*) AS c FROM users", fetch="one")["c"]
    banned = db_run("SELECT COUNT(*) AS c FROM users WHERE is_banned=1", fetch="one")["c"]
    new_week = db_run("SELECT COUNT(*) AS c FROM users WHERE joined_at >= datetime('now','-7 days')",
                      fetch="one")["c"]
    today = db_run("SELECT COUNT(*) AS c FROM users WHERE date(last_seen)=date('now')", fetch="one")["c"]
    subs = db_run("SELECT COUNT(*) AS c FROM users WHERE sub_until > ?", (now_s,), "one")["c"]
    msgs = db_run("SELECT COALESCE(SUM(msg_count),0) AS c FROM users", fetch="one")["c"]
    img_today = db_run("SELECT COUNT(*) AS c FROM image_log WHERE date(created_at)=date('now')",
                       fetch="one")["c"]
    paid = db_run("SELECT COUNT(*) AS c, COALESCE(SUM(amount),0) AS s FROM payments WHERE status='approved'",
                  fetch="one")
    pending = db_run("SELECT COUNT(*) AS c FROM payments WHERE status='pending'", fetch="one")["c"]
    up = db_run("SELECT COUNT(*) AS c FROM feedback WHERE rating=1", fetch="one")["c"]
    down = db_run("SELECT COUNT(*) AS c FROM feedback WHERE rating=-1", fetch="one")["c"]
    model = esc(get_setting("model", AI_MODEL))
    return (
        "📊 <b>داشبورد</b>\n\n"
        f"👥 کل کاربران: <b>{total}</b>  (جدید ۷ روز: {new_week})\n"
        f"🟢 فعال امروز: <b>{today}</b>\n"
        f"⭐ اشتراکی فعال: <b>{subs}</b>\n"
        f"🚫 مسدود: {banned}\n\n"
        f"💬 کل پیام‌های AI: {msgs}\n"
        f"🎨 عکس امروز: {img_today}\n"
        f"👍 {up}  |  👎 {down}\n\n"
        f"🧾 پرداخت تأییدشده: <b>{paid['c']}</b> ({paid['s']:,} تومان)\n"
        f"⏳ پرداخت در انتظار: {pending}\n\n"
        f"🧠 مدل: <code>{model}</code>\n"
        f"🔌 API: <code>{esc(get_setting('api_pref', 'auto'))}</code>"
    )


def greeting():
    h = datetime.now(TEHRAN).hour
    if h < 5:
        return "شب بخیر"
    if h < 12:
        return "صبح بخیر"
    if h < 17:
        return "ظهر بخیر"
    if h < 21:
        return "عصر بخیر"
    return "شب بخیر"


def help_text():
    body = (
        "💬 <b>گفتگو</b>\n"
        "• هر سوالی توی پیوی بپرس\n"
        f"• توی گروه منشنم کن (@{BOT_USERNAME}) یا ریپلای بزن\n"
        "• عکس بفرست تا توضیحش بدم\n"
        "• PDF یا فایل متنی بفرست تا خلاصه‌ش کنم (سؤال‌های بعدی تا ۳۰ دقیقه)\n\n"
        "⚡ <b>ابزارها</b>\n"
        "• عبارت ریاضی ← فوری و رایگان\n"
        "• «ساعت ۲۰ یادم بنداز…» ← یادآوری\n"
        "• «یه یادداشت بذار…» ← یادداشت\n"
        f"• @{BOT_USERNAME} سؤالت ← حالت اینلاین\n"
        "• /task هدف ← کار چندمرحله‌ای\n\n"
        "⚙️ <b>دستورها</b>\n"
        "• /tokens ← توکن‌های الانت\n"
        "• /buy ← خرید اشتراک (توکن و عکس بیشتر)\n"
        "• 🎙 پیام صوتی بفرست، جوابش رو می‌دم\n"
        "• /translate ← ریپلای روی پیام، ترجمه‌ش\n"
        "• /quiz موضوع ← معلم خصوصی (/endquiz ← پایان)\n"
        "• /enhance ← عکس رو بفرست یا ریپلای کن، کیفیتش بالا می‌ره\n"
        "• /rewrite [رسمی|خودمونی|کوتاه] متن ← بازنویسی یا غلط‌گیری متن\n"
        "• /fixcode کد یا خطا ← علت خطا و نسخه‌ی درست\n"
        "• /flash ← خلاصه و فلش‌کارت از متن یا فایل اخیرت\n"
        "• /voicereply ← روشن/خاموش کردن جواب صوتی\n"
        f"• /image توضیح ← ساخت عکس ({cfg('image_cost', IMAGE_TOKEN_COST)} توکن، {cfg('image_weekly', IMAGE_WEEKLY_LIMIT)} بار در هفته)\n"
        "• /profile ← پروفایلت: پلن، توکن و وضعیت\n"
        "• /prices ← نرخ دلار، یورو و طلا\n"
        "• /pdf ← چند عکس رو به یه PDF تبدیل کن (با /done)\n"
        "• /memory ← حافظه‌ی بلندمدت (/memory on یا off)\n"
        "• /forget شماره یا all ← پاک‌کردن حافظه\n"
        "• /reset ← پاک‌کردن گفتگو\n"
        "• /stats ← آمار (فقط سازنده)"
    )
    return card("📌", "راهنما", body)


async def show_users(cb: CallbackQuery, page: int):
    total = db_run("SELECT COUNT(*) AS c FROM users", fetch="one")["c"]
    rows = db_run(
        "SELECT id, first_name, is_banned FROM users ORDER BY last_seen DESC LIMIT ? OFFSET ?",
        (PAGE_SIZE, page * PAGE_SIZE),
        "all",
    )
    if total:
        text = f"👥 <b>کاربران</b> (مجموع: {total})\nیکی رو انتخاب کن 👇"
    else:
        text = "هنوز کاربری ثبت نشده 🤷"
    await edit_screen(cb, text, users_kb(rows, page, total))


async def show_user(cb: CallbackQuery, uid: int):
    u = get_user(uid)
    if not u:
        await cb.message.answer("این کاربر پیدا نشد.")
        return
    photo = None
    try:
        pics = await cb.bot.get_user_profile_photos(uid, limit=1)
        if pics.total_count:
            photo = pics.photos[0][-1].file_id
    except Exception:
        pass
    username = f"@{esc(u['username'])}" if u["username"] else "—"
    status = "🚫 مسدود" if u["is_banned"] else "✅ فعال"
    daily, bonus = credits_info(uid)
    text = (
        f"👤 <b>{esc(u['first_name'] or '')}</b>\n\n"
        f"🆔 <code>{u['id']}</code>\n"
        f"🔗 {username}\n"
        f"💬 تعداد پیام: {u['msg_count']}\n"
        f"📅 عضویت: {u['joined_at']}\n"
        f"👁 آخرین فعالیت: {u['last_seen']}\n"
        f"🎟 توکن این دوره: {daily} | هدیه: {bonus}\n"
        f"وضعیت: {status}"
    )
    await edit_screen(cb, text, user_kb(uid, bool(u["is_banned"])), photo=photo)


# ---------- دستورات ----------
_SCRAMBLE_GLYPHS = "01/#$%&*+=?▓░▒"


def _scramble_frames(target: str, steps: int = 6) -> list[str]:
    """فریم‌های «خوانا شدن» متن: حروف به‌ترتیب از نویز بیرون میان."""
    frames = []
    for k in range(steps):
        revealed = round(len(target) * (k + 1) / steps)
        noise = "".join(ch if i < revealed else random.choice(_SCRAMBLE_GLYPHS)
                        for i, ch in enumerate(target))
        frames.append(f"<b>{noise}</b>▌")
    return frames


async def start_intro(message: Message):
    """انیمیشن کوتاه قبل از منو: اسم برند تایپ می‌شه و بعد پیام پاک می‌شه. خطا = بی‌صدا رد شدن."""
    msg = None
    try:
        msg = await message.answer("▫️")
        for frame in _scramble_frames("nobody"):
            await asyncio.sleep(0.12)
            await msg.edit_text(frame)
        await asyncio.sleep(0.2)
        await msg.edit_text("✨ <i>خوش اومدی…</i>")
        await asyncio.sleep(0.25)
    except Exception:
        log.debug("start intro skipped", exc_info=True)
    finally:
        if msg is not None:
            try:
                await msg.delete()
            except Exception:
                pass


def user_welcome_text(user, theme=None) -> str:
    """متن منوی اصلی کاربر عادی. theme اگه نباشه، تم فعلی خونده می‌شه."""
    uid = user.id
    name = esc(user.first_name or "")
    theme = theme or user_theme(uid)
    daily, _bonus = credits_info(uid)
    total = window_total(uid)
    return USER_WELCOME.format(name=name, daily=daily, total=total, bar=bar(daily, total),
                               sub=sub_line(uid), reset=reset_in_text(uid), greet=greeting(),
                               icon=theme["welcome"], theme=theme["name"], sep=SEP,
                               img_cost=cfg("image_cost", IMAGE_TOKEN_COST))


async def _delete_quiet(bot: Bot, chat_id: int, message_id: int):
    """پاک کردن پیام بی‌صدا؛ اگه پیام قبلاً پاک شده یا خیلی قدیمیه، مهم نیست."""
    try:
        await bot.delete_message(chat_id, message_id)
    except Exception as e:
        log.debug("old menu delete skipped: %s", e)


@router.message(CommandStart())
async def cmd_start(message: Message):
    upsert_user(message.from_user)
    name = esc(message.from_user.first_name or "")
    log.info("start: user=%s admin=%s chat=%s", message.from_user.id,
             is_admin(message.from_user.id), message.chat.type)
    if is_admin(message.from_user.id):
        admin_text = f"سلام سازنده‌ی عزیزم 🥰 خوش برگشتی {name}!\n\n{ADMIN_HOME}"
        try:
            await send_screen(message, admin_text, admin_kb())
        except Exception:
            # اگه بنر نشد، متن بدون بنر فرستاده می‌شه و خطا توی لاگ می‌ره
            log.exception("admin start banner failed, sending text")
            await message.answer(admin_text, reply_markup=admin_kb())
        log.info("start: admin menu sent to %s", message.from_user.id)
    else:
        theme = rotate_theme(message.from_user.id)
        uid = message.from_user.id
        welcome = user_welcome_text(message.from_user, theme)
        banner_task = asyncio.create_task(user_banner(message.bot, message.from_user))
        await start_intro(message)
        banner = await banner_task
        private = message.chat.type == "private"
        old = db_run("SELECT menu_msg FROM users WHERE id=?", (uid,), "one") if private else None
        sent = None
        if banner is not None:
            try:
                sent = await message.answer_photo(photo=banner, caption=welcome, reply_markup=user_home_kb())
            except Exception:
                # اگه ارسال با بنر شکست خورد، منو بدون بنر فرستاده می‌شه و خطا توی لاگ ثبت می‌شه
                log.exception("start banner send failed, falling back to text menu")
        if sent is None:
            sent = await message.answer(welcome, reply_markup=user_home_kb())
        log.info("start menu sent to %s (msg %s, buttons=%s)", uid, sent.message_id,
                 bool(sent.reply_markup and sent.reply_markup.inline_keyboard))
        if private:
            # منوی جدید ثبت می‌شه و قدیمی بعد از ارسال جدید پاک می‌شه تا اگه ارسال شکست خورد، منو از دست نره
            db_exec("UPDATE users SET menu_msg=? WHERE id=?", (sent.message_id, uid))
            if old and old["menu_msg"] and old["menu_msg"] != sent.message_id:
                asyncio.create_task(_delete_quiet(message.bot, message.chat.id, old["menu_msg"]))


@router.message(Command("admin"))
async def cmd_admin(message: Message):
    if not is_admin(message.from_user.id):
        await message.reply("این دستور فقط مال سازنده‌ست. برو یه کاری بکن 😒")
        return
    if message.chat.type != ChatType.PRIVATE:
        await message.reply("پنل رو توی پیوی باز کن.")
        return
    await send_screen(message, ADMIN_HOME, admin_kb())


@router.message(Command("reset"))
async def cmd_reset(message: Message):
    clear_history(chat_key(message.chat.id))
    await message.reply("🔄 گفتگو ریست شد.")


@router.message(Command("memory"))
async def cmd_memory(message: Message, command: CommandObject):
    upsert_user(message.from_user)
    if message.chat.type != ChatType.PRIVATE:
        await message.reply("این دستور فقط توی پیوی کار می‌کنه 🔒")
        return
    uid = message.from_user.id
    arg = (command.args or "").strip().lower()
    if arg in ("on", "روشن"):
        set_memory_enabled(uid, True)
        await message.reply("🧠 حافظه روشن شد. هر وقت بگی «یادت باشه…» ذخیره می‌کنم.")
        return
    if arg in ("off", "خاموش"):
        set_memory_enabled(uid, False)
        await message.reply("🧠 حافظه خاموش شد. موارد قبلی هم سر جاشون هستن؛ با /forget all پاکشون کن.")
        return
    rows = list_memories(uid)
    status = "🟢 روشن" if memory_enabled(uid) else "🔴 خاموش"
    items = "\n".join(f"<code>#{r['id']}</code> · {esc(r['content'])}" for r in rows) or "هنوز چیزی ذخیره نکردم."
    await message.reply(card(
        "🧠", "حافظه‌ی من", f"وضعیت: <b>{status}</b>\n\n{items}",
        footer="پاک کردن: /forget شماره یا /forget all · روشن و خاموش: /memory on یا off",
    ))


@router.message(Command("forget"))
async def cmd_forget(message: Message, command: CommandObject):
    upsert_user(message.from_user)
    if message.chat.type != ChatType.PRIVATE:
        await message.reply("این دستور فقط توی پیوی کار می‌کنه 🔒")
        return
    uid = message.from_user.id
    arg = (command.args or "").strip().lower()
    if arg in ("all", "همه"):
        n = forget_memories(uid)
        await message.reply(f"🧹 {n} مورد پاک شد.")
        return
    if not arg.isdigit():
        await message.reply("بنویس: /forget شماره یا /forget all")
        return
    n = forget_memories(uid, int(arg))
    await message.reply("🧹 پاک شد." if n else "همچین شماره‌ای پیدا نکردم.")


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message.from_user.id):
        await message.reply("آمار فقط مال سازنده‌ست. بیخیال 😏")
        return
    await message.answer(stats_text())


@router.message(Command("help"))
async def cmd_help(message: Message):
    await send_help(message)


def current_plan_title(uid) -> str | None:
    """اسم آخرین پلن تأییدشده‌ی کاربر، یا None."""
    row = db_run("SELECT plan FROM payments WHERE user_id=? AND status='approved' "
                 "ORDER BY id DESC LIMIT 1", (uid,), "one")
    if row and row["plan"] in PLANS:
        return PLANS[row["plan"]]["title"]
    return None


def profile_text(user) -> str:
    uid = user.id
    row = get_user(uid)
    msgs = row["msg_count"] or 0
    if is_admin(uid):
        plan, status = "سازنده", "👑 سازنده"
        tokens_line = "♾ نامحدود"
    else:
        daily, bonus = credits_info(uid)
        total = window_total(uid)
        if row["is_banned"]:
            status = "🚫 مسدود"
        elif sub_active(uid):
            status = "⭐ فعال"
        else:
            status = "🆓 رایگان"
        plan = (current_plan_title(uid) or "رایگان") if sub_active(uid) else "رایگان"
        tokens_line = f"<b>{daily}</b> از {total}  {bar(daily, total)}"
        if bonus:
            tokens_line += f"\n🎁 هدیه: <b>{bonus}</b>"
    body = "\n".join([
        f"🆔 شناسه: <code>{uid}</code>",
        f"💎 پلن: <b>{plan}</b>",
        f"🎟 توکن: {tokens_line}",
        f"📊 تعداد پیام‌ها: <b>{msgs}</b>",
        "",
        f"⚡ وضعیت: {status}",
    ])
    return card("👤", "پروفایل من", body, footer="برای توکن و عکس بیشتر: /buy")


@router.message(Command("profile"))
async def cmd_profile(message: Message):
    upsert_user(message.from_user)
    await message.answer(profile_text(message.from_user), reply_markup=back_kb())


@router.message(Command("tokens"))
async def cmd_tokens(message: Message):
    upsert_user(message.from_user)
    await send_credits(message, message.from_user)


# ---------- وظایف چندمرحله‌ای (/task) ----------
TASK_MAX_STEPS = 5
TASK_RESULT_LIMIT = 1500
running_tasks: set[int] = set()
task_refs: set = set()

PLANNER_PROMPT = (
    "تو برنامه‌ریز یه ایجنت هستی. هدف کاربر رو به حداکثر ۵ مرحله‌ی مشخص و قابل اجرا تقسیم کن. "
    "هر مرحله باید با ابزارهای موجود انجام بشه: جستجوی وب، خوندن لینک، ماشین‌حساب، یادداشت، یادآوری و ساخت فایل متنی. "
    "اگه کاربر یادآوری خواست، در مرحله‌ی مربوطه بگو از set_reminder استفاده کن و زمان رو با فرمت YYYY-MM-DD HH:MM به وقت تهران بنویس. "
    "فقط یه آرایه‌ی JSON برگردون، بدون هیچ متن اضافه، با این شکل: "
    '[{"title": "عنوان کوتاه", "instruction": "دستور کامل برای این مرحله"}]'
)


@router.message(Command("image"))
async def cmd_image(message: Message, bot: Bot, command: CommandObject):
    user = message.from_user
    if user is None or user.is_bot:
        return
    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        return
    if not await is_channel_member(bot, user.id):
        await message.reply(JOIN_TEXT, reply_markup=join_kb())
        return

    prompt = (command.args or "").strip()
    if not prompt:
        await message.answer(card("🎨", "ساخت عکس", image_info_body(user.id)))
        return
    if len(prompt) > 500:
        await message.answer("توضیح عکس خیلی بلنده؛ تا ۵۰۰ کاراکتر بنویس.")
        return

    admin = is_admin(user.id)
    spent = None
    if not admin:
        if images_used_week(user.id) >= image_limit(user.id):
            await message.answer(
                f"🎨 این هفته {image_limit(user.id)} عکس ساختی. "
                f"دوباره بعد از <b>{images_reset_text(user.id)}</b> می‌تونی."
            )
            return
        spent = spend_credits(user.id, cfg('image_cost', IMAGE_TOKEN_COST))
        if spent is None:
            await message.answer(f"🎟 ساخت عکس {cfg('image_cost', IMAGE_TOKEN_COST)} توکن می‌خواد و الان توکن کافی نداری.")
            return

    placeholder = await message.answer("🎨 <i>دارم عکسو می‌سازم… چند ثانیه صبر کن</i>")
    typing_task = asyncio.create_task(keep_typing(bot, message.chat.id, "upload_photo"))
    try:
        data = await generate_image(await image_prompt_en(prompt))
    except Exception:
        log.exception("image generation failed")
        typing_task.cancel()
        if spent is not None:
            refund_credits(user.id, spent)
        await safe_edit(placeholder, "⚠️ ساخت عکس نشد و توکنت برگشت. یه کم بعد دوباره امتحان کن.")
        return
    typing_task.cancel()
    if not admin:
        log_image(user.id)
    await message.answer_photo(BufferedInputFile(data, filename="nobody.png"),
                               caption=f"🎨 {esc(prompt)[:900]}")
    try:
        await placeholder.delete()
    except Exception:
        pass


def parse_plan(text: str) -> list[dict]:
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end <= start:
        raise ValueError("no json array in plan")
    data = json.loads(text[start:end + 1])
    steps = []
    for item in data if isinstance(data, list) else []:
        if isinstance(item, dict) and str(item.get("instruction", "")).strip():
            steps.append({
                "title": str(item.get("title") or "مرحله")[:60],
                "instruction": str(item["instruction"]).strip()[:800],
            })
    if not steps:
        raise ValueError("empty plan")
    return steps[:TASK_MAX_STEPS]


async def make_plan(goal: str) -> list[dict]:
    now = datetime.now(TEHRAN).strftime("%Y-%m-%d %H:%M")
    msgs = [
        {"role": "system", "content": PLANNER_PROMPT + f"\nزمان فعلی (تهران): {now}"},
        {"role": "user", "content": goal},
    ]
    content, _ = await stream_round(msgs, [], NullUI())
    return parse_plan(content or "")


async def run_task(bot: Bot, chat_id: int, user_id: int, admin: bool, goal: str, status):
    """هدف رو به مرحله‌ها می‌شکنه، هر مرحله رو جداگانه اجرا می‌کنه و آخر نتیجه و فایل‌ها رو می‌فرسته."""

    def charge():
        return "admin" if admin else spend_credit(user_id)

    def refund(kind):
        if kind and kind != "admin":
            refund_credit(user_id, kind)

    ctx = {
        "user_id": user_id, "chat_id": chat_id, "is_admin": admin, "bot": bot,
        "files": [], "tools": get_tool_schemas(admin) + [TASK_FILE_TOOL],
    }
    try:
        kind = charge()
        if kind is None:
            await safe_edit(status, "🪫 توکنت برای ساختن برنامه کافی نیست.")
            return
        try:
            plan = await make_plan(goal)
        except Exception:
            log.exception("task planning failed")
            refund(kind)
            await safe_edit(status, "⚠️ نتونستم برای این هدف برنامه بریزم. هدف رو واضح‌تر بنویس.")
            return

        states = ["⏳"] * len(plan)

        def render(extra=""):
            lines = [f"🧭 <b>{esc(goal[:200])}</b>", ""]
            lines += [f"{states[i]} {i + 1}. {esc(st['title'])}" for i, st in enumerate(plan)]
            if extra:
                lines += ["", esc(extra)]
            return "\n".join(lines)

        await safe_edit(status, render("هر مرحله یک توکن مصرف می‌کنه."))
        results = []
        for i, st in enumerate(plan):
            kind = charge()
            if kind is None:
                states[i] = "⏸"
                await safe_edit(status, render("🪫 توکنت تموم شد؛ بقیه‌ی مراحل انجام نشد."))
                break
            prev = "\n".join(f"- {t}: {r[:TASK_RESULT_LIMIT]}" for t, r in results) or "(هنوز نتیجه‌ای نیست)"
            msgs = [
                {"role": "system", "content": system_prompt_for(user_id)},
                {"role": "user", "content": (
                    f"هدف کلی: {goal}\n"
                    f"مرحله {i + 1} از {len(plan)}: {st['title']}\n"
                    f"دستور این مرحله: {st['instruction']}\n\n"
                    f"نتایج مراحل قبلی:\n{prev}\n\n"
                    "فقط همین مرحله رو انجام بده و نتیجه‌ش رو خلاصه و واضح بنویس."
                )},
            ]
            states[i] = "🔄"
            await safe_edit(status, render())
            try:
                out = (await run_agent(msgs, ctx, NullUI()) or "").strip()
                if not out:
                    raise ValueError("empty step output")
            except Exception:
                log.exception("task step %s failed", i + 1)
                refund(kind)
                states[i] = "❌"
                await safe_edit(status, render("⚠️ این مرحله انجام نشد؛ بقیه‌ی مراحل متوقف شد."))
                break
            states[i] = "✅"
            results.append((st["title"], out))
        else:
            await safe_edit(status, render("✅ تموم شد."))

        if results:
            await bot.send_message(chat_id, "🏁 <b>نتیجه</b>\n\n" + esc(results[-1][1][:3500]))
        for name, path in ctx["files"]:
            try:
                await bot.send_document(chat_id, FSInputFile(path, filename=name))
            finally:
                try:
                    os.remove(path)
                except OSError:
                    pass
    except Exception:
        log.exception("task failed")
        await safe_edit(status, "⚠️ اجرای کار با خطا تموم شد.")
    finally:
        running_tasks.discard(user_id)


@router.message(Command("task"))
async def cmd_task(message: Message, bot: Bot):
    user = message.from_user
    if user is None or user.is_bot:
        return
    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        log_banned_attempt(user)
        return
    if not await is_channel_member(bot, user.id):
        await message.reply(JOIN_TEXT, reply_markup=join_kb())
        return
    if not is_admin(user.id) and rate_limited(user.id):
        await message.reply("یه کم آروم‌تر! حداکثر ۸ پیام در دقیقه 😤")
        return
    goal = (message.text or "").partition(" ")[2].strip()
    if not goal:
        await message.reply(
            "هدفت رو بعد از /task بنویس. مثلاً:\n"
            "/task نتیجه‌ی جستجو درباره‌ی هوش مصنوعی رو خلاصه کن و ساعت ۱۸ یادم بنداز"
        )
        return
    if user.id in running_tasks:
        await message.reply("یه کار در حال اجرا داری؛ صبر کن تموم شه.")
        return
    running_tasks.add(user.id)
    status = await message.reply("🧭 در حال ساختن برنامه…")
    bg = asyncio.create_task(run_task(bot, message.chat.id, user.id, is_admin(user.id), goal, status))
    task_refs.add(bg)
    bg.add_done_callback(task_refs.discard)


# ---------- حالت‌های ادمین (FSM) ----------
@router.message(Admin.broadcast, F.text)
async def got_broadcast(message: Message, state: FSMContext):
    await state.update_data(text=message.text)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        btn("✅ ارسال", "bc:go", "success"),
        btn("❌ انصراف", "bc:no"),
    ]])
    await message.answer(
        f"📢 <b>پیش‌نمایش:</b>\n\n{esc(message.text)}\n\nارسال کنم؟", reply_markup=kb
    )


@router.message(Admin.dm, F.text)
async def got_dm(message: Message, state: FSMContext, bot: Bot):
    target = (await state.get_data()).get("target")
    try:
        await bot.send_message(target, f"📩 <b>پیام از سازنده:</b>\n\n{esc(message.text)}")
        await message.answer("✅ ارسال شد.")
    except Exception as e:
        await message.answer(f"❌ ارسال نشد: {esc(str(e))}")
    await state.clear()


@router.message(Admin.limit, F.text)
async def got_limit(message: Message, state: FSMContext):
    key = (await state.get_data()).get("key")
    raw = message.text.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    try:
        n = int(raw)
    except ValueError:
        await message.answer("فقط عدد بفرست.")
        return
    if key not in LIMIT_KEYS or n < 0 or n > 100000:
        await message.answer("عدد باید بین ۰ تا ۱۰۰٬۰۰۰ باشه.")
        return
    set_setting("lim_" + key, str(n))
    await state.clear()
    await message.answer(f"✅ «{LIMIT_KEYS[key][0]}» شد: {n}\n\n" + limits_text(), reply_markup=limits_kb())


@router.message(Admin.gift, F.text)
async def got_gift(message: Message, state: FSMContext, bot: Bot):
    target = (await state.get_data()).get("target")
    raw = message.text.strip().translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    try:
        n = int(raw)
    except ValueError:
        await message.answer("فقط عدد بفرست. دوباره بنویس یا /admin رو بزن.")
        return
    if n == 0 or abs(n) > 1000:
        await message.answer("عدد باید بین ۱ تا ۱۰۰۰ (یا منفی) باشه.")
        return
    await state.clear()
    db_exec("UPDATE users SET bonus=MAX(0, bonus+?) WHERE id=?", (n, target))
    _, bonus = credits_info(target)
    await message.answer(f"✅ {n:+d} توکن برای کاربر {target} ثبت شد. هدیه‌ی فعلیش: {bonus}")
    if n > 0:
        try:
            await bot.send_message(target, f"🎁 سازنده {n} توکن هدیه بهت داد!")
        except Exception:
            pass


@router.message(Admin.prompt, F.text)
async def got_prompt(message: Message, state: FSMContext):
    val = message.text.strip()
    if val.lower() == "reset":
        set_setting("system_prompt", None)
        await message.answer("🔄 پرامپت به پیش‌فرض برگشت.")
    else:
        set_setting("system_prompt", val)
        await message.answer("✅ پرامپت جدید ذخیره شد.")
    await state.clear()


@router.message(Admin.model, F.text)
async def got_model(message: Message, state: FSMContext):
    val = message.text.strip()
    set_setting("model", None if val.lower() == "default" else val)
    await message.answer(f"✅ مدل فعلی: {esc(get_setting('model', AI_MODEL))}")
    await state.clear()


# ---------- دکمه‌ها ----------
@router.callback_query()
async def on_callback(cb: CallbackQuery, state: FSMContext, bot: Bot):
    action, _, arg = (cb.data or "").partition(":")

    if action == "dice":
        op, _, gid = arg.partition(":")
        await dice_callback(cb, bot, op, gid)
        return

    # ----- دکمه‌های عمومی (همه می‌تونن بزنن) -----
    if action == "help":
        await cb.answer()
        await send_help(cb.message)
        return

    if action == "examples":
        await cb.answer()
        await cb.message.answer(examples_text())
        return

    if action == "buy":
        await cb.answer()
        if cb.message.chat.type != "private":
            await cb.message.answer("اشتراک رو توی پیوی بگیر 🙂")
            return
        await send_plans(cb.message, cb.from_user.id)
        return

    if action == "plan":
        await cb.answer()
        if cb.message.chat.type != "private":
            await cb.message.answer("اشتراک رو توی پیوی بگیر 🙂")
            return
        await start_purchase(cb.message, cb.from_user, state, arg)
        return

    if action == "credits":
        await cb.answer()
        await send_credits(cb.message, cb.from_user)
        return

    if action == "profile":
        await cb.answer()
        await cb.message.answer(profile_text(cb.from_user), reply_markup=back_kb())
        return

    if action == "prices":
        await cb.answer()
        text = await prices_text()
        if cb.message.photo:
            await cb.message.answer(text, reply_markup=prices_kb())
        else:
            await safe_edit(cb.message, text, prices_kb())
        return

    if action == "pdf":
        await cb.answer()
        if cb.message.chat.type != "private":
            await cb.message.answer("عکس به PDF رو توی پیوی بگیر 🙂")
            return
        await start_pdf(cb.message, state)
        return

    if action == "reset":
        clear_history(chat_key(cb.message.chat.id))
        await cb.answer("گفتگو ریست شد ✅")
        return

    if action == "joincheck":
        if await is_channel_member(bot, cb.from_user.id):
            await cb.answer("ممنونم ✅ حالا بپرس")
        else:
            await cb.answer("هنوز عضو نشدی 😒", show_alert=True)
        return

    if action == "fb":
        kind, _, fid = arg.partition(":")
        rating = 1 if kind == "up" else -1
        changed = db_exec(
            "UPDATE feedback SET rating=? WHERE id=? AND rating IS NULL",
            (rating, int(fid)),
        )
        if changed:
            await cb.answer("ممنونم! ثبت شد ✅")
            try:
                await cb.message.edit_reply_markup(reply_markup=None)
            except Exception:
                pass
        else:
            await cb.answer("قبلاً ثبت شده 🙂")
        return

    # «بازگشت» توی بخش‌های کاربر عادی: برگرده به منوی خودش
    if action == "home" and not is_admin(cb.from_user.id):
        await cb.answer()
        await edit_screen(cb, user_welcome_text(cb.from_user), user_home_kb())
        return

    # ----- از این به بعد فقط سازنده -----
    if not is_admin(cb.from_user.id):
        await cb.answer("این بخش فقط مال سازنده‌ست 😒", show_alert=True)
        return
    await cb.answer()

    if action == "home":
        await state.clear()
        await edit_screen(cb, ADMIN_HOME, admin_kb())

    elif action == "subg":
        uid_s, _, days_s = arg.partition(":")
        uid, days = int(uid_s), int(days_s)
        activate_subscription(uid, days)
        await show_user(cb, uid)
        try:
            await bot.send_message(uid, f"⭐ سازنده اشتراک {days} روزه برات فعال کرد! 💜")
        except Exception:
            pass

    elif action == "subx":
        db_exec("UPDATE users SET sub_until=NULL WHERE id=?", (int(arg),))
        await show_user(cb, int(arg))

    elif action == "limits":
        await edit_screen(cb, limits_text(), limits_kb())

    elif action == "lim":
        if arg not in LIMIT_KEYS:
            return
        await state.set_state(Admin.limit)
        await state.update_data(key=arg)
        await cb.message.answer(
            f"عدد جدید برای «{LIMIT_KEYS[arg][0]}» رو بفرست (فعلی: {cfg(arg, LIMIT_KEYS[arg][1])})"
        )

    elif action == "users":
        await show_users(cb, int(arg or 0))

    elif action == "user":
        await show_user(cb, int(arg))

    elif action in ("ban", "unban"):
        uid = int(arg)
        if uid == ADMIN_ID:
            await cb.message.answer("خودتو نمی‌تونی بن کنی 😂")
        else:
            set_banned(uid, 1 if action == "ban" else 0)
            await show_user(cb, uid)

    elif action == "clearh":
        clear_history(chat_key(int(arg)))
        await cb.message.answer("🧹 تاریخچه‌ی این کاربر پاک شد.")

    elif action == "gift":
        await state.set_state(Admin.gift)
        await state.update_data(target=int(arg))
        await cb.message.answer(
            "چند توکن هدیه بدم؟ یه عدد بفرست (مثلاً 5). عدد منفی هم بفرستی ازش کم می‌شه 🙂"
        )

    elif action == "dm":
        await state.set_state(Admin.dm)
        await state.update_data(target=int(arg))
        await cb.message.answer("متن پیامت رو بفرست تا مستقیم برای کاربر ارسال کنم ✍️")

    elif action == "stats":
        await edit_screen(cb, stats_text(), back_kb())

    elif action == "csv":
        data = users_csv()
        await cb.message.answer_document(
            BufferedInputFile(data, filename="users.csv"),
            caption="📤 خروجی کاربرها",
        )

    elif action == "backup":
        await cb.message.answer("⏳ در حال ساخت بک‌آپ…")
        await send_backup(bot, cb.from_user.id)

    elif action == "ok":
        result = await confirm_pending(bot, int(arg))
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await cb.message.answer(result)

    elif action == "no":
        cancel_pending(int(arg))
        try:
            await cb.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await cb.message.answer("❌ لغو شد.")

    elif action == "broadcast":
        await cb.message.answer("📢 به کی بفرستم؟", reply_markup=bc_target_kb())

    elif action == "bcto":
        await state.set_state(Admin.broadcast)
        await state.update_data(target=arg)
        await cb.message.answer("متن پیام همگانی رو بفرست ✍️ (بعدش ازت تأیید می‌گیرم)")

    elif action == "bc":
        if arg == "go":
            data = await state.get_data()
            text = data.get("text")
            target = data.get("target", "all")
            await state.clear()
            if not text:
                await cb.message.answer("متنی برای ارسال پیدا نشد.")
                return
            await cb.message.answer("⏳ در حال ارسال…")
            ok, fail = await do_broadcast(bot, text, target)
            await cb.message.answer(f"✅ ارسال شد: {ok}\n❌ ناموفق: {fail}")
        else:
            await state.clear()
            await cb.message.answer("انصراف شد.")

    elif action == "prompt":
        await state.set_state(Admin.prompt)
        current = esc(get_setting("system_prompt", DEFAULT_PROMPT))
        await cb.message.answer(
            f"پرامپت فعلی:\n\n{current}\n\nپرامپت جدید رو بفرست. برای برگشت به پیش‌فرض بنویس <code>reset</code>"
        )

    elif action == "api":
        await cb.message.answer(api_text(), reply_markup=api_kb())

    elif action == "apisel":
        if arg == "auto" or arg in _configured_names():
            set_setting("api_pref", arg)
            await cb.answer("ثبت شد ✅")
        else:
            await cb.answer("این API تنظیم نشده", show_alert=True)
        await refresh_api_screen(cb)

    elif action == "apistrict":
        new = "0" if get_setting("api_strict", "0") == "1" else "1"
        set_setting("api_strict", new)
        await cb.answer("ثبت شد ✅")
        await refresh_api_screen(cb)

    elif action == "model":
        await state.set_state(Admin.model)
        current = esc(get_setting("model", AI_MODEL))
        await cb.message.answer(
            "ترتیب مدل‌ها (از اولویت بالا به پایین):\n"
            f"<code>{current}</code>\n\n"
            "لیست جدید رو با کاما جدا کن و بفرست، مثلاً:\n"
            "<code>gpt-6-luna,grok-4.7</code>\n"
            "یا <code>default</code> برای برگشت به لیست پیش‌فرض"
        )

    elif action in ("payok", "payno"):
        await handle_payment_decision(cb, bot, action == "payok", int(arg))

    elif action == "features":
        await cb.message.answer(features_text(), reply_markup=features_kb())

    elif action == "feat":
        if arg in FEATURE_LABELS:
            new = "0" if feature_on(arg) else "1"
            set_setting(f"feat_{arg}", new)
            admin_log(f"{FEATURE_LABELS[arg]}: {'روشن ✅' if new == '1' else 'خاموش ⛔'}")
            await cb.answer("ثبت شد ✅")
        await refresh_features(cb)

    elif action == "power":
        new = "0" if bot_on() else "1"
        set_setting("bot_power", new)
        admin_log("ربات روشن شد 🟢" if new == "1" else "ربات خاموش شد 🔴")
        await cb.answer("ثبت شد ✅")
        await refresh_features(cb)

    elif action == "close":
        await cb.message.delete()


# ---------- پیام صوتی، ترجمه و معلم خصوصی ----------
GROQ_TRANSCRIBE_MODEL = os.getenv("GROQ_TRANSCRIBE_MODEL", "whisper-large-v3-turbo")
MAX_VOICE_SECONDS = 120
TRANSLATE_NAMES = {"fa": "فارسی", "en": "انگلیسی", "ar": "عربی", "tr": "ترکی", "ru": "روسی"}
TRANSLATE_EN = {"fa": "Persian", "en": "English", "ar": "Arabic", "tr": "Turkish", "ru": "Russian"}
TUTOR_SYSTEM = (
    "تو یه معلم خصوصی صبور و دقیق هستی درباره‌ی موضوع: {topic}. "
    "هر بار اگه شاگرد جواب داده، کوتاه بگو درست بود یا نه و دلیلش چی بود. "
    "بعد یه سؤال بعدی بپرس، کمی سخت‌تر از قبل. فارسی، کوتاه و دوستانه. "
    "اگه شاگرد گفت «تمام» یا «بس»، جمع‌بندی و نمره از ۱۰ بده."
)


class Tutor(StatesGroup):
    active = State()


def _is_reply_to_bot(message: Message, bot: Bot) -> bool:
    r = message.reply_to_message
    return bool(r and r.from_user and r.from_user.id == bot.id)


async def precheck(message: Message, bot: Bot, rate: bool = True) -> bool:
    """بن، کانال و (اختیاری) سقف پیام، قبل از هر کار که توکن یا هزینه داره."""
    user = message.from_user
    if user is None or user.is_bot:
        return False
    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        return False
    if not await is_channel_member(bot, user.id):
        await message.reply(JOIN_TEXT, reply_markup=join_kb())
        return False
    if rate and not is_admin(user.id) and rate_limited(user.id):
        await message.reply("یه کم آروم‌تر! حداکثر ۸ پیام در دقیقه 😤")
        return False
    return True


async def run_once(message: Message, bot: Bot, msgs: list, header: str = "") -> str | None:
    """یه جواب مدل بدون تاریخچه و بدون ابزار: یک توکن، نمایش زنده، و برگشت توکن اگه جواب نرسید."""
    user = message.from_user
    admin = is_admin(user.id)
    kind = None
    if not admin:
        kind = spend_credit(user.id)
        if kind is None:
            await message.reply(f"🎟 توکنت تموم شده. {reset_in_text(user.id)} دوباره {window_total(user.id)} توکن می‌گیری.")
            return None
    placeholder = await message.reply("✨ <i>دارم فکر می‌کنم…</i>")
    ui = ReplyUI(placeholder)
    ui.start_thinking()
    ctx = {"user_id": user.id, "chat_id": message.chat.id, "is_admin": admin, "bot": bot, "no_tools": True}
    typing_task = asyncio.create_task(keep_typing(bot, message.chat.id))
    try:
        answer = await run_agent(msgs, ctx, ui)
    except Exception:
        log.exception("run_once failed")
        typing_task.cancel()
        if kind:
            refund_credit(user.id, kind)
        await ui.stop_thinking()
        await safe_edit(placeholder, "⚠️ سرویس هوش مصنوعی جواب نداد. یه کم بعد دوباره امتحان کن.")
        return None
    typing_task.cancel()
    answer = (answer or "").strip()
    if not answer:
        if kind:
            refund_credit(user.id, kind)
        await ui.stop_thinking()
        await safe_edit(placeholder, "⚠️ جوابی نگرفتم. دوباره امتحان کن.")
        return None
    await ui.finish(f"{header}\n\n{answer}" if header else answer)
    return answer


async def transcribe_voice(bot: Bot, voice) -> str:
    """ویس تلگرام رو با Whisper روی Groq به متن تبدیل می‌کنه."""
    if not GROQ_API_KEYS:
        raise RuntimeError("groq is not configured")
    buf = io.BytesIO()
    await bot.download(voice, destination=buf)
    audio = buf.getvalue()
    last = ""
    for key in key_order({"name": "groq_stt", "keys": GROQ_API_KEYS}):
        r = await get_http().post(
            f"{GROQ_BASE_URL}/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            files={"file": ("voice.ogg", audio, "audio/ogg")},
            data={"model": GROQ_TRANSCRIBE_MODEL, "response_format": "json"},
            timeout=60,
        )
        if r.status_code in KEY_COOLDOWN_SECONDS:
            mark_key_bad(key, KEY_COOLDOWN_SECONDS[r.status_code])
        if r.status_code == 200:
            return (r.json().get("text") or "").strip()
        last = f"HTTP {r.status_code}: {r.text[:200]}"
    raise RuntimeError(last or "groq transcription failed")


@router.message(F.voice)
async def voice_chat(message: Message, bot: Bot):
    if message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP) and not _is_reply_to_bot(message, bot):
        return
    if not await precheck(message, bot, rate=False):  # سقف پیام تو handle_question حساب می‌شه
        return
    if (message.voice.duration or 0) > MAX_VOICE_SECONDS:
        await message.reply("ویست از ۲ دقیقه بلندتره. کوتاه‌ترش کن یا متنش رو بنویس.")
        return
    status = await message.reply("🎙 <i>دارم صدات رو می‌شنوم…</i>")
    try:
        text = await transcribe_voice(bot, message.voice)
    except Exception:
        log.exception("voice transcription failed")
        await safe_edit(status, "⚠️ نتونستم صدات رو به متن تبدیل کنم. دوباره بفرست یا متنش رو بنویس.")
        return
    if not text:
        await safe_edit(status, "🎙 توی ویس چیزی نشنیدم. دوباره بفرست.")
        return
    await safe_edit(status, f"🎙 <i>{esc(text)}</i>")
    await handle_question(message, bot, text)


def translate_target(args: str, text: str) -> str:
    """زبان مقصد: اگه کاربر گفته، همون؛ وگرنه متن فارسی→انگلیسی و بقیه→فارسی."""
    code = (args or "").strip().lower()
    if code in TRANSLATE_NAMES:
        return code
    return "en" if re.search(r"[\u0600-\u06FF]", text) else "fa"


@router.message(Command("translate"))
async def cmd_translate(message: Message, bot: Bot, command: CommandObject):
    if not await precheck(message, bot):
        return
    src = message.reply_to_message
    text = ((src.text or src.caption) if src else "") or ""
    text = text.strip()
    if not text:
        await message.reply("روی پیامی که می‌خوای ریپلای بزن و بنویس /translate\nزبان مقصد هم می‌تونی بدی: /translate en")
        return
    if len(text) > 2000:
        await message.reply("متن خیلی بلنده؛ تا ۲۰۰۰ کاراکتر ترجمه می‌کنم.")
        return
    code = translate_target(command.args, text)
    msgs = [
        {"role": "system", "content": "You are a precise translator. Reply with only the translation, no notes, no quotes."},
        {"role": "user", "content": f"Translate this into {TRANSLATE_EN[code]}:\n\n{text}"},
    ]
    await run_once(message, bot, msgs, header=f"🌐 ترجمه به {TRANSLATE_NAMES[code]}:")


@router.message(Command("quiz"))
async def cmd_quiz(message: Message, bot: Bot, command: CommandObject, state: FSMContext):
    if not await precheck(message, bot):
        return
    topic = (command.args or "").strip()
    if not topic:
        await message.reply("موضوع رو بنویس، مثلاً: /quiz تاریخ ایران\nبا /endquiz تمومش کن.")
        return
    if len(topic) > 100:
        await message.reply("موضوع رو کوتاه‌تر بنویس (تا ۱۰۰ کاراکتر).")
        return
    first = "سؤال اول رو بپرس."
    msgs = [{"role": "system", "content": TUTOR_SYSTEM.format(topic=topic)},
            {"role": "user", "content": first}]
    answer = await run_once(message, bot, msgs, header=f"🎓 معلم خصوصی · {topic}")
    if answer is None:
        return
    await state.set_state(Tutor.active)
    await state.update_data(topic=topic, history=[
        {"role": "user", "content": first},
        {"role": "assistant", "content": answer},
    ])


@router.message(Tutor.active, F.text)
async def tutor_answer(message: Message, bot: Bot, state: FSMContext):
    text = message.text.strip()
    if text.startswith("/"):
        return
    if not await precheck(message, bot):
        return
    data = await state.get_data()
    history = data.get("history", [])
    msgs = ([{"role": "system", "content": TUTOR_SYSTEM.format(topic=data.get("topic", ""))}]
            + history + [{"role": "user", "content": text}])
    answer = await run_once(message, bot, msgs, header="🎓 معلم")
    if answer is None:
        return
    history = (history + [{"role": "user", "content": text},
                          {"role": "assistant", "content": answer}])[-12:]
    await state.update_data(history=history)


@router.message(Command("endquiz"))
async def cmd_endquiz(message: Message, state: FSMContext):
    await state.clear()
    await message.reply("🎓 حالت معلم تموم شد. هر وقت خواستی /quiz بزن.")


# ---------- خرید اشتراک: رسید به سازنده، تأیید دستی ----------
class Buy(StatesGroup):
    receipt = State()


def plans_text(uid) -> str:
    rows = "\n".join(f"💠 <b>{p['title']}</b>: {p['price']:,} تومان ({p['days']} روز)" for p in PLANS.values())
    return card("⭐", "اشتراک nobody", (
        "با اشتراک:\n"
        f"🎟 هر {CREDIT_WINDOW_HOURS} ساعت <b>{cfg('sub_credits', SUB_CREDITS_PER_WINDOW)}</b> توکن (به‌جای {cfg('daily_credits', DAILY_CREDITS)})\n"
        f"🎨 <b>{cfg('sub_image_weekly', SUB_IMAGE_WEEKLY_LIMIT)}</b> عکس در هفته (به‌جای {cfg('image_weekly', IMAGE_WEEKLY_LIMIT)})\n\n"
        f"{rows}\n\n"
        f"{sub_line(uid)}"
    ))


def plans_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn(f"{p['title']} · {p['price']:,} تومان" + (" ⭐" if key == "quarter" else ""),
             f"plan:{key}", "success" if key == "quarter" else None)] for key, p in PLANS.items()
    ])


def sub_status_plain(uid) -> str:
    """وضعیت اشتراک بدون HTML، برای روی کارت."""
    if is_admin(uid):
        return "سازنده‌ای؛ همه‌چی برات بازه"
    until = sub_until_dt(uid)
    now = _utc_now()
    if until is None or until <= now:
        return "حساب رایگان؛ با پلن، توکن و عکس بیشتر داری"
    secs = int((until - now).total_seconds())
    return f"اشتراک فعاله؛ {max((secs + 86399) // 86400, 1)} روز دیگه مونده"


def plans_card_data(uid) -> dict:
    items = list(PLANS.values())[:2]
    base = items[0] if items else None
    cards = []
    for i, p in enumerate(items):
        saving = None
        if i > 0 and base:
            per_day = p["price"] / p["days"]
            base_day = base["price"] / base["days"]
            pct = round((1 - per_day / base_day) * 100)
            saving = pct if pct > 0 else None
        cards.append({"title": p["title"], "price": p["price"], "days": p["days"], "saving": saving})
    return {"cards": cards, "status": sub_status_plain(uid)}


def _draw_star(d, cx, cy, r, fill):
    import math
    pts = []
    for k in range(10):
        ang = -math.pi / 2 + k * math.pi / 5
        rad = r if k % 2 == 0 else r * 0.45
        pts.append((cx + math.cos(ang) * rad, cy + math.sin(ang) * rad))
    d.polygon(pts, fill=fill)


def subscription_card_file(data):
    """کارت صفحه‌ی اشتراک: پلن‌ها روی کارت‌های آماده‌ی پس‌زمینه. اگه نشد None."""
    if not SUB_BG.is_file():
        return None
    try:
        img = _bg_image(str(SUB_BG)).copy()
        if img.size != (1280, 640):
            img = img.resize((1280, 640), Image.LANCZOS)
        d = ImageDraw.Draw(img)
        white = (255, 255, 255, 255)
        lav = (196, 181, 253, 255)
        gold = (253, 224, 71, 255)
        soft = (230, 225, 245, 255)
        d.text((80, 40), "nobody", font=_font(44), fill=white)
        _draw_heading(d, (80, 104), "اشتراک", "Subscription", 36, lav)
        d.text((80, 150), _t(data["status"], data["status"]), font=_font(26), fill=soft)
        _draw_star(d, 1158, 101, 34, gold)

        slots = [(50, 626), (655, 1230)]
        last = len(data["cards"]) - 1
        for idx, (c, (x0, _x1)) in enumerate(zip(data["cards"], slots)):
            pad = 40
            accent = gold if (idx == last and last > 0) else lav
            _draw_heading(d, (x0 + pad, 220), c["title"], c["title"], 40, accent)
            d.text((x0 + pad, 272), _num(f"{c['price']:,}"), font=_font(66), fill=white)
            d.text((x0 + pad, 355), _t(f"تومان · {c['days']} روز", f"IRR · {c['days']} days"),
                   font=_font(28), fill=soft)
            if c["saving"]:
                d.text((x0 + pad, 393), _t(f"صرفه‌جویی {_num(c['saving'])}٪ نسبت به ماهانه",
                                           f"Save {c['saving']}% vs monthly"), font=_font(26), fill=accent)
            d.text((x0 + pad, 425), _t(f"{cfg('sub_credits', SUB_CREDITS_PER_WINDOW)} توکن · {cfg('sub_image_weekly', SUB_IMAGE_WEEKLY_LIMIT)} عکس هفتگی",
                                       f"{cfg('sub_credits', SUB_CREDITS_PER_WINDOW)} tokens · {cfg('sub_image_weekly', SUB_IMAGE_WEEKLY_LIMIT)} images/week"),
                   font=_font(24), fill=soft)
        d.text((80, 563), _t("یکی از پلن‌ها رو بزن، بعد از واریز رسید رو بفرست",
                             "Pick a plan, then send the receipt after payment"), font=_font(26), fill=soft)
        return _card_bytes(img, "subscription.png")
    except Exception:
        log.exception("subscription card failed")
        return None


async def send_plans(target: Message, uid: int):
    card = await asyncio.to_thread(subscription_card_file, plans_card_data(uid))
    if card is not None:
        await target.answer_photo(card, caption=plans_text(uid), reply_markup=plans_kb())
    else:
        await target.answer(plans_text(uid), reply_markup=plans_kb())


@router.message(Command("buy"))
async def cmd_buy(message: Message):
    user = message.from_user
    if user is None or user.is_bot:
        return
    if message.chat.type != "private":
        await message.reply("اشتراک رو توی پیوی بگیر 🙂")
        return
    upsert_user(user)
    if is_admin(user.id):
        await message.answer(card("👑", "اشتراک", "تو سازنده‌ای و همه‌چی برات بازه ♾"))
        return
    await send_plans(message, user.id)


async def start_purchase(target: Message, user, state: FSMContext, key: str):
    plan = PLANS.get(key)
    if plan is None:
        await target.answer("این پلن پیدا نشد. دوباره /buy بزن.")
        return
    if not CARD_NUMBER:
        log.warning("CARD_NUMBER is not set; purchase blocked")
        await target.answer(card("⚠️", "خرید", "پرداخت الان فعال نیست. بعداً دوباره امتحان کن."))
        return
    upsert_user(user)
    await state.set_state(Buy.receipt)
    await state.update_data(plan=key)
    owner = f"\nبه نام: {esc(CARD_OWNER)}" if CARD_OWNER else ""
    await target.answer(card("💳", f"پرداخت پلن {plan['title']}", (
        f"مبلغ: <b>{plan['price']:,}</b> تومان\n"
        f"شماره کارت: <code>{esc(CARD_NUMBER)}</code>{owner}\n\n"
        "بعد از واریز، <b>عکس رسید</b> یا <b>شماره پیگیری</b> رو همین‌جا بفرست.\n"
        "برای لغو: /cancel"
    )))


@router.message(Command("cancel"), Buy.receipt)
async def cancel_buy(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("لغو شد ✅")


@router.message(Buy.receipt)
async def receive_receipt(message: Message, state: FSMContext, bot: Bot):
    user = message.from_user
    data = await state.get_data()
    key = data.get("plan")
    plan = PLANS.get(key)
    if plan is None:
        await state.clear()
        await message.answer("یه مشکلی پیش اومد. دوباره /buy رو بزن.")
        return
    if not (message.photo or message.document or (message.text or "").strip()):
        await message.answer("رسید رو به‌صورت عکس یا متن (شماره پیگیری) بفرست.")
        return
    pid = db_run(
        "INSERT INTO payments (user_id, plan, amount, status, created_at) VALUES (?,?,?,?,?)",
        (user.id, key, plan["price"], "pending", _utc_now().strftime(_WINDOW_FMT)),
        None,
    )
    try:
        await message.forward(ADMIN_ID)
    except Exception:
        log.exception("forwarding receipt to admin failed")
    uname = f"\n@{esc(user.username)}" if user.username else ""
    await bot.send_message(
        ADMIN_ID,
        f"💳 <b>رسید جدید #{pid}</b>\n"
        f"👤 {esc(user.full_name)} (<code>{user.id}</code>){uname}\n"
        f"پلن: {plan['title']} — {plan['price']:,} تومان",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
            btn("✅ تأیید", f"payok:{pid}", "success"),
            btn("❌ رد", f"payno:{pid}", "danger"),
        ]]),
    )
    await state.clear()
    await message.answer(card("🧾", "رسید ثبت شد", (
        "رسیدت برای سازنده فرستاده شد. بعد از تأیید، اشتراکت فعال می‌شه و خبرش بهت می‌رسه.\n"
        "اگه چند ساعت گذشت و خبری نشد، همین‌جا پیام بده."
    )))


async def handle_payment_decision(cb: CallbackQuery, bot: Bot, approve: bool, pid: int):
    row = db_run("SELECT user_id, plan FROM payments WHERE id=?", (pid,), "one")
    if row is None:
        await cb.message.answer(f"رسید #{pid} پیدا نشد.")
        return
    now_s = _utc_now().strftime(_WINDOW_FMT)
    new_status = "approved" if approve else "rejected"
    # اول وضعیت رو قفل می‌کنیم تا دو بار کلیک، دو بار اشتراک نده
    if not db_exec("UPDATE payments SET status=?, decided_at=? WHERE id=? AND status='pending'",
                   (new_status, now_s, pid)):
        await cb.message.answer(f"رسید #{pid} قبلاً تصمیم گرفته شده.")
        return
    plan = PLANS.get(row["plan"], {"title": row["plan"], "days": 30})
    if approve:
        until = activate_subscription(row["user_id"], plan["days"])
        status = f"✅ تأیید شد؛ اشتراک تا {until.astimezone(TEHRAN):%Y-%m-%d %H:%M}"
        user_text = card("🎉", "اشتراکت فعال شد", (
            f"پلن {plan['title']} فعاله. هر {CREDIT_WINDOW_HOURS} ساعت <b>{cfg('sub_credits', SUB_CREDITS_PER_WINDOW)}</b> توکن "
            f"و <b>{cfg('sub_image_weekly', SUB_IMAGE_WEEKLY_LIMIT)}</b> عکس در هفته داری.\nممنون که حمایت می‌کنی 💜"
        ))
    else:
        status = "❌ رد شد"
        user_text = card("❌", "رسیدت تأیید نشد", (
            "اگه فکر می‌کنی اشتباهه، رسید واضح‌تر بفرست. برای شروع دوباره /buy بزن."
        ))
    try:
        await bot.send_message(row["user_id"], user_text)
    except Exception:
        log.exception("notifying user about payment decision failed")
    try:
        await cb.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass
    await cb.message.answer(f"رسید #{pid}: {status}")


# ---------- ابزارهای هوش مصنوعی: بازنویسی، رفع خطای کد، فلش‌کارت، جواب صوتی ----------
def _cmd_arg(message: Message) -> str:
    """متن بعد از دستور، یا متن پیامی که بهش ریپلای شده."""
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip():
        return parts[1].strip()
    if message.reply_to_message:
        return (message.reply_to_message.text or message.reply_to_message.caption or "").strip()
    return ""


async def ai_once(message: Message, bot: Bot, system: str, user_text: str) -> str | None:
    """یه درخواست تک‌مرحله‌ای به هوش مصنوعی. توکن می‌گیره و اگه جوابی نیومد برمی‌گردونه."""
    user = message.from_user
    kind = None
    if not is_admin(user.id):
        kind = spend_credit(user.id)
        if kind is None:
            await message.answer(f"🪫 توکنت تموم شده. {reset_in_text(user.id)} دوباره {window_total(user.id)} توکن می‌گیری.")
            return None
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user_text}]
    ctx = {"user_id": user.id, "chat_id": message.chat.id, "is_admin": is_admin(user.id), "bot": bot}
    answer = ""
    try:
        answer = (await asyncio.wait_for(run_agent(msgs, ctx, NullUI()), timeout=90) or "").strip()
    except Exception:
        log.exception("ai_once failed")
    if not answer:
        if kind:
            refund_credit(user.id, kind)
        await message.answer("⚠️ جوابی نگرفتم. یه کم بعد دوباره امتحان کن.")
        return None
    db_run("UPDATE users SET msg_count = msg_count + 1 WHERE id=?", (user.id,))
    return answer


STYLE_HINTS = {
    "رسمی": "رسمی و محترمانه",
    "خودمونی": "خودمونی و صمیمی",
    "کوتاه": "کوتاه‌تر و مختصرتر",
}


@router.message(Command("rewrite"))
async def cmd_rewrite(message: Message, bot: Bot):
    """/rewrite [رسمی|خودمونی|کوتاه] متن  ← یا روی یه پیام ریپلای کن. بدون سبک: غلط‌ها اصلاح میشن."""
    raw = _cmd_arg(message)
    if not raw:
        await message.answer("متنی بده یا روی یه پیام ریپلای کن. مثلاً: /rewrite رسمی متن")
        return
    style = None
    first, _, rest = raw.partition(" ")
    if first in STYLE_HINTS and rest.strip():
        style, raw = STYLE_HINTS[first], rest.strip()
    instruction = (f"متن رو به سبک {style} بازنویسی کن." if style
                   else "غلط‌های املایی و نگارشی متن رو اصلاح کن و معنی رو عوض نکن.")
    system = ("تو ویرایشگر متن هستی. زبان متن رو نگه دار (فارسی بمونه فارسی). "
              + instruction + " فقط خود متن نهایی رو بده، بدون توضیح اضافه.")
    answer = await ai_once(message, bot, system, raw)
    if answer:
        await message.answer(esc(answer[:3800]))


@router.message(Command("fixcode"))
async def cmd_fixcode(message: Message, bot: Bot):
    """/fixcode کد یا خطا  ← یا روی پیام کد ریپلای کن. علت خطا و نسخه‌ی اصلاح‌شده رو می‌ده."""
    raw = _cmd_arg(message)
    if not raw:
        await message.answer("کد یا متن خطا رو بفرست (یا روی پیامش ریپلای کن): /fixcode ...")
        return
    system = ("تو دستیار برنامه‌نویسی هستی. کد یا خطای داده‌شده رو بررسی کن و فارسی جواب بده:\n"
              "1) علت خطا رو کوتاه توضیح بده\n"
              "2) نسخه‌ی اصلاح‌شده‌ی کد رو داخل بلوک ``` بنویس\n"
              "3) یه جمله بگو چطور از تکرارش جلوگیری کنه.")
    answer = await ai_once(message, bot, system, raw)
    if answer:
        body = esc(answer[:3600])
        body = re.sub(r"```[\w+-]*\n?(.*?)```", r"<pre>\1</pre>", body, flags=re.S)
        await message.answer(body)


@router.message(Command("flash"))
async def cmd_flash(message: Message, bot: Bot):
    """/flash  ← متن یا فایلی که اخیراً فرستادی رو به فلش‌کارت و خلاصه تبدیل می‌کنه. کارت‌ها با اسپویلر، جواب‌ها پنهان."""
    raw = _cmd_arg(message)
    if not raw:
        doc = active_doc(message.from_user.id)
        raw = doc[1] if doc else ""
    if not raw:
        await message.answer("اول یه متن یا فایل بفرست، بعد /flash بزن (یا روی متن ریپلای کن).")
        return
    system = ("از متن داده‌شده فارسی کار کن:\n"
              "- اول یه خط با شروع «خلاصه:» و حداکثر ۳ جمله‌ی خلاصه\n"
              "- بعد حداکثر ۱۰ فلش‌کارت، هر کدوم یه خط به شکل: سؤال | جواب\n"
              "فقط همین قالب رو بده.")
    answer = await ai_once(message, bot, system, raw[:12000])
    if not answer:
        return
    summary, cards = "", []
    for line in answer.splitlines():
        line = line.strip().lstrip("-•*0123456789.) ").strip()
        if line.startswith("خلاصه:"):
            summary = line[len("خلاصه:"):].strip()
        elif "|" in line:
            q, _, a = line.partition("|")
            if q.strip() and a.strip():
                cards.append(f"🃏 <b>{esc(q.strip())}</b>\n<tg-spoiler>{esc(a.strip())}</tg-spoiler>")
    out = []
    if summary:
        out.append(f"📝 <b>خلاصه</b>\n{esc(summary)}")
    out += cards[:10] or ["⚠️ فلش‌کارتی ساخته نشد."]
    await message.answer("\n\n".join(out)[:3900])


def _tts_bytes(text: str) -> bytes:
    from gtts import gTTS  # کتابخونه‌ی اختیاری؛ اگه نصب نباشه فقط جواب صوتی غیرفعال می‌شه
    buf = io.BytesIO()
    gTTS(text=text[:800], lang="fa").write_to_fp(buf)
    return buf.getvalue()


async def send_voice_reply(message: Message, text: str):
    try:
        data = await asyncio.to_thread(_tts_bytes, text)
        await message.answer_voice(BufferedInputFile(data, filename="reply.mp3"))
    except Exception:
        log.warning("voice reply failed", exc_info=True)


@router.message(Command("voicereply"))
async def cmd_voicereply(message: Message):
    """/voicereply  ← روشن/خاموش کردن جواب صوتی برای جواب‌های کوتاه گفتگو."""
    key = f"voice_reply_{message.from_user.id}"
    now_on = get_setting(key, "0") != "1"
    set_setting(key, "1" if now_on else "0")
    await message.answer("🔊 جواب صوتی روشن شد. جواب‌های کوتاه برات ویس هم می‌فرستم." if now_on
                         else "🔇 جواب صوتی خاموش شد.")


# ---------- بازی تاس دونفره ----------
DICE_GAMES: dict[str, dict] = {}  # gid -> وضعیت بازی (توی حافظه؛ با ری‌استارت پاک می‌شه)
DICE_TTL = 1800  # ثانیه


def _dice_text(g) -> str:
    lines = ["🎲 <b>بازی تاس دونفره</b>", ""]
    colors = ["🟣", "🟢"]
    for i, p in enumerate(g["players"]):
        roll = g["rolls"].get(p["id"])
        mark = f" → <b>{roll}</b>" if roll else ""
        lines.append(f"{colors[i]} {esc(p['name'])}{mark}")
    if len(g["players"]) < 2:
        lines.append("\nمنتظر نفر دوم… روی «🙋 بپیوند» بزن")
    elif g.get("result"):
        lines.append("\n" + g["result"])
    else:
        cur = g["players"][g["turn"]]
        lines.append(f"\nنوبت {esc(cur['name'])} 👇")
    return "\n".join(lines)


def _dice_kb(gid: str, g):
    if g.get("done"):
        return InlineKeyboardMarkup(inline_keyboard=[[btn("🔁 بازی تازه", "dice:new", "success")]])
    if len(g["players"]) < 2:
        return InlineKeyboardMarkup(inline_keyboard=[[btn("🙋 بپیوند", f"dice:join:{gid}", "success")]])
    return InlineKeyboardMarkup(inline_keyboard=[[btn("🎲 بنداز", f"dice:roll:{gid}", "success")]])


@router.message(Command("dice"))
async def cmd_dice(message: Message):
    if not feature_on("dice"):
        await message.answer(FEATURE_OFF_TEXT)
        return
    now = time.monotonic()
    for old_gid in [k for k, v in DICE_GAMES.items() if now - v["at"] > DICE_TTL]:
        DICE_GAMES.pop(old_gid, None)
    gid = uuid.uuid4().hex[:8]
    me = message.from_user
    g = {"chat": message.chat.id, "players": [{"id": me.id, "name": me.first_name or "بازیکن"}],
         "turn": 0, "rolls": {}, "result": None, "done": False, "at": now}
    DICE_GAMES[gid] = g
    await message.answer(_dice_text(g), reply_markup=_dice_kb(gid, g))


async def dice_callback(cb: CallbackQuery, bot: Bot, op: str, gid: str):
    if op == "new":
        await cb.answer("برای بازی تازه /dice بزن 🎲", show_alert=True)
        return
    g = DICE_GAMES.get(gid)
    if g is None or time.monotonic() - g["at"] > DICE_TTL:
        await cb.answer("این بازی تموم شده. /dice رو دوباره بزن.", show_alert=True)
        return
    uid = cb.from_user.id
    if op == "join":
        if any(p["id"] == uid for p in g["players"]):
            await cb.answer("تو توی بازی هستی 🙂")
            return
        if len(g["players"]) >= 2:
            await cb.answer("بازی پره.")
            return
        g["players"].append({"id": uid, "name": cb.from_user.first_name or "بازیکن"})
        g["at"] = time.monotonic()
        await cb.answer("پیوستی! 🎉")
        await safe_edit(cb.message, _dice_text(g), _dice_kb(gid, g))
        return
    if op == "roll":
        if len(g["players"]) < 2:
            await cb.answer("هنوز نفر دوم نیومده.")
            return
        if uid != g["players"][g["turn"]]["id"]:
            await cb.answer("نوبت اون یکی‌ه 🙂")
            return
        if uid in g["rolls"]:
            await cb.answer()
            return
        await cb.answer()
        g["result"] = None
        dice = await bot.send_dice(g["chat"], emoji="🎲")
        g["rolls"][uid] = dice.dice.value
        g["at"] = time.monotonic()
        if len(g["rolls"]) == 1:
            g["turn"] = 1 - g["turn"]
        else:
            a, b = g["players"]
            ra, rb = g["rolls"][a["id"]], g["rolls"][b["id"]]
            if ra == rb:
                g["result"] = f"🤝 مساوی شد ({ra} و {rb})! دوباره بندازین."
                g["rolls"] = {}
                g["turn"] = 0
            else:
                win = a if ra > rb else b
                g["result"] = f"🏆 برنده: <b>{esc(win['name'])}</b> ({max(ra, rb)} در برابر {min(ra, rb)})"
                g["done"] = True
        await safe_edit(cb.message, _dice_text(g), _dice_kb(gid, g))


# ---------- چت با ایجنت (پیوی و گروه) ----------
@router.message(F.text)
async def chat(message: Message, bot: Bot):
    user = message.from_user
    if user is None or user.is_bot:
        return
    text = message.text.strip()
    if text.startswith("/"):
        return
    text = await group_filter(message, bot, text)
    if text is None:
        return
    await handle_question(message, bot, text)


# ---------- بهتر کردن کیفیت عکس ----------
ENHANCE_TOKEN_COST = int(os.getenv("ENHANCE_TOKEN_COST", "2"))
MAX_ENHANCE_SIDE = 3000


def enhance_image_bytes(data: bytes) -> bytes:
    """کیفیت عکس رو با پردازش عادی بالا می‌بره: نویز کم، کنتراست و رنگ بهتر، دو برابر بزرگ‌تر، و شارپ."""
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    w, h = img.size
    if max(w, h) > MAX_ENHANCE_SIDE:
        ratio = MAX_ENHANCE_SIDE / max(w, h)
        img = img.resize((round(w * ratio), round(h * ratio)), Image.LANCZOS)
        w, h = img.size
    if max(w, h) <= 1500:
        img = img.resize((w * 2, h * 2), Image.LANCZOS)
    img = img.filter(ImageFilter.MedianFilter(3))
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = img.filter(ImageFilter.UnsharpMask(radius=2, percent=110, threshold=3))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=95, optimize=True)
    return out.getvalue()


@router.message(Command("enhance"))
async def cmd_enhance(message: Message, bot: Bot):
    src = message if message.photo else message.reply_to_message
    if src is None or not src.photo:
        await message.reply("عکس رو بفرست و توی کپشنش /enhance بنویس، یا روی یه عکس ریپلای بزن و /enhance بنویس.")
        return
    if not await precheck(message, bot):
        return
    photo = src.photo[-1]
    if (photo.file_size or 0) > MAX_IMAGE_BYTES:
        await message.reply("عکس بزرگ‌تر از ۵ مگابایته. یه نسخه‌ی کوچک‌تر بفرست.")
        return
    admin = is_admin(message.from_user.id)
    spent = None
    if not admin:
        spent = spend_credits(message.from_user.id, ENHANCE_TOKEN_COST)
        if spent is None:
            await message.reply(f"🎟 بهتر کردن عکس {ENHANCE_TOKEN_COST} توکن می‌خواد و الان توکن کافی نداری.")
            return
    status = await message.reply("✨ <i>دارم کیفیت عکسو بالا می‌برم…</i>")
    try:
        buf = io.BytesIO()
        await bot.download(photo, destination=buf)
        out = await asyncio.to_thread(enhance_image_bytes, buf.getvalue())
    except Exception:
        log.exception("enhance failed")
        if spent is not None:
            refund_credits(message.from_user.id, spent)
        await safe_edit(status, "⚠️ نتونستم این عکس رو پردازش کنم و توکنت برگشت. یه عکس دیگه امتحان کن.")
        return
    await message.answer_photo(BufferedInputFile(out, filename="enhanced.jpg"),
                               caption="✨ کیفیت عکس بالاتر رفت")
    await message.answer_document(BufferedInputFile(out, filename="enhanced.jpg"),
                                  caption="📎 نسخه‌ی کامل بدون فشرده‌سازی تلگرام")
    try:
        await status.delete()
    except Exception:
        pass


# ---------- نرخ ارز و طلا ----------
def prices_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🔄 بروزرسانی", "prices", "primary")],
        [btn("🔙 بازگشت", "home")],
    ])


async def prices_text() -> str:
    rates = await fetch_market_rates()
    if not rates:
        return card("💱", "نرخ ارز و طلا", "الان نتونستم نرخ‌ها رو بگیرم. یه کم بعد دوباره بزن 🙏")
    body = "\n".join(f"{label}  <b>{fa_num(value)}</b> تومان" for label, value in price_rows(rates))
    stamp = datetime.now(TEHRAN).strftime("%H:%M")
    return card("💱", "نرخ ارز و طلا", body, footer=f"ساعت {stamp} · قیمت طلا تخمینیه")


@router.message(Command("prices"))
async def cmd_prices(message: Message):
    upsert_user(message.from_user)
    await message.answer(await prices_text(), reply_markup=prices_kb())


# ---------- عکس به PDF ----------
class PdfMode(StatesGroup):
    collecting = State()


PDF_MAX_PAGES = 10
PDF_START_TEXT = card("🖼", "عکس به PDF", (
    f"عکس‌هات رو یکی‌یکی بفرست (حداکثر {PDF_MAX_PAGES} تا).\n"
    "وقتی تموم شد <b>/done</b> بزن تا PDF بسازم، یا <b>/cancel</b> برای لغو."
), footer="هر عکس یه صفحه‌ی PDF می‌شه، به ترتیب ارسال.")


async def start_pdf(message: Message, state: FSMContext):
    await state.set_state(PdfMode.collecting)
    await state.update_data(files=[])
    await message.answer(PDF_START_TEXT)


@router.message(Command("pdf"))
async def cmd_pdf(message: Message, state: FSMContext):
    upsert_user(message.from_user)
    if message.chat.type != ChatType.PRIVATE:
        await message.reply("عکس به PDF رو توی پیوی بگیر 🙂")
        return
    await start_pdf(message, state)


@router.message(PdfMode.collecting, F.photo, F.chat.type == ChatType.PRIVATE)
async def pdf_collect(message: Message, state: FSMContext):
    files = (await state.get_data()).get("files", [])
    if len(files) >= PDF_MAX_PAGES:
        await message.reply(f"به سقف {PDF_MAX_PAGES} عکس رسیدی. <b>/done</b> بزن.")
        return
    files.append(message.photo[-1].file_id)
    await state.update_data(files=files)
    left = PDF_MAX_PAGES - len(files)
    await message.reply(f"✅ {len(files)} عکس ثبت شد · {left} تای دیگه ممکنه · <b>/done</b> برای ساخت")


@router.message(PdfMode.collecting, Command("cancel"))
async def pdf_cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.reply("لغو شد 👌")


async def build_pdf(bot: Bot, file_ids: list) -> bytes:
    images = []
    for fid in file_ids:
        buf = io.BytesIO()
        await bot.download(fid, destination=buf)
        images.append(ImageOps.exif_transpose(Image.open(io.BytesIO(buf.getvalue()))).convert("RGB"))

    def _render():
        out = io.BytesIO()
        images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=150.0)
        return out.getvalue()

    return await asyncio.to_thread(_render)


@router.message(PdfMode.collecting, Command("done"))
async def pdf_done(message: Message, state: FSMContext, bot: Bot):
    files = (await state.get_data()).get("files", [])
    if not files:
        await message.reply("هنوز عکسی نفرستادی. یه عکس بفرست و بعد <b>/done</b> بزن.")
        return
    await state.clear()
    status = await message.reply("📄 دارم PDF رو می‌سازم…")
    try:
        data = await build_pdf(bot, files)
    except Exception:
        log.exception("pdf build failed")
        await safe_edit(status, "⚠️ نشد PDF بسازم. یه بار دیگه امتحان کن.")
        return
    await message.answer_document(
        BufferedInputFile(data, filename="nobody.pdf"),
        caption=f"📄 {len(files)} صفحه، آماده‌ست.",
    )
    try:
        await status.delete()
    except Exception:
        pass


@router.message(F.photo)
async def photo_chat(message: Message, bot: Bot):
    user = message.from_user
    if user is None or user.is_bot:
        return
    caption = (message.caption or "").strip()
    text = await group_filter(message, bot, caption, default=DEFAULT_IMAGE_QUESTION)
    if text is None:
        return
    await handle_question(message, bot, text, photo=message.photo[-1])


DEFAULT_IMAGE_QUESTION = "این عکس رو توضیح بده و اگه متنی توشه بخونش."

# ---------- خلاصه‌ی فایل (PDF و فایل متنی) ----------
DOC_MAX_BYTES = 10 * 1024 * 1024
DOC_MAX_CHARS = 30000          # حدود ۸–۱۰ هزار توکن؛ بیشتر از این بریده می‌شه
DOC_TTL_MINUTES = 30           # بعد از این مدت، سؤال‌های بعدی دیگه فایل رو نمی‌بینن
DOC_MAX_PDF_PAGES = 200
DOC_TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".log", ".xml", ".yaml", ".yml",
    ".ini", ".cfg", ".sql", ".html", ".htm", ".py", ".js", ".ts", ".java",
    ".c", ".cpp", ".h", ".go", ".rs", ".php", ".sh", ".rb", ".kt", ".swift",
}
DEFAULT_DOC_QUESTION = "این فایل رو خلاصه کن و نکته‌های مهمش رو بگو."
NO_PDF_TEXT = "🔍 توی این PDF متنی پیدا نکردم. احتمالاً اسکنیه؛ اگه متنش قابل انتخابه، دوباره بفرست."
UNSUPPORTED_DOC = "این نوع فایل رو نمی‌خونم. PDF یا فایل متنی (txt، md، csv، json، کد) بفرست."


def extract_document_text(data: bytes, ext: str):
    """متن فایل رو درمیاره. برمی‌گردونه (متن، پیام خطا). متن می‌تونه خالی باشه."""
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return None, "پشتیبانی از PDF روی سرور فعال نیست (کتابخونه‌ی pypdf نصب نیست)."
        try:
            reader = PdfReader(io.BytesIO(data))
            if reader.is_encrypted:
                try:
                    reader.decrypt("")
                except Exception:
                    return None, "این PDF رمز داره و نمی‌تونم بازش کنم."
            parts = [page.extract_text() or "" for page in reader.pages[:DOC_MAX_PDF_PAGES]]
            text = "\n".join(parts)
        except Exception:
            log.exception("pdf parse failed")
            return None, "این PDF خونده نشد. شاید خرابه."
    elif ext in DOC_TEXT_EXTS:
        text = data.decode("utf-8", errors="replace")
    else:
        return None, UNSUPPORTED_DOC
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, ""


def save_doc(uid: int, name: str, content: str):
    db_run("INSERT OR REPLACE INTO docs (user_id, name, content, created_at) VALUES (?,?,?,?)",
           (uid, name, content, _utc_now().strftime(_WINDOW_FMT)))


def active_doc(uid: int):
    """آخرین فایل کاربر، اگه هنوز توی بازه‌ی DOC_TTL_MINUTES باشه. (نام، متن) یا None."""
    row = db_run("SELECT name, content, created_at FROM docs WHERE user_id=?", (uid,), "one")
    if not row:
        return None
    try:
        created = datetime.strptime(row["created_at"], _WINDOW_FMT).replace(tzinfo=timezone.utc)
    except Exception:
        return None
    if _utc_now() - created > timedelta(minutes=DOC_TTL_MINUTES):
        return None
    return row["name"], row["content"]


@router.message(F.document)
async def document_chat(message: Message, bot: Bot):
    user = message.from_user
    if user is None or user.is_bot:
        return
    caption = (message.caption or "").strip()
    question = await group_filter(message, bot, caption, default=DEFAULT_DOC_QUESTION)
    if question is None:
        return

    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        log_banned_attempt(user)
        return
    if not await is_channel_member(bot, user.id):
        await message.reply(JOIN_TEXT, reply_markup=join_kb())
        return

    doc = message.document
    if (doc.file_size or 0) > DOC_MAX_BYTES:
        await message.reply("این فایل خیلی بزرگه. حداکثر ۱۰ مگابایت.")
        return
    name = doc.file_name or "فایل"
    ext = Path(name).suffix.lower()
    if ext != ".pdf" and ext not in DOC_TEXT_EXTS:
        await message.reply(UNSUPPORTED_DOC)
        return

    try:
        buf = io.BytesIO()
        await bot.download(doc, destination=buf)
    except Exception:
        log.exception("doc download failed")
        await message.reply("⚠️ فایل رو نتونستم بگیرم. دوباره بفرست.")
        return

    text, err = await asyncio.to_thread(extract_document_text, buf.getvalue(), ext)
    if err:
        await message.reply(f"⚠️ {esc(err)}")
        return
    if not text:
        await message.reply(NO_PDF_TEXT if ext == ".pdf" else "این فایل خالیه 🤷")
        return

    if len(text) > DOC_MAX_CHARS:
        text = text[:DOC_MAX_CHARS] + "\n\n[ادامه‌ی فایل به خاطر طولش بریده شد]"
    save_doc(user.id, name, text)
    await handle_question(message, bot, question, doc=(name, text))

MAX_IMAGE_BYTES = 5 * 1024 * 1024
NO_VISION_TEXT = "⚠️ هیچ‌کدوم از مدل‌های فعلی عکس رو نفهمیدن. VISION_MODEL رو تنظیم کن یا یه مدل دیگه بذار."
INLINE_TIMEOUT = 9  # تلگرام برای جواب حالت اینلاین وقت کمی می‌ده


async def group_filter(message: Message, bot: Bot, text: str, default=None):
    """توی گروه فقط وقتی جواب می‌دیم که منشن یا ریپلای به ربات باشه. متن تمیز شده رو برمی‌گردونه."""
    if message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP):
        mention = f"@{BOT_USERNAME}".lower()
        reply_to = message.reply_to_message
        replied = bool(reply_to and reply_to.from_user and reply_to.from_user.id == bot.id)
        if mention not in text.lower() and not replied:
            return None
        text = re.sub(re.escape(f"@{BOT_USERNAME}"), "", text, flags=re.IGNORECASE).strip()
    if not text:
        if default is not None:
            return default
        await message.reply("بگو چی می‌خوای 😒")
        return None
    return text


async def download_image(bot: Bot, photo) -> str:
    """عکس رو از تلگرام می‌گیره و به صورت data URL برمی‌گردونه."""
    buf = io.BytesIO()
    await bot.download(photo, destination=buf)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


async def handle_question(message: Message, bot: Bot, text: str, photo=None, doc=None):
    """منطق مشترک پیام‌های متنی و عکس: بن، کانال، ریت‌لیمیت، ماشین‌حساب، توکن و جواب مدل."""
    user = message.from_user
    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        log_banned_attempt(user)
        return

    if not await is_channel_member(bot, user.id):
        await message.reply(JOIN_TEXT, reply_markup=join_kb())
        return

    if not is_admin(user.id) and rate_limited(user.id):
        await message.reply("یه کم آروم‌تر! حداکثر ۸ پیام در دقیقه 😤")
        return

    is_group = message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)

    # عبارت ریاضی ساده رو بدون مدل و بدون توکن حساب می‌کنیم (فوری)
    if photo is None:
        math = quick_math(text)
        if math is not None:
            result, ok = math
            if ok:
                await message.reply(f"🧮 <code>{esc(text)}</code> = <b>{esc(result)}</b>")
            else:
                await message.reply(f"⚠️ {esc(result)}")
            return

    if photo is not None and (photo.file_size or 0) > MAX_IMAGE_BYTES:
        await message.reply("این عکس خیلی بزرگه. یه نسخه‌ی کوچک‌تر بفرست (حداکثر ۵ مگابایت).")
        return

    # فایل تازه‌ی این پیام، یا فایل آپلودشده‌ی قبلی (تا ۳۰ دقیقه) برای سؤال‌های بعدی
    upload = doc is not None
    if doc is None and photo is None:
        doc = active_doc(user.id)

    # هر پیام AI یک توکن می‌خواد؛ سازنده نامحدوده
    kind = None
    if not is_admin(user.id):
        kind = spend_credit(user.id)
        if kind is None:
            await message.reply(
                f"🪫 توکنت تموم شد. {reset_in_text(user.id)} دوباره {window_total(user.id)} توکن می‌گیری.\n"
                "با /tokens می‌تونی وضعیتت رو ببینی."
            )
            return

    key = chat_key(message.chat.id)
    speaker = f"{user.first_name}: " if is_group else ""
    history_text = speaker + ("[عکس] " if photo is not None else "") + (f"[فایل: {doc[0]}] " if upload else "") + text

    user_content = history_text
    if doc is not None and photo is None:
        user_content = f"متن فایل «{doc[0]}»:\n<<<\n{doc[1]}\n>>>\n\n{history_text}"
    if photo is not None:
        try:
            image_url = await download_image(bot, photo)
        except Exception:
            log.exception("photo download failed")
            if kind:
                refund_credit(user.id, kind)
            await message.reply("⚠️ عکس رو نتونستم بگیرم. دوباره بفرست.")
            return
        user_content = [
            {"type": "text", "text": history_text},
            {"type": "image_url", "image_url": {"url": image_url}},
        ]

    msgs = [{"role": "system", "content": system_prompt_for(user.id)}]
    msgs += get_history(key)
    msgs.append({"role": "user", "content": user_content})

    placeholder = await message.reply("✨ <i>دارم فکر می‌کنم…</i>")
    ui = ReplyUI(placeholder)
    ui.start_thinking()
    ctx = {
        "user_id": user.id,
        "chat_id": message.chat.id,
        "is_admin": is_admin(user.id),
        "bot": bot,
    }
    typing = asyncio.create_task(keep_typing(bot, message.chat.id))
    try:
        answer = await run_agent(msgs, ctx, ui)
    except Exception:
        typing.cancel()
        log.exception("agent failed")
        if kind:
            refund_credit(user.id, kind)
        err = NO_VISION_TEXT if photo is not None else "⚠️ سرویس هوش مصنوعی جواب نداد. یه کم بعد دوباره امتحان کن."
        await ui.stop_thinking()
        await safe_edit(placeholder, err)
        return

    typing.cancel()
    answer = (answer or "").strip()
    if not answer:
        if kind:
            refund_credit(user.id, kind)
        await ui.stop_thinking()
        await safe_edit(placeholder, "⚠️ جوابی نگرفتم. دوباره بپرس.")
        return

    add_history(key, "user", history_text)
    add_history(key, "assistant", answer)
    db_run("UPDATE users SET msg_count = msg_count + 1 WHERE id=?", (user.id,))
    fid = add_feedback(user.id, key, history_text, answer)
    shown_answer = answer
    if is_admin(user.id):
        used = used_model_var.get()
        if used:
            shown_answer = f"{answer}\n\n🤖 {used}"
    await ui.finish(shown_answer, feedback_kb(fid))
    if answer and len(answer) <= 900 and get_setting(f"voice_reply_{user.id}", "0") == "1":
        asyncio.create_task(send_voice_reply(message, answer))
    if ctx.get("weather"):
        await send_weather_card(message, ctx["weather"])


class NullUI:
    """برای جواب‌های بی‌صدا (حالت اینلاین): متن رو جایی نشون نمی‌ده."""
    shown = False

    async def text(self, piece):
        pass

    async def status(self, s):
        pass


def _article(title: str, description: str, text: str):
    # متن اینلاین بدون HTML فرستاده می‌شه
    return InlineQueryResultArticle(
        id=uuid.uuid4().hex,
        title=title[:64],
        description=description[:100],
        input_message_content=InputTextMessageContent(message_text=text[:4000]),
    )


_PRICE_PHRASES = ("دلار", "یورو", "طلا", "نرخ ارز", "قیمت ارز")
_TIME_PHRASES = ("ساعت چنده", "ساعت چند", "تاریخ امروز", "امروز چندمه", "امروز چنده", "امروز چه تاریخیه")


async def _instant_answer(query: str):
    """سؤال‌های ساده‌ی نرخ و تاریخ رو فوری و بدون توکن جواب می‌ده. اگه نبود None."""
    q = query.strip()
    if len(q) > 30:
        return None
    if any(p in q for p in _PRICE_PHRASES):
        rates = await fetch_market_rates()
        if not rates:
            return None
        lines = [f"{label}: {fa_num(int(round(v)))} تومان" for label, v in price_rows(rates)]
        return "💱 نرخ امروز", "\n".join(lines)
    if any(p in q for p in _TIME_PHRASES):
        now = datetime.now(TEHRAN)
        jy, jm, jd = gregorian_to_jalali(now.year, now.month, now.day)
        return "🕒 ساعت و تاریخ", f"📅 {fa_num(jy)}/{fa_num(jm)}/{fa_num(jd)}\n🕒 ساعت {fa_num(now.strftime('%H:%M'))} (تهران)"
    return None


@router.inline_query()
async def inline_answer(q: InlineQuery, bot: Bot):
    """حالت اینلاین: توی هر چتی @ربات سؤال رو بنویسه و جواب همون‌جا میاد."""
    user = q.from_user
    query = (q.query or "").strip()
    if not query:
        await q.answer([], cache_time=5, is_personal=True,
                       switch_pm_text="💬 سؤالت رو بنویس", switch_pm_parameter="inline")
        return

    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        await q.answer([], cache_time=5, is_personal=True)
        return

    if not await is_channel_member(bot, user.id):
        await q.answer([_article("🔒 اول عضو کانال شو", "بعد دوباره امتحان کن.",
                                 "برای استفاده از ربات اول باید عضو کانال بشی.")],
                       cache_time=5, is_personal=True)
        return

    math = quick_math(query)
    if math is not None:
        result, ok = math
        out = f"{query} = {result}" if ok else result
        await q.answer([_article("🧮 " + out, "نتیجه‌ی ماشین‌حساب", out)], cache_time=30, is_personal=True)
        return

    instant = await _instant_answer(query)
    if instant:
        title, text = instant
        await q.answer([_article(title, text[:100], text)], cache_time=60, is_personal=True)
        return

    if not is_admin(user.id) and rate_limited(user.id):
        await q.answer([_article("😤 یه کم آروم‌تر", "حداکثر ۸ پیام در دقیقه", "یه کم بعد دوباره امتحان کن.")],
                       cache_time=5, is_personal=True)
        return

    kind = None
    if not is_admin(user.id):
        kind = spend_credit(user.id)
        if kind is None:
            await q.answer([_article("🪫 توکنت تموم شده", f"{reset_in_text(user.id)} دوباره {window_total(user.id)} توکن می‌گیری",
                                     "توکنم تموم شده. یه کم بعد دوباره امتحان کن.")],
                           cache_time=5, is_personal=True)
            return

    msgs = [
        {"role": "system", "content": system_prompt_for(user.id)},
        {"role": "user", "content": query},
    ]
    ctx = {"user_id": user.id, "chat_id": user.id, "is_admin": is_admin(user.id), "bot": bot}
    answer = ""
    try:
        answer = (await asyncio.wait_for(run_agent(msgs, ctx, NullUI()), timeout=INLINE_TIMEOUT) or "").strip()
    except Exception:
        log.exception("inline answer failed")

    if not answer:
        if kind:
            refund_credit(user.id, kind)
        await q.answer([_article("⚠️ جواب نگرفتم", "یه کم بعد دوباره امتحان کن",
                                 "⚠️ جوابی نگرفتم، یه کم بعد دوباره امتحان کن.")],
                       cache_time=0, is_personal=True)
        return

    await q.answer([_article("🤖 " + answer[:60], answer[:100], answer)], cache_time=0, is_personal=True)


# ---------- اجرا ----------
async def on_error(event: ErrorEvent):
    """هر خطای پیش‌بینی‌نشده: توی لاگ کامل می‌ره، و به سازنده و کاربر هم خبر می‌ده."""
    exc = event.exception
    log.exception("unhandled error", exc_info=exc)
    try:
        admin_log(f"⚠️ خطا: {type(exc).__name__}: {str(exc)[:300]}")
    except Exception:
        pass
    try:
        msg = event.update.message
        if msg is not None:
            await msg.reply("⚠️ یه خطای داخلی پیش اومد. سازنده خبردار شد؛ دوباره امتحان کن.")
    except Exception:
        pass


async def main():
    log.info("fonts: vazirmatn=%s raqm=%s",
             Path(BANNER_FONT).is_file(), features.check("raqm"))
    global BOT, BOT_USERNAME
    init_db()
    BOT = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    me = await BOT.get_me()
    BOT_USERNAME = me.username or ""

    asyncio.create_task(backup_loop(BOT))
    asyncio.create_task(reminder_loop(BOT))
    admin_log("ربات روشن شد ✅")
    if banner_input() is None:
        admin_log(f"⚠️ فایل بنر پیدا نشد (BANNER={BANNER}). کنار main.py باید banner.png باشه.")

    dp = Dispatcher(storage=MemoryStorage())
    dp.errors.register(on_error)
    dp.message.outer_middleware(PowerMiddleware())
    dp.callback_query.outer_middleware(PowerMiddleware())
    dp.inline_query.outer_middleware(PowerMiddleware())
    dp.message.outer_middleware(ReactMiddleware())
    dp.update.outer_middleware(SlowLogMiddleware())
    dp.include_router(router)
    await dp.start_polling(BOT)


if __name__ == "__main__":
    asyncio.run(main())
