import asyncio
import logging
import os
import re
import sqlite3
import time
from html import escape as esc
from pathlib import Path

import httpx
from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatAction, ChatType, ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    Message,
    User,
)
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

# ---------- تنظیمات ----------
BOT_TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
AI_BASE_URL = os.getenv("AI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
AI_API_KEY = os.environ["AI_API_KEY"]
# لیست مدل‌ها به ترتیب اولویت (با کاما جدا می‌شن). اگه اولی جواب نده، سراغ بعدی می‌ره.
AI_MODEL = os.getenv(
    "AI_MODEL",
    "deepseek-v4.1-flash-1017,claude-haiku-5.5,gpt-6.2-astra,gpt-6-luna,grok-4.7,glm-5.3-flash",
)
BANNER = os.getenv("BANNER", "banner.jpg")  # مسیر فایل یا لینک عکس
DB_PATH = os.getenv("DB_PATH", "bot.db")

HISTORY_LIMIT = 12   # تعداد پیام قبلی که به مدل داده می‌شود
RATE_LIMIT = 8       # حداکثر پیام در دقیقه برای کاربر عادی
PAGE_SIZE = 6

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

ADMIN_HOME = (
    "🛠 <b>پنل مدیریت</b>\n\n"
    "کاربرها، آمار، پیام همگانی و تنظیمات مغز من — همه‌چی اینجاست 👇"
)
USER_WELCOME = (
    "سلام {name} 👋\n"
    "من یه دستیار هوش مصنوعی‌ام. هر سوالی داری بپرس.\n"
    "توی گروه هم منشنم کن یا روی پیامم ریپلای بزن (اگه حوصله داشته باشم 😏)."
)

BOT_USERNAME = ""


class Admin(StatesGroup):
    broadcast = State()
    dm = State()
    prompt = State()
    model = State()


router = Router()


# ---------- دیتابیس ----------
def db_run(sql, args=(), fetch=None):
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        cur = conn.execute(sql, args)
        conn.commit()
        if fetch == "one":
            return cur.fetchone()
        if fetch == "all":
            return cur.fetchall()
        return cur.lastrowid
    finally:
        conn.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(
        """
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
        """
    )
    conn.commit()
    conn.close()


def get_setting(key, default):
    row = db_run("SELECT value FROM settings WHERE key=?", (key,), "one")
    return row["value"] if row else default


def set_setting(key, value):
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


def set_banned(uid, value):
    db_run("UPDATE users SET is_banned=? WHERE id=?", (value, uid))


def add_history(chat_key, role, content):
    db_run(
        "INSERT INTO history(chat_key, role, content) VALUES(?, ?, ?)",
        (chat_key, role, content),
    )


def get_history(chat_key):
    rows = db_run(
        "SELECT role, content FROM history WHERE chat_key=? ORDER BY id DESC LIMIT ?",
        (chat_key, HISTORY_LIMIT),
        "all",
    )
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


def clear_history(chat_key):
    db_run("DELETE FROM history WHERE chat_key=?", (chat_key,))


def chat_key(chat_id):
    return f"chat{chat_id}"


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
    return f"{base}\n\n{persona}"


def model_chain():
    """لیست مدل‌ها به ترتیب اولویت (از تنظیم پنل یا از .env)."""
    raw = get_setting("model", AI_MODEL)
    return [m.strip() for m in raw.split(",") if m.strip()]


async def ask_ai(messages):
    """مدل‌ها رو به ترتیب امتحان می‌کنه. اگه یکی خطا داد یا جواب خالی داد، می‌ره سراغ بعدی."""
    headers = {"Authorization": f"Bearer {AI_API_KEY}"}
    last_error = None
    async with httpx.AsyncClient(timeout=30) as http:
        for model in model_chain():
            payload = {"model": model, "messages": messages, "temperature": 0.8}
            try:
                r = await http.post(f"{AI_BASE_URL}/chat/completions", json=payload, headers=headers)
                r.raise_for_status()
                content = (r.json()["choices"][0]["message"]["content"] or "").strip()
                if content:
                    return content
                last_error = ValueError(f"empty reply from {model}")
                log.warning("model %s returned empty reply", model)
            except Exception as e:
                last_error = e
                log.warning("model %s failed: %s", model, e)
    raise RuntimeError("all models failed") from last_error


def banner_input():
    if BANNER.startswith("http"):
        return BANNER
    if Path(BANNER).exists():
        return FSInputFile(BANNER)
    return None


async def send_screen(message: Message, text, markup):
    media = banner_input()
    if media is None:
        await message.answer(text, reply_markup=markup)
    else:
        await message.answer_photo(photo=media, caption=text, reply_markup=markup)


async def edit_screen(cb: CallbackQuery, text, markup, photo=None):
    """صفحه‌ی فعلی را ویرایش می‌کند. photo=None یعنی بنر پیش‌فرض."""
    msg = cb.message
    media = photo or banner_input()
    try:
        if media is None:
            await msg.edit_text(text, reply_markup=markup)
        elif msg.photo:
            await msg.edit_media(InputMediaPhoto(media=media, caption=text), reply_markup=markup)
        else:
            await msg.delete()
            await msg.answer_photo(photo=media, caption=text, reply_markup=markup)
    except Exception as e:  # مثلا "message is not modified"
        log.warning("edit_screen: %s", e)


def btn(text, data, style=None):
    """دکمه‌ی اینلاین. style یکی از: primary, success, danger (رنگ دکمه)."""
    kw = {"text": text, "callback_data": data}
    if style:
        kw["style"] = style
    return InlineKeyboardButton(**kw)


def admin_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("👥 کاربران", "users:0", "primary"), btn("📊 آمار", "stats", "primary")],
        [btn("📢 پیام همگانی", "broadcast", "success"), btn("✏️ پرامپت", "prompt", "success")],
        [btn("🧠 تغییر مدل", "model", "success")],
        [btn("✖️ بستن", "close", "danger")],
    ])


