"""ابزارهای ایجنت ربات: زمان، ماشین‌حساب، جستجو، خواندن لینک، یادداشت، یادآوری و مدیریت برای سازنده."""
import ast
import asyncio
import ipaddress
import json
import logging
import operator
import os
import time
import re
import socket
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from html import escape as esc
from html import unescape
from urllib.parse import urljoin, urlparse

import httpx
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("tools")

DB_PATH = os.getenv("DB_PATH", "bot.db")
ADMIN_ID = int(os.environ["ADMIN_ID"])
SEARCH_API_KEY = os.getenv("SEARCH_API_KEY", "").strip()
TEHRAN = timezone(timedelta(hours=3, minutes=30))

MAX_NOTES = 200
MAX_REMINDERS = 50
MAX_PAGE_CHARS = 4000


# ---------- دیتابیس ----------
def db_run(sql, args=(), fetch=None):
    conn = sqlite3.connect(DB_PATH, timeout=10)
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


def db_exec(sql, args=()):
    """برای UPDATE/DELETE؛ تعداد ردیف‌های تغییرکرده رو برمی‌گردونه."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    try:
        cur = conn.execute(sql, args)
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def init_tools_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            content TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS memory_off (
            user_id INTEGER PRIMARY KEY
        );
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            content TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            chat_id INTEGER,
            text TEXT,
            due_at TEXT,
            sent INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS pending (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            action TEXT,
            args TEXT,
            status TEXT DEFAULT 'pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )
    conn.commit()
    conn.close()


def set_banned(uid, value):
    db_run("UPDATE users SET is_banned=? WHERE id=?", (value, uid))


async def do_broadcast(bot: Bot, text: str, target: str = "all"):
    """target: all = همه، subs = فقط اشتراکی‌های فعال، active = فعال در ۷ روز اخیر."""
    if target == "subs":
        now_s = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        rows = db_run("SELECT id FROM users WHERE is_banned=0 AND sub_until > ?", (now_s,), fetch="all")
    elif target == "active":
        rows = db_run("SELECT id FROM users WHERE is_banned=0 AND last_seen >= datetime('now','-7 days')",
                      fetch="all")
    else:
        rows = db_run("SELECT id FROM users WHERE is_banned=0", fetch="all")
    ok = fail = 0
    for r in rows:
        try:
            await bot.send_message(r["id"], esc(text))
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)
    return ok, fail


def _to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------- تأیید کارهای مدیریتی ----------
def _confirm_kb(pid):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ تأیید", callback_data=f"ok:{pid}", style="success"),
        InlineKeyboardButton(text="❌ لغو", callback_data=f"no:{pid}", style="danger"),
    ]])


async def request_confirmation(ctx, action, args, summary):
    pid = db_run(
        "INSERT INTO pending(action, args) VALUES(?, ?)",
        (action, json.dumps(args, ensure_ascii=False)),
    )
    await ctx["bot"].send_message(
        ctx["chat_id"], f"⚠️ <b>تأیید لازمه</b>\n\n{summary}", reply_markup=_confirm_kb(pid)
    )
    return "این کار منتظر تأیید سازنده‌ست و هنوز اجرا نشده. به کاربر بگو دکمه‌ی تأیید رو بزنه."


async def execute_action(bot: Bot, action, args):
    if action == "ban":
        set_banned(args["user_id"], 1)
        return f"کاربر {args['user_id']} مسدود شد."
    if action == "broadcast":
        ok, fail = await do_broadcast(bot, args["text"])
        return f"پیام همگانی ارسال شد: ✅ {ok} | ❌ {fail}"
    if action == "dm":
        await bot.send_message(args["user_id"], f"📩 <b>پیام از سازنده:</b>\n\n{esc(args['text'])}")
        return "پیام ارسال شد."
    return "عمل ناشناخته."


async def confirm_pending(bot: Bot, pid: int):
    row = db_run("SELECT action, args FROM pending WHERE id=?", (pid,), "one")
    if not row:
        return "این درخواست پیدا نشد."
    # اول وضعیت رو عوض می‌کنیم تا دوبار اجرا نشه
    if db_exec("UPDATE pending SET status='done' WHERE id=? AND status='pending'", (pid,)) == 0:
        return "این درخواست قبلاً انجام یا لغو شده."
    try:
        return await execute_action(bot, row["action"], json.loads(row["args"]))
    except Exception as e:
        log.exception("confirmed action failed")
        return f"❌ اجرا نشد: {esc(str(e))}"


def cancel_pending(pid: int):
    db_exec("UPDATE pending SET status='cancelled' WHERE id=? AND status='pending'", (pid,))


# ---------- ماشین‌حساب امن ----------
_BIN = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UN = {ast.USub: operator.neg, ast.UAdd: operator.pos}
_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٫", "0123456789.")


def _ev(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        a, b = _ev(node.left), _ev(node.right)
        if isinstance(node.op, ast.Pow) and abs(b) > 100:
            raise ValueError("توان خیلی بزرگه")
        return _BIN[type(node.op)](a, b)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UN:
        return _UN[type(node.op)](_ev(node.operand))
    raise ValueError("فقط عملیات ریاضی ساده پشتیبانی می‌شه")


def calculate(expr: str):
    expr = expr.translate(_DIGITS).replace("×", "*").replace("÷", "/").replace("^", "**")
    return _ev(ast.parse(expr, mode="eval").body)


# ---------- ماشین‌حساب سریع (بدون مدل، رایگان) ----------
_MATH_PREFIX = re.compile(r"^(?:حساب\s*کن|محاسبه\s*کن|محاسبه|calc)\s*[:：]?\s*", re.IGNORECASE)
_MATH_CHARS = re.compile(r"^[0-9۰-۹٠-٩\s.+\-*/%()^×÷٫]+$")


def format_number(x):
    """عدد رو خوانا می‌کنه: جداکننده‌ی هزارگان و حذف اعشار اضافه."""
    if isinstance(x, float):
        if x != x or x in (float("inf"), float("-inf")):
            return str(x)
        s = f"{x:.10g}"
    else:
        s = str(x)
    neg = s.startswith("-")
    s = s.lstrip("-")
    if "e" in s or "E" in s:
        return ("-" if neg else "") + s
    ip, _, fp = s.partition(".")
    if ip.isdigit():
        ip = f"{int(ip):,}"
    return ("-" if neg else "") + ip + (("." + fp) if fp else "")


def quick_math(text: str):
    """
    اگه پیام یه عبارت ریاضی باشه، همین‌جا حسابش می‌کنه و (نتیجه، موفق) برمی‌گردونه.
    اگه ریاضی نبود، None برمی‌گردونه تا به مدل سپرده بشه.
    """
    t = text.strip()
    explicit = bool(_MATH_PREFIX.match(t)) or t.endswith(("=", "؟", "?"))
    t = _MATH_PREFIX.sub("", t, count=1).strip().rstrip("=؟? ").strip()
    if not t or not _MATH_CHARS.match(t) or not re.search(r"\d", t):
        return None
    # خط تیره به تنهایی ریاضی حساب نمی‌شه (مثلاً تاریخ 2024-01-01)
    if not explicit and not re.search(r"[+*/%^×÷]", t):
        return None
    try:
        return format_number(calculate(t)), True
    except ZeroDivisionError:
        return "تقسیم بر صفر! 😒", False
    except ValueError as e:
        return f"محاسبه نشد: {e}", False
    except Exception:
        return ("این عبارت رو نمی‌تونم حساب کنم.", False) if explicit else None


# ---------- وب ----------
def _is_public_url(url: str) -> bool:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        return False
    try:
        infos = socket.getaddrinfo(p.hostname, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def _html_to_text(html: str) -> str:
    html = re.sub(r"(?is)<(script|style|noscript|svg).*?>.*?</\1>", " ", html)
    html = re.sub(r"(?s)<!--.*?-->", " ", html)
    text = re.sub(r"(?s)<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", unescape(text)).strip()


async def read_page(url: str) -> str:
    if not await asyncio.to_thread(_is_public_url, url):
        return "این لینک مجازه نیست (فقط لینک‌های عمومی http/https)."
    async with httpx.AsyncClient(
        timeout=15, follow_redirects=False, headers={"User-Agent": "Mozilla/5.0"}
    ) as http:
        current = url
        r = None
        for _ in range(4):
            r = await http.get(current)
            if r.is_redirect and r.headers.get("location"):
                nxt = urljoin(current, r.headers["location"])
                if not await asyncio.to_thread(_is_public_url, nxt):
                    return "ریدایرکت به یه آدرس غیرمجاز بود."
                current = nxt
                continue
            break
    if r is None or r.status_code >= 400:
        return f"صفحه باز نشد (کد {r.status_code if r else '?'})."
    ctype = r.headers.get("content-type", "")
    if not any(t in ctype for t in ("html", "text", "json")):
        return "این لینک متن قابل خوندن نداره."
    text = _html_to_text(r.text) if "html" in ctype else r.text
    return text[:MAX_PAGE_CHARS] or "صفحه خالی بود."


async def search_web(query: str) -> str:
    if not SEARCH_API_KEY:
        return "جستجوی وب فعال نیست (SEARCH_API_KEY تنظیم نشده)."
    async with httpx.AsyncClient(timeout=20) as http:
        r = await http.post(
            "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {SEARCH_API_KEY}"},
            json={"query": query, "max_results": 5},
        )
        r.raise_for_status()
    items = r.json().get("results", [])
    lines = [f"- {it.get('title', '')} ({it.get('url', '')}): {(it.get('content') or '')[:300]}" for it in items]
    return "\n".join(lines) or "نتیجه‌ای پیدا نشد."


# ---------- آب‌وهوا، تاریخ شمسی، ویکی‌پدیا (بدون کلید) ----------
WEATHER_EMOJI = {"clear": "☀️", "partly": "⛅", "cloudy": "☁️", "fog": "🌫", "rain": "🌧", "snow": "🌨", "storm": "⛈"}


def weather_group(code) -> tuple[str, str, str]:
    """(توضیح فارسی، توضیح انگلیسی، نوع آیکون) برای کد هواشناسی. کدهای ناشناخته بر اساس بازه دسته می‌شن."""
    try:
        c = int(code)
    except (TypeError, ValueError):
        return ("نامشخص", "Unknown", "cloudy")
    if c == 0:
        return ("آفتابی", "Clear", "clear")
    if c == 1:
        return ("تقریباً آفتابی", "Mostly clear", "partly")
    if c == 2:
        return ("نیمه‌ابری", "Partly cloudy", "partly")
    if c == 3:
        return ("ابری", "Cloudy", "cloudy")
    if 45 <= c <= 48:
        return ("مه", "Fog", "fog")
    if 51 <= c <= 57:
        return ("نم‌نم باران", "Drizzle", "rain")
    if 61 <= c <= 67:
        return ("باران", "Rain", "rain")
    if 71 <= c <= 77:
        return ("برف", "Snow", "snow")
    if 80 <= c <= 82:
        return ("رگبار", "Showers", "rain")
    if 85 <= c <= 86:
        return ("بارش برف", "Snow showers", "snow")
    if c >= 95:
        return ("طوفان رعدی", "Thunderstorm", "storm")
    return ("نامشخص", "Unknown", "cloudy")


async def get_weather_data(city: str) -> dict | None:
    """داده‌ی ساختاریافته‌ی آب‌وهوا. اگه شهر پیدا نشه None."""
    async with httpx.AsyncClient(timeout=15) as http:
        g = await http.get("https://geocoding-api.open-meteo.com/v1/search",
                           params={"name": city, "count": 1, "language": "fa", "format": "json"})
        g.raise_for_status()
        results = g.json().get("results") or []
        if not results:
            return None
        place = results[0]
        f = await http.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
            "daily": "temperature_2m_max,temperature_2m_min,weather_code",
            "timezone": "Asia/Tehran", "forecast_days": 3,
        })
        f.raise_for_status()
    data = f.json()
    cur = data.get("current") or {}
    daily = data.get("daily") or {}
    cond_fa, cond_en, kind = weather_group(cur.get("weather_code"))
    days = []
    rows = zip(daily.get("time", []), daily.get("temperature_2m_max", []),
               daily.get("temperature_2m_min", []), daily.get("weather_code", []))
    for i, (day, hi, lo, code) in enumerate(rows):
        dt = datetime.strptime(day, "%Y-%m-%d").date()
        dfa, den, dkind = weather_group(code)
        days.append({
            "label_fa": ["امروز", "فردا"][i] if i < 2 else JALALI_WEEKDAYS[dt.weekday()],
            "label_en": ["Today", "Tomorrow"][i] if i < 2 else dt.strftime("%a"),
            "lo": lo, "hi": hi, "code": code, "cond_fa": dfa, "cond_en": den, "kind": dkind,
        })
    where = place.get("name", city) + (f"، {place['country']}" if place.get("country") else "")
    return {
        "where": where, "temp": cur.get("temperature_2m"), "feels": cur.get("apparent_temperature"),
        "humidity": cur.get("relative_humidity_2m"), "wind": cur.get("wind_speed_10m"),
        "code": cur.get("weather_code"), "cond_fa": cond_fa, "cond_en": cond_en, "kind": kind,
        "days": days,
    }


def format_weather(data: dict) -> str:
    """متن خلاصه برای مدل و نمایش توی چت."""
    lines = [
        f"📍 {data['where']}",
        f"🌡 الان {data['temp']}°C (حس می‌شه {data['feels']}°C) · "
        f"{WEATHER_EMOJI.get(data['kind'], '❔')} {data['cond_fa']}",
        f"💧 رطوبت {data['humidity']}٪  ·  💨 باد {data['wind']} کیلومتر در ساعت",
    ]
    for day in data["days"]:
        lines.append(f"📅 {day['label_fa']}: {day['lo']}° تا {day['hi']}°  ·  "
                     f"{WEATHER_EMOJI.get(day['kind'], '❔')} {day['cond_fa']}")
    return "\n".join(lines)

JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور",
                 "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"]
# کلید: weekday() پایتون (دوشنبه=0 … یک‌شنبه=6)
JALALI_WEEKDAYS = {0: "دوشنبه", 1: "سه‌شنبه", 2: "چهارشنبه", 3: "پنج‌شنبه", 4: "جمعه", 5: "شنبه", 6: "یک‌شنبه"}
FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def gregorian_to_jalali(gy: int, gm: int, gd: int) -> tuple[int, int, int]:
    g_days = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    if gy > 1600:
        jy, gy = 979, gy - 1600
    else:
        jy, gy = 0, gy - 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (365 * gy) + ((gy2 + 3) // 4) - ((gy2 + 99) // 100) + ((gy2 + 399) // 400) - 80 + gd + g_days[gm - 1]
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def persian_date_text(d) -> str:
    jy, jm, jd = gregorian_to_jalali(d.year, d.month, d.day)
    return f"{JALALI_WEEKDAYS[d.weekday()]} {str(jd).translate(FA_DIGITS)} {JALALI_MONTHS[jm - 1]} {str(jy).translate(FA_DIGITS)}"


async def wiki_search(query: str, lang: str = "fa") -> str:
    lang = lang if lang in ("fa", "en") else "fa"
    base = f"https://{lang}.wikipedia.org/w/api.php"
    async with httpx.AsyncClient(timeout=15, headers={"User-Agent": "nobody-bot/1.0"}) as http:
        s = await http.get(base, params={"action": "query", "list": "search", "srsearch": query,
                                         "srlimit": 1, "format": "json"})
        s.raise_for_status()
        hits = s.json().get("query", {}).get("search", [])
        if not hits:
            return "مقاله‌ای پیدا نشد."
        title = hits[0]["title"]
        e = await http.get(base, params={"action": "query", "prop": "extracts|info", "exintro": 1,
                                         "explaintext": 1, "inprop": "url", "titles": title,
                                         "redirects": 1, "format": "json"})
        e.raise_for_status()
    page = next(iter(e.json().get("query", {}).get("pages", {}).values()), {})
    extract = (page.get("extract") or "").strip()[:1200]
    return f"📖 {title}\n{extract}\n🔗 {page.get('fullurl', '')}".strip()


async def _weather(args, ctx):
    city = str(args.get("city", "")).strip()[:80]
    if not city:
        return "اسم شهر خالیه."
    try:
        data = await get_weather_data(city)
    except Exception:
        log.exception("weather failed")
        return "آب‌وهوا الان در دسترس نیست. یه کم بعد دوباره امتحان کن."
    if data is None:
        return f"شهر «{city}» پیدا نشد. اسمش رو دقیق‌تر بنویس."
    ctx["weather"] = data  # کارت تصویری بعد از جواب، توسط چت فرستاده می‌شه
    return format_weather(data)


async def _date(args, ctx):
    raw = str(args.get("date", "")).strip()
    try:
        d = datetime.strptime(raw, "%Y-%m-%d").date() if raw else datetime.now(TEHRAN).date()
    except ValueError:
        return "تاریخ باید به شکل YYYY-MM-DD باشه."
    return persian_date_text(d)


async def _wiki(args, ctx):
    query = str(args.get("query", "")).strip()[:200]
    if not query:
        return "عبارت جستجو خالیه."
    try:
        return await wiki_search(query, str(args.get("lang", "fa")))
    except Exception:
        log.exception("wiki search failed")
        return "ویکی‌پدیا الان جواب نداد."


# ---------- نمایش وضعیت ابزارها توی چت ----------
TOOL_ICONS = {
    "get_time": "🕒", "calculate": "🧮", "search_web": "🔍", "read_url": "🔗",
    "save_note": "📝", "list_notes": "📝", "delete_note": "🗑", "set_reminder": "⏰",
    "list_reminders": "⏰", "get_weather": "🌦", "get_date": "📅", "wiki_search": "📖",
    "create_text_file": "📄",
    "remember": "🧠", "forget_memory": "🧠", "get_prices": "💱",
}


def tool_status_text(names) -> str:
    """مثلاً «🌦 آب‌وهوا  ·  📖 ویکی‌پدیا…» با حالت کج، که وسط جواب خوب دیده بشه."""
    parts = [f"{TOOL_ICONS.get(n, '🔧')} {TOOL_LABELS.get(n, n)}" for n in names]
    return "<i>" + "  ·  ".join(parts) + "…</i>"


# ---------- هندلرهای ابزارهای عمومی ----------
async def _get_time(args, ctx):
    now = datetime.now(TEHRAN)
    return f"{now:%Y-%m-%d %H:%M} (وقت تهران، UTC+03:30)"


async def _calculate(args, ctx):
    expr = str(args.get("expression", ""))[:200]
    try:
        return format_number(calculate(expr))
    except Exception as e:
        return f"محاسبه نشد: {e}"


async def _search(args, ctx):
    query = str(args.get("query", "")).strip()[:200]
    if not query:
        return "عبارت جستجو خالیه."
    return await search_web(query)


async def _read_url(args, ctx):
    return await read_page(str(args.get("url", "")).strip())


async def _save_note(args, ctx):
    content = str(args.get("content", "")).strip()[:1000]
    if not content:
        return "متن یادداشت خالیه."
    count = db_run("SELECT COUNT(*) AS c FROM notes WHERE user_id=?", (ctx["user_id"],), "one")["c"]
    if count >= MAX_NOTES:
        return "ظرف یادداشت‌ها پُره. یکی رو پاک کن."
    nid = db_run("INSERT INTO notes(user_id, content) VALUES(?, ?)", (ctx["user_id"], content))
    return f"یادداشت ذخیره شد (شماره {nid})."


async def _list_notes(args, ctx):
    like = f"%{args.get('query', '')}%"
    rows = db_run(
        "SELECT id, content FROM notes WHERE user_id=? AND content LIKE ? ORDER BY id DESC LIMIT 20",
        (ctx["user_id"], like),
        "all",
    )
    if not rows:
        return "یادداشتی پیدا نشد."
    return "\n".join(f"#{r['id']}: {r['content']}" for r in rows)


async def _delete_note(args, ctx):
    nid = _to_int(args.get("note_id"))
    if nid is None:
        return "شماره یادداشت معتبر نیست."
    n = db_exec("DELETE FROM notes WHERE id=? AND user_id=?", (nid, ctx["user_id"]))
    return "یادداشت حذف شد." if n else "همچین یادداشتی پیدا نشد."


async def _set_reminder(args, ctx):
    text = str(args.get("text", "")).strip()[:500]
    at = str(args.get("at", "")).strip()
    if not text:
        return "متن یادآوری خالیه."
    try:
        local = datetime.strptime(at, "%Y-%m-%d %H:%M").replace(tzinfo=TEHRAN)
    except ValueError:
        return "فرمت زمان باید YYYY-MM-DD HH:MM و به وقت تهران باشه."
    if local <= datetime.now(TEHRAN):
        return "این زمان گذشته."
    count = db_run("SELECT COUNT(*) AS c FROM reminders WHERE user_id=? AND sent=0", (ctx["user_id"],), "one")["c"]
    if count >= MAX_REMINDERS:
        return "تعداد یادآوری‌های فعالت زیاده. بعضی‌هاش که گذشتن خودشون ارسال می‌شن."
    due_utc = local.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    db_run(
        "INSERT INTO reminders(user_id, chat_id, text, due_at) VALUES(?, ?, ?, ?)",
        (ctx["user_id"], ctx["chat_id"], text, due_utc),
    )
    return f"یادآوری برای {local:%Y-%m-%d %H:%M} (تهران) ثبت شد."


async def _list_reminders(args, ctx):
    rows = db_run(
        "SELECT text, due_at FROM reminders WHERE user_id=? AND sent=0 ORDER BY due_at LIMIT 20",
        (ctx["user_id"],),
        "all",
    )
    if not rows:
        return "یادآوری فعالی نداری."
    lines = []
    for r in rows:
        due = datetime.strptime(r["due_at"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        lines.append(f"{due.astimezone(TEHRAN):%Y-%m-%d %H:%M} — {r['text']}")
    return "\n".join(lines)


# ---------- هندلرهای ابزارهای سازنده ----------
async def _admin_stats(args, ctx):
    total = db_run("SELECT COUNT(*) AS c FROM users", fetch="one")["c"]
    banned = db_run("SELECT COUNT(*) AS c FROM users WHERE is_banned=1", fetch="one")["c"]
    msgs = db_run("SELECT COALESCE(SUM(msg_count),0) AS c FROM users", fetch="one")["c"]
    up = db_run("SELECT COUNT(*) AS c FROM feedback WHERE rating=1", fetch="one")["c"]
    down = db_run("SELECT COUNT(*) AS c FROM feedback WHERE rating=-1", fetch="one")["c"]
    return (f"کاربرها: {total} | مسدود: {banned} | پیام‌های AI: {msgs} | "
            f"👍 {up} | 👎 {down}")


async def _admin_list_users(args, ctx):
    like = f"%{args.get('query', '')}%"
    rows = db_run(
        "SELECT id, first_name, username, is_banned FROM users "
        "WHERE CAST(id AS TEXT) LIKE ? OR first_name LIKE ? OR username LIKE ? "
        "ORDER BY last_seen DESC LIMIT 20",
        (like, like, like),
        "all",
    )
    if not rows:
        return "کاربری پیدا نشد."
    return "\n".join(
        f"{r['id']} | {r['first_name'] or ''} | @{r['username'] or '-'} | "
        f"{'مسدود' if r['is_banned'] else 'فعال'}"
        for r in rows
    )


async def _admin_ban(args, ctx):
    uid = _to_int(args.get("user_id"))
    if uid is None:
        return "شناسه‌ی کاربر معتبر نیست."
    if uid == ADMIN_ID:
        return "سازنده رو نمی‌شه بن کرد 😂"
    row = db_run("SELECT first_name FROM users WHERE id=?", (uid,), "one")
    if not row:
        return "کاربری با این شناسه پیدا نشد."
    return await request_confirmation(
        ctx, "ban", {"user_id": uid},
        f"مسدود کردن <b>{esc(row['first_name'] or '')}</b> ({uid})؟",
    )


async def _admin_unban(args, ctx):
    uid = _to_int(args.get("user_id"))
    if uid is None:
        return "شناسه‌ی کاربر معتبر نیست."
    set_banned(uid, 0)
    return f"کاربر {uid} آزاد شد."


async def _admin_broadcast(args, ctx):
    text = str(args.get("text", "")).strip()[:3000]
    if not text:
        return "متن پیام خالیه."
    return await request_confirmation(
        ctx, "broadcast", {"text": text},
        f"📢 پیام همگانی به همه‌ی کاربران غیرمسدود:\n\n{esc(text[:500])}",
    )


async def _admin_send_dm(args, ctx):
    uid = _to_int(args.get("user_id"))
    text = str(args.get("text", "")).strip()[:3000]
    if uid is None or not text:
        return "شناسه‌ی کاربر یا متن پیام معتبر نیست."
    return await request_confirmation(
        ctx, "dm", {"user_id": uid, "text": text},
        f"💬 پیام مستقیم به {uid}:\n\n{esc(text[:500])}",
    )


# ---------- ثبت ابزارها ----------
MAX_MEMORIES = 30
MEMORY_MAX_CHARS = 300


def memory_enabled(uid) -> bool:
    return db_run("SELECT 1 FROM memory_off WHERE user_id=?", (uid,), "one") is None


def set_memory_enabled(uid, on: bool):
    if on:
        db_exec("DELETE FROM memory_off WHERE user_id=?", (uid,))
    else:
        db_run("INSERT OR IGNORE INTO memory_off(user_id) VALUES(?)", (uid,))


def list_memories(uid):
    return db_run("SELECT id, content FROM memories WHERE user_id=? ORDER BY id", (uid,), "all")


def forget_memories(uid, mid=None) -> int:
    """mid=None یعنی همه‌ی حافظه‌ها. تعداد پاک‌شده‌ها رو برمی‌گردونه."""
    if mid is None:
        return db_exec("DELETE FROM memories WHERE user_id=?", (uid,))
    return db_exec("DELETE FROM memories WHERE user_id=? AND id=?", (uid, mid))


def memory_block(uid) -> str:
    """بلاک حافظه برای پرامپت سیستم. اگه حافظه خاموش یا خالی باشه، رشته‌ی خالی."""
    if not memory_enabled(uid):
        return ""
    rows = list_memories(uid)
    if not rows:
        return ""
    lines = "\n".join(f"[#{r['id']}] {r['content']}" for r in rows)
    return ("حافظه‌ی بلندمدت این کاربر (چیزهایی که صریح خواسته به خاطر بسپری). "
            "فقط وقتی به سؤالش ربط داره ازشون استفاده کن و خودت از اسم حافظه حرفی نزن:\n"
            f"{lines}\n")


async def _remember(args, ctx):
    uid = ctx["user_id"]
    if not memory_enabled(uid):
        return "حافظه‌ی این کاربر خاموشه؛ چیزی ذخیره نمی‌کنم. کاربر می‌تونه با /memory on روشنش کنه."
    content = str(args.get("content", "")).strip()[:MEMORY_MAX_CHARS]
    if not content:
        return "متن حافظه خالیه."
    if db_run("SELECT COUNT(*) AS c FROM memories WHERE user_id=?", (uid,), "one")["c"] >= MAX_MEMORIES:
        return "حافظه‌ی این کاربر پُره. کاربر می‌تونه با /forget موارد قدیمی رو پاک کنه."
    mid = db_run("INSERT INTO memories(user_id, content) VALUES(?, ?)", (uid, content))
    return f"ذخیره شد (حافظه #{mid})."


async def _forget_memory(args, ctx):
    mid = _to_int(args.get("memory_id"))
    if mid is None:
        return "شماره‌ی حافظه معتبر نیست."
    n = forget_memories(ctx["user_id"], mid)
    return "پاک شد." if n else "همچین حافظه‌ای پیدا نشد."


PRICE_API_URL = os.getenv("PRICE_API_URL", "https://open.er-api.com/v6/latest/USD")
PRICE_TTL_SECONDS = 600
_price_cache = {"at": 0.0, "rates": None}


def fa_num(value) -> str:
    """عدد با جداکننده‌ی هزارگان و رقم فارسی، مثلاً ۱٬۲۳۴٬۵۶۷."""
    text = f"{round(value):,}".replace(",", "٬")
    return text.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


async def fetch_market_rates():
    """نرخ هر واحد به ازای یک دلار (IRR، EUR، XAU و...). ۱۰ دقیقه کش می‌شه.
    اگه API جواب نداد، آخرین نرخ کش‌شده یا None."""
    now = time.monotonic()
    if _price_cache["rates"] and now - _price_cache["at"] < PRICE_TTL_SECONDS:
        return _price_cache["rates"]
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            r = await http.get(PRICE_API_URL)
            r.raise_for_status()
            rates = (r.json() or {}).get("rates") or {}
    except Exception:
        log.exception("price fetch failed")
        return _price_cache["rates"]
    if not rates.get("IRR"):
        return _price_cache["rates"]
    _price_cache.update(at=now, rates=rates)
    return rates


def price_rows(rates) -> list:
    """ردیف‌های قیمت به تومان: [(برچسب، مقدار)]. طلا فقط اگه XAU توی نرخ‌ها باشه."""
    irr = rates["IRR"]  # ریال برای هر دلار؛ هر ۱۰ ریال = ۱ تومان

    def toman_per_unit(code):
        per_usd = rates.get(code)
        return irr / per_usd / 10 if per_usd else None

    rows = [("🇺🇸 دلار", irr / 10)]
    for code, label in (("EUR", "🇪🇺 یورو"), ("GBP", "🇬🇧 پوند"), ("AED", "🇦🇪 درهم"), ("TRY", "🇹🇷 لیر ترکیه")):
        value = toman_per_unit(code)
        if value:
            rows.append((label, value))
    xau = rates.get("XAU")  # واحد طلا (تروی اونس) برای هر دلار
    if xau:
        usd_per_gram_18k = (1 / xau) / 31.1035 * 0.75
        rows.append(("🥇 طلای ۱۸ عیار (هر گرم، تخمینی)", usd_per_gram_18k * irr / 10))
    return rows


async def _get_prices(args, ctx):
    rates = await fetch_market_rates()
    if not rates:
        return "الان نرخ‌ها در دسترس نیستن."
    lines = [f"{label}: {fa_num(value)} تومان" for label, value in price_rows(rates)]
    return "\n".join(lines) + "\n(قیمت طلا تخمینیه و از نرخ جهانی حساب شده)"


def _tool(name, description, props=None, required=None):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": props or {}, "required": required or []},
        },
    }


_STR = {"type": "string"}
_INT = {"type": "integer"}

PUBLIC_TOOLS = [
    _tool("get_time", "Get the current date and time in Tehran (UTC+03:30)."),
    _tool("calculate", "Evaluate a simple math expression (+ - * / ** % //).",
          {"expression": _STR}, ["expression"]),
    _tool("search_web", "Search the web for recent or factual information. Returns titles, URLs and snippets.",
          {"query": _STR}, ["query"]),
    _tool("read_url", "Fetch a public web page and return its readable text.",
          {"url": _STR}, ["url"]),
    _tool("save_note", "Save a personal note for the current user.",
          {"content": _STR}, ["content"]),
    _tool("list_notes", "List the current user's notes, optionally filtered by a keyword.",
          {"query": _STR}),
    _tool("delete_note", "Delete one of the current user's notes by its number.",
          {"note_id": _INT}, ["note_id"]),
    _tool("set_reminder", "Schedule a reminder message. 'at' is local Tehran time in format YYYY-MM-DD HH:MM.",
          {"text": _STR, "at": _STR}, ["text", "at"]),
    _tool("remember", "Save a fact the user EXPLICITLY asked you to remember, e.g. 'remember that I'm vegetarian'. "
          "Only when they clearly ask you to remember something. Never save passwords, card or bank numbers, "
          "ID numbers, or private details about other people.",
          {"content": _STR}, ["content"]),
    _tool("forget_memory", "Delete one saved memory by its number, when the user asks you to forget something. "
          "The numbers appear in the memory list.",
          {"memory_id": _INT}, ["memory_id"]),
    _tool("get_prices", "Get current exchange rates in Toman (USD, EUR, GBP, AED, TRY) and the estimated gold price per gram (18k) in Toman."),
    _tool("list_reminders", "List the current user's upcoming reminders."),
    _tool("get_weather", "Get current weather and a 3-day forecast for a city. Accepts Persian or English city names.",
          {"city": _STR}, ["city"]),
    _tool("get_date", "Convert a date to the Persian (Jalali) calendar with the weekday. Omit 'date' for today. Format YYYY-MM-DD.",
          {"date": _STR}),
    _tool("wiki_search", "Search Wikipedia and return the best matching article summary with its link.",
          {"query": _STR, "lang": {"type": "string", "enum": ["fa", "en"]}}, ["query"]),
]

ADMIN_TOOLS = [
    _tool("admin_stats", "Get bot statistics (only for the creator)."),
    _tool("admin_list_users", "Search users by id, name or username (only for the creator).",
          {"query": _STR}),
    _tool("admin_ban_user", "Ban a user. Requires creator confirmation (only for the creator).",
          {"user_id": _INT}, ["user_id"]),
    _tool("admin_unban_user", "Unban a user (only for the creator).",
          {"user_id": _INT}, ["user_id"]),
    _tool("admin_broadcast", "Send a message to all non-banned users. Requires creator confirmation (only for the creator).",
          {"text": _STR}, ["text"]),
    _tool("admin_send_dm", "Send a direct message to one user. Requires creator confirmation (only for the creator).",
          {"user_id": _INT, "text": _STR}, ["user_id", "text"]),
]

HANDLERS = {
    "get_time": _get_time,
    "calculate": _calculate,
    "search_web": _search,
    "read_url": _read_url,
    "save_note": _save_note,
    "remember": _remember,
    "get_prices": _get_prices,
    "forget_memory": _forget_memory,
    "list_notes": _list_notes,
    "delete_note": _delete_note,
    "set_reminder": _set_reminder,
    "list_reminders": _list_reminders,
    "get_weather": _weather,
    "get_date": _date,
    "wiki_search": _wiki,
    "admin_stats": _admin_stats,
    "admin_list_users": _admin_list_users,
    "admin_ban_user": _admin_ban,
    "admin_unban_user": _admin_unban,
    "admin_broadcast": _admin_broadcast,
    "admin_send_dm": _admin_send_dm,
}
ADMIN_TOOL_NAMES = {t["function"]["name"] for t in ADMIN_TOOLS}

TOOL_LABELS = {
    "get_time": "بررسی ساعت",
    "calculate": "محاسبه",
    "search_web": "جستجو در وب",
    "read_url": "خواندن لینک",
    "save_note": "ذخیره یادداشت",
    "remember": "ذخیره‌ی حافظه",
    "get_prices": "نرخ ارز و طلا",
    "forget_memory": "پاک‌کردن حافظه",
    "list_notes": "جست‌وجوی یادداشت‌ها",
    "delete_note": "حذف یادداشت",
    "set_reminder": "ثبت یادآوری",
    "list_reminders": "یادآوری‌ها",
    "get_weather": "آب‌وهوا",
    "get_date": "تاریخ شمسی",
    "wiki_search": "ویکی‌پدیا",
    "admin_stats": "آمار",
    "admin_list_users": "جست‌وجوی کاربر",
    "admin_ban_user": "مسدودسازی",
    "admin_unban_user": "آزادسازی",
    "admin_broadcast": "پیام همگانی",
    "admin_send_dm": "پیام مستقیم",
}


def get_tool_schemas(is_admin_user: bool):
    out = []
    for t in PUBLIC_TOOLS:
        if t["function"]["name"] == "search_web" and not SEARCH_API_KEY:
            continue
        out.append(t)
    if is_admin_user:
        out += ADMIN_TOOLS
    return out


TASK_OUTPUT_DIR = os.getenv(
    "TASK_OUTPUT_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "outputs")
)
# این ابزار فقط توی اجرای /task داده می‌شه، نه توی گفتگوی عادی
TASK_FILE_TOOL = _tool(
    "create_text_file",
    "Create a plain text or Markdown file with the given content so it can be sent to the user. Use only when the task asks for a file.",
    {"filename": _STR, "content": _STR},
    ["filename", "content"],
)


async def _create_text_file(args, ctx):
    name = re.sub(r"[^\w.\-]+", "_", str(args.get("filename", "")).strip())[:60].strip("._") or "file"
    if "." not in name:
        name += ".txt"
    content = str(args.get("content", ""))[:50000]
    if not content.strip():
        return "محتوای فایل خالیه."
    os.makedirs(TASK_OUTPUT_DIR, exist_ok=True)
    path = os.path.join(TASK_OUTPUT_DIR, f"{uuid.uuid4().hex}_{name}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    ctx.setdefault("files", []).append((name, path))
    return f"فایل «{name}» ساخته شد و برای کاربر فرستاده می‌شه."


HANDLERS["create_text_file"] = _create_text_file
TOOL_LABELS["create_text_file"] = "ساخت فایل"


async def run_tool(name, args, ctx):
    if name in ADMIN_TOOL_NAMES and not ctx["is_admin"]:
        return "این ابزار فقط برای سازنده‌ست."
    handler = HANDLERS.get(name)
    if handler is None:
        return f"ابزار {name} وجود نداره."
    return await handler(args, ctx)


# ---------- ارسال یادآوری‌ها ----------
async def reminder_loop(bot: Bot):
    while True:
        try:
            now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            rows = db_run(
                "SELECT id, chat_id, text FROM reminders WHERE sent=0 AND due_at<=?",
                (now_utc,),
                "all",
            )
            for r in rows:
                try:
                    await bot.send_message(r["chat_id"], f"⏰ <b>یادآوری:</b>\n{esc(r['text'])}")
                except Exception:
                    log.exception("reminder send failed")
                db_exec("UPDATE reminders SET sent=1 WHERE id=?", (r["id"],))
        except Exception:
            log.exception("reminder loop error")
        await asyncio.sleep(30)