def back_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[btn("🔙 بازگشت", "home", "primary")]])


def user_home_kb():
    return InlineKeyboardMarkup(inline_keyboard=[[
        btn("❓ راهنما", "help", "primary"),
        btn("🔄 ریست گفتگو", "reset", "danger"),
    ]])


def users_kb(rows, page, total):
    kb = []
    for r in rows:
        icon = "🚫" if r["is_banned"] else "🟢"
        name = r["first_name"] or str(r["id"])
        kb.append([btn(f"{icon} {name}", f"user:{r['id']}", "danger" if r["is_banned"] else "primary")])
    nav = []
    if page > 0:
        nav.append(btn("◀️ قبلی", f"users:{page - 1}"))
    if (page + 1) * PAGE_SIZE < total:
        nav.append(btn("بعدی ▶️", f"users:{page + 1}", "primary"))
    if nav:
        kb.append(nav)
    kb.append([btn("🔙 بازگشت", "home", "primary")])
    return InlineKeyboardMarkup(inline_keyboard=kb)


def user_kb(uid, banned):
    return InlineKeyboardMarkup(inline_keyboard=[
        [btn("🔓 آزاد کردن" if banned else "🚫 مسدود کردن",
             f"{'unban' if banned else 'ban'}:{uid}",
             "success" if banned else "danger")],
        [btn("🧹 پاک کردن تاریخچه", f"clearh:{uid}", "primary"),
         btn("💬 پیام مستقیم", f"dm:{uid}", "success")],
        [btn("🔙 لیست کاربران", "users:0", "primary")],
    ])


def stats_text():
    total = db_run("SELECT COUNT(*) AS c FROM users", fetch="one")["c"]
    banned = db_run("SELECT COUNT(*) AS c FROM users WHERE is_banned=1", fetch="one")["c"]
    msgs = db_run("SELECT COALESCE(SUM(msg_count),0) AS c FROM users", fetch="one")["c"]
    today = db_run(
        "SELECT COUNT(*) AS c FROM users WHERE date(last_seen)=date('now')", fetch="one"
    )["c"]
    model = esc(get_setting("model", AI_MODEL))
    return (
        "📊 <b>آمار</b>\n\n"
        f"👥 کل کاربران: {total}\n"
        f"🟢 فعال امروز: {today}\n"
        f"🚫 مسدود: {banned}\n"
        f"💬 کل پیام‌های AI: {msgs}\n"
        f"🧠 مدل: <code>{model}</code>"
    )


def help_text():
    return (
        "📌 <b>راهنما</b>\n\n"
        "• توی پیوی هر سوالی بپرس\n"
        f"• توی گروه منشنم کن (@{BOT_USERNAME}) یا روی پیامم ریپلای بزن\n"
        "• /reset ← پاک کردن گفتگو\n"
        "• /stats ← آمار (فقط سازنده)"
    )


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
    text = (
        f"👤 <b>{esc(u['first_name'] or '')}</b>\n\n"
        f"🆔 <code>{u['id']}</code>\n"
        f"🔗 {username}\n"
        f"💬 تعداد پیام: {u['msg_count']}\n"
        f"📅 عضویت: {u['joined_at']}\n"
        f"👁 آخرین فعالیت: {u['last_seen']}\n"
        f"وضعیت: {status}"
    )
    await edit_screen(cb, text, user_kb(uid, bool(u["is_banned"])), photo=photo)


async def do_broadcast(bot: Bot, text: str):
    rows = db_run("SELECT id FROM users WHERE is_banned=0", fetch="all")
    ok = fail = 0
    for r in rows:
        try:
            await bot.send_message(r["id"], esc(text))
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)  # جلوگیری از محدودیت تلگرام
    return ok, fail


# ---------- دستورات ----------
@router.message(CommandStart())
async def cmd_start(message: Message):
    upsert_user(message.from_user)
    name = esc(message.from_user.first_name or "")
    if is_admin(message.from_user.id):
        await send_screen(message, f"سلام سازنده‌ی عزیزم 🥰 خوش برگشتی {name}!\n\n{ADMIN_HOME}", admin_kb())
    else:
        await send_screen(message, USER_WELCOME.format(name=name), user_home_kb())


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


@router.message(Command("stats"))
async def cmd_stats(message: Message):
    if not is_admin(message.from_user.id):
        await message.reply("آمار فقط مال سازنده‌ست. بیخیال 😏")
        return
    await message.answer(stats_text())


@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(help_text())


# ---------- حالت‌های ادمین (FSM) ----------
@router.message(Admin.broadcast, F.text)
async def got_broadcast(message: Message, state: FSMContext):
    await state.update_data(text=message.text)
    kb = InlineKeyboardMarkup(inline_keyboard=[[
        btn("✅ ارسال", "bc:go", "success"),
        btn("❌ انصراف", "bc:no", "danger"),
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

    # دکمه‌های عمومی
    if action == "help":
        await cb.answer()
        await cb.message.answer(help_text())
        return
    if action == "reset":
        clear_history(chat_key(cb.message.chat.id))
        await cb.answer("گفتگو ریست شد ✅")
        return

    # از این به بعد فقط سازنده
    if not is_admin(cb.from_user.id):
        await cb.answer("این بخش فقط مال سازنده‌ست 😒", show_alert=True)
        return
    await cb.answer()

    if action == "home":
        await state.clear()
        await edit_screen(cb, ADMIN_HOME, admin_kb())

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

    elif action == "dm":
        await state.set_state(Admin.dm)
        await state.update_data(target=int(arg))
        await cb.message.answer("متن پیامت رو بفرست تا مستقیم برای کاربر ارسال کنم ✍️")

    elif action == "stats":
        await edit_screen(cb, stats_text(), back_kb())

    elif action == "broadcast":
        await state.set_state(Admin.broadcast)
        await cb.message.answer("متن پیام همگانی رو بفرست ✍️ (بعدش ازت تأیید می‌گیرم)")

    elif action == "bc":
        if arg == "go":
            text = (await state.get_data()).get("text")
            await state.clear()
            if not text:
                await cb.message.answer("متنی برای ارسال پیدا نشد.")
                return
            await cb.message.answer("⏳ در حال ارسال…")
            ok, fail = await do_broadcast(bot, text)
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

    elif action == "close":
        await cb.message.delete()


# ---------- چت با هوش مصنوعی (پیوی و گروه) ----------
@router.message(F.text)
async def chat(message: Message, bot: Bot):
    user = message.from_user
    if user is None or user.is_bot:
        return
    text = message.text.strip()
    if text.startswith("/"):
        return

    is_group = message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)
    if is_group:
        mention = f"@{BOT_USERNAME}".lower()
        reply_to = message.reply_to_message
        replied = bool(reply_to and reply_to.from_user and reply_to.from_user.id == bot.id)
        if mention not in text.lower() and not replied:
            return
        text = re.sub(re.escape(f"@{BOT_USERNAME}"), "", text, flags=re.IGNORECASE).strip()
        if not text:
            await message.reply("بگو چی می‌خوای 😒")
            return

    upsert_user(user)
    row = get_user(user.id)
    if row["is_banned"] and not is_admin(user.id):
        return
    if not is_admin(user.id) and rate_limited(user.id):
        await message.reply("یه کم آروم‌تر! حداکثر ۸ پیام در دقیقه 😤")
        return

    key = chat_key(message.chat.id)
    speaker = f"{user.first_name}: " if is_group else ""
    content = speaker + text

    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    msgs = [{"role": "system", "content": system_prompt_for(user.id)}]
    msgs += get_history(key)
    msgs.append({"role": "user", "content": content})

    try:
        answer = await ask_ai(msgs)
    except Exception:
        log.exception("AI request failed")
        await message.reply("⚠️ سرویس هوش مصنوعی جواب نداد. یه کم بعد دوباره امتحان کن.")
        return

    add_history(key, "user", content)
    add_history(key, "assistant", answer)
    db_run("UPDATE users SET msg_count = msg_count + 1 WHERE id=?", (user.id,))
    await message.reply(esc(answer)[:4000])


# ---------- اجرا ----------
async def main():
    global BOT_USERNAME
    init_db()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
