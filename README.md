<div align="center">

<img src="banner.png" alt="nobody bot" width="100%" />

<br/>

# 🤖 nobody

### دستیار هوش‌مصنوعی فارسی‌زبان برای تلگرام

گفتگو · ترجمه · خلاصه‌ی PDF · ساخت عکس · معلم خصوصی · نرخ ارز و طلا · حافظه‌ی بلندمدت

<br/>

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![aiogram](https://img.shields.io/badge/aiogram-3.x-2CA5E0?style=for-the-badge&logo=telegram&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL-003B57?style=for-the-badge&logo=sqlite&logoColor=white)
![Railway](https://img.shields.io/badge/Railway-deploy-0B0D0E?style=for-the-badge&logo=railway&logoColor=white)

<br/>

[**✨ امکانات**](#-امکانات) ·
[**📸 نمایش**](#-نمایش) ·
[**🚀 راه‌اندازی**](#-راه‌اندازی-در-۳-قدم) ·
[**💬 دستورها**](#-دستورها) ·
[**⚙️ تنظیمات**](#%EF%B8%8F-تنظیمات) ·
[**☁️ دیپلوی**](#%EF%B8%8F-دیپلوی-روی-railway) ·
[**🗺 نقشه‌ی راه**](#-نقشه‌ی-راه)

</div>

---

<h2 align="center">✨ امکانات</h2>

<table>
<tr>
<td align="center" width="25%"><h3>🧠</h3><b>گفتگوی هوشمند</b><br/><sub>چند سرویس AI با fallback خودکار</sub></td>
<td align="center" width="25%"><h3>🎟</h3><b>توکن و اشتراک</b><br/><sub>شارژ در پنجره‌ی ۵ ساعته، پرداخت با رسید</sub></td>
<td align="center" width="25%"><h3>🧠</h3><b>حافظه‌ی بلندمدت</b><br/><sub>چیزایی که خواستی یادش بمونه، یادش می‌مونه</sub></td>
<td align="center" width="25%"><h3>🎨</h3><b>ظاهر زیبا</b><br/><sub>کارت‌های تصویری، تم‌های متغیر و انیمیشن</sub></td>
</tr>
</table>

<details open>
<summary><h3>💬 گفتگو و هوش مصنوعی</h3></summary>

| | قابلیت | توضیح |
|:-:|---|---|
| 🧠 | **گفتگوی هوشمند** | جواب‌ها تکه‌تکه استریم می‌شن؛ جواب‌های بلند داخل بلوک جمع‌شونده می‌رن |
| 🔀 | **چند سرویس AI** | OpenAI-compatible، Cloudflare، گروک (xAI)، Groq و OpenRouter؛ با چرخش کلید و fallback |
| 🔌 | **انتخاب API از پنل** | خودکار، سرویس مشخص یا حالت سخت‌گیرانه |
| 🖼 | **تحلیل عکس** | عکس بفرست؛ توضیحش می‌دم، متنش رو می‌خونم یا به سؤالت جواب می‌دم |
| 📄 | **خلاصه‌ی فایل** | PDF یا فایل متنی تا ۱۰ مگابایت؛ خلاصه یا جواب به سؤالت |
| 🎙 | **پیام صوتی** | ویس تا ۲ دقیقه، با Whisper تبدیل به متن |
| 👥 | **گروه‌ها** | فقط وقتی منشن یا ریپلای بشه جواب می‌ده |

</details>

<details open>
<summary><h3>🎁 ابزارهای ویژه</h3></summary>

| | دستور | کار | هزینه |
|:-:|---|---|:-:|
| 🎨 | `/image` | ساخت عکس از توضیحت، با پرامپت انگلیسی دقیق | ۵ توکن + سقف هفتگی |
| ✨ | `/enhance` | بهتر کردن عکس: نویز، رنگ، کنتراست و بزرگ‌نمایی | ۲ توکن |
| 🌐 | `/translate [زبان]` | ترجمه‌ی پیامی که ریپلای زدی | ۱ توکن |
| 🧑‍🏫 | `/quiz موضوع` | معلم خصوصی؛ سؤال می‌پرسه و جوابت رو بررسی می‌کنه | ۱ توکن هر جواب |
| 🤖 | `/task هدف` | کار خودکار چندمرحله‌ای (حداکثر ۵ مرحله) | ۱ توکن هر مرحله |
| 💱 | `/prices` | نرخ دلار، یورو، پوند، درهم، لیر و طلای ۱۸ عیار | رایگان |
| 🖼 | `/pdf` | چند عکس رو به یک PDF تبدیل کن (تا ۱۰ صفحه) | رایگان |
| 🔍 | `@botname سؤال` | حالت اینلاین؛ توی هر چتی جواب بگیر | طبق توکن |

</details>

<details>
<summary><h3>🛠 ابزارهای ایجنت</h3></summary>

ربات خودش تشخیص می‌ده کدوم ابزار لازمه و صداش می‌زنه:

| ابزار | کاربرد | کلید لازم |
|---|---|:-:|
| ⏰ `get_time` | ساعت و تاریخ تهران | ❌ |
| 📅 `get_date` | تبدیل به شمسی با روز هفته | ❌ |
| 🌦 `get_weather` | آب‌وهوای الان و ۳ روز بعد، با کارت تصویری | ❌ |
| 💱 `get_prices` | نرخ ارز و طلا به تومان | ❌ |
| 📖 `wiki_search` | خلاصه‌ی ویکی‌پدیا (فارسی یا انگلیسی) با لینک | ❌ |
| 🧮 `calculate` | ماشین‌حساب امن، بدون اجرای کد | ❌ |
| 🔎 `search_web` | جستجوی وب با Tavily | `SEARCH_API_KEY` |
| 🌐 `read_url` | خواندن متن صفحه‌های عمومی | ❌ |
| 📝 `save_note` · `list_notes` · `delete_note` | یادداشت شخصی | ❌ |
| ⏰ `set_reminder` · `list_reminders` | یادآوری در وقت تهران | ❌ |
| 🧠 `remember` · `forget_memory` | حافظه‌ی بلندمدت | ❌ |
| 📄 `create_text_file` | ساخت فایل متنی برای دانلود | ❌ |

> کارهای حساس سازنده (بن، پیام همگانی، پیام مستقیم) قبل از اجرا با ✅ و ❌ تأیید می‌شن.

</details>

<details>
<summary><h3>🧠 حافظه‌ی بلندمدت</h3></summary>

- کاربر می‌گه «یادت باشه گیاه‌خوارم» ← ربات ذخیره می‌کنه و تأیید می‌ده
- فقط چیزهایی ذخیره می‌شن که **صریح** خواسته شده
- هر کاربر حداکثر **۳۰ مورد** و هر مورد تا **۳۰۰ کاراکتر**
- رمز، شماره کارت و اطلاعات هویتی ذخیره نمی‌شه (این یه دستورالعمله، تضمین قطعی نیست)
- کنترل کامل با کاربره: `/memory` · `/memory off` · `/forget شماره` · `/forget all`

</details>

<details>
<summary><h3>🎟 توکن، اشتراک و پروفایل</h3></summary>

| | رایگان | اشتراک |
|---|:-:|:-:|
| توکن هر پنجره (۵ ساعته) | ۶ | ۳۰ |
| ساخت عکس در هفته | ۱ | ۱۰ |
| پلن‌ها | — | ماهانه و ۳ ماهه (در `PLANS`) |

- هر پیام AI یک توکن می‌خوره. پنجره از **اولین استفاده** حساب می‌شه، نه از نیمه‌شب.
- اگه ساخت عکس یا ترجمه شکست بخوره، توکن برمی‌گرده.
- **خرید:** `/buy` ← شماره کارت ← فرستادن رسید ← تأیید سازنده ← فعال شدن اشتراک.
- `/profile`: شناسه، پلن، توکن‌های الان، تعداد پیام‌ها و وضعیت حساب.
- سازنده نامحدود داره و می‌تونه به کاربرها توکن هدیه بده.

</details>

<details>
<summary><h3>🛡 امنیت و پنل مدیریت</h3></summary>

```
🛠 پنل مدیریت (فقط سازنده)
├── 👥 کاربران        لیست، مسدود/آزاد، پاک‌کردن تاریخچه، پیام مستقیم، هدیه‌ی توکن
├── 📊 آمار           کاربرها، فعال امروز، پیام‌ها، رضایت از جواب‌ها
├── 📢 پیام همگانی    ارسال به همه‌ی کاربرهای غیرمسدود (با تأیید)
├── ✏️ پرامپت         تغییر پرامپت سیستم (reset برای برگشت)
├── 🧠 تغییر مدل      لیست مدل‌ها با کاما
├── 🔌 انتخاب API     خودکار / سرویس مشخص / سخت‌گیرانه
├── 🎛 امکانات        روشن/خاموش کل ربات و هر قابلیت
├── 💳 رسیدهای خرید  تأیید یا رد
└── 💾 بک‌آپ          دستی، و خودکار هر ۲۴ ساعت برای سازنده
```

- **محدودیت سرعت:** هر کاربر حداکثر ۸ پیام در دقیقه
- **عضویت اجباری کانال** (اختیاری)
- **لاگ زنده:** خطاها و کارهای مهم توی چت سازنده ثبت می‌شن

</details>

---

<h2 align="center">📸 نمایش</h2>

<p align="center">کارت‌هایی که ربات واقعاً می‌سازه، با همون پس‌زمینه‌ها از پوشه‌ی <code>assets/</code>:</p>

<table>
<tr>
<td align="center" width="50%"><img src="assets/card_tokens.png" alt="کارت توکن" /><br/><sub><b>🎟 کارت توکن</b> · /tokens</sub></td>
<td align="center" width="50%"><img src="assets/card_help.png" alt="کارت راهنما" /><br/><sub><b>📘 کارت راهنما</b> · /help</sub></td>
</tr>
<tr>
<td align="center" width="50%"><img src="assets/card_weather.png" alt="کارت آب‌وهوا" /><br/><sub><b>🌦 کارت آب‌وهوا</b> · بعد از سؤال آب‌وهوا</sub></td>
<td align="center" width="50%"><img src="assets/card_subscription.png" alt="کارت اشتراک" /><br/><sub><b>⭐ کارت اشتراک</b> · /buy</sub></td>
</tr>
</table>

<details>
<summary><b>🔀 مسیر یک پیام</b></summary>

```mermaid
flowchart LR
    U["👤 کاربر"] --> B{"🤖 ربات"}
    B -->|متن| AI["🧠 مدل AI"]
    AI <-->|ابزار| T["🛠 ابزارها"]
    AI --> R["💬 جواب استریم‌شده"]
    B -->|عکس| V["🖼 تحلیل یا ✨ بهتر کردن"]
    B -->|PDF یا فایل| D["📄 خلاصه"]
    B -->|صدا| W["🎙 تبدیل به متن"]
    B -->|/pdf| P["🧾 ساخت PDF"]
```

</details>

---

<h2 align="center">🚀 راه‌اندازی در ۳ قدم</h2>

<table>
<tr>
<td align="center" width="33%"><h3>1️⃣</h3><b>نصب پکیج‌ها</b><br/><br/><code>pip install -r requirements.txt</code></td>
<td align="center" width="33%"><h3>2️⃣</h3><b>تنظیمات</b><br/><br/><code>cp .env.example .env</code><br/><sub>حداقل BOT_TOKEN، ADMIN_ID و یه کلید AI</sub></td>
<td align="center" width="33%"><h3>3️⃣</h3><b>اجرا</b><br/><br/><code>python main.py</code><br/><sub>بعد توی پیوی ربات <code>/admin</code> بزن</sub></td>
</tr>
</table>

> [!TIP]
> برای حالت اینلاین (`@botname`)، توی BotFather دستور `/setinline` رو برای ربات فعال کن.

---

<h2 align="center">💬 دستورها</h2>

| دستور | کاربر | کار |
|---|:-:|---|
| `/start` | 👤 | منوی اصلی؛ هر بار تم عوض می‌شه |
| `/help` | 👤 | راهنما با کارت تصویری |
| `/profile` | 👤 | پروفایل: پلن، توکن، تعداد پیام‌ها و وضعیت |
| `/tokens` | 👤 | توکن‌های الان و زمان شارژ بعدی |
| `/buy` · `/cancel` | 👤 | خرید اشتراک و لغو ارسال رسید (توی پیوی) |
| `/image توضیح` | 👤 | ساخت عکس |
| `/enhance` | 👤 | بهتر کردن عکس |
| `/translate [زبان]` | 👤 | ترجمه‌ی پیام ریپلای‌شده |
| `/quiz موضوع` · `/endquiz` | 👤 | معلم خصوصی و پایان آن |
| `/task هدف` | 👤 | کار خودکار چندمرحله‌ای |
| `/prices` | 👤 | نرخ ارز و طلا |
| `/pdf` · `/done` · `/cancel` | 👤 | ساخت PDF از چند عکس (توی پیوی) |
| `/memory` · `on` · `off` | 👤 | حافظه‌ی بلندمدت (توی پیوی) |
| `/forget شماره` · `all` | 👤 | پاک‌کردن حافظه (توی پیوی) |
| `/reset` | 👤 | پاک‌کردن گفتگو |
| `/admin` | 👑 | پنل مدیریت |
| `/stats` | 👑 | آمار کلی |

<details>
<summary><b>👥 استفاده توی گروه</b></summary>

ربات فقط در این دو حالت جواب می‌ده:
- **منشنش کنی:** `@botname سلام`
- **روی پیامش ریپلای بزنی**

</details>

---

<h2 align="center">⚙️ تنظیمات</h2>

<details open>
<summary><h3>🔑 کلیدها و سرویس‌ها</h3></summary>

| متغیر | الزامی | توضیح |
|---|:-:|---|
| `BOT_TOKEN` | ✅ | توکن ربات از [@BotFather](https://t.me/BotFather) |
| `ADMIN_ID` | ✅ | آیدی عددی تلگرام سازنده (از [@userinfobot](https://t.me/userinfobot)) |
| `AI_API_KEY` / `AI_API_KEYS` | ✅ | کلید سرویس اصلی؛ چند کلید با کاما برای چرخش |
| `AI_BASE_URL` · `AI_MODEL` | ➖ | آدرس سرویس سازگار با OpenAI و مدل‌ها با کاما |
| `CF_ACCOUNT_ID` · `CF_API_KEYS` · `CF_MODELS` · `CF_VISION_MODEL` | ➖ | Cloudflare Workers AI |
| `XAI_API_KEYS` · `XAI_MODELS` · `XAI_VISION_MODEL` | ➖ | گروک (xAI) |
| `GROQ_API_KEYS` · `GROQ_MODELS` · `GROQ_VISION_MODEL` | ➖ | Groq |
| `GROQ_TRANSCRIBE_MODEL` | ➖ | مدل Whisper برای پیام صوتی (پیش‌فرض `whisper-large-v3-turbo`) |
| `OPENROUTER_API_KEYS` · `OPENROUTER_MODELS` · `OPENROUTER_VISION_MODEL` | ➖ | OpenRouter (اسم دقیق مدل، بدون `:free`) |
| `SEARCH_API_KEY` | ➖ | کلید Tavily برای جستجوی وب |
| `PRICE_API_URL` | ➖ | منبع نرخ ارز و طلا؛ پیش‌فرض `https://open.er-api.com/v6/latest/USD` |

</details>

<details>
<summary><h3>🎟 توکن، اشتراک و هزینه‌ها</h3></summary>

| متغیر | پیش‌فرض | توضیح |
|---|:-:|---|
| `DAILY_CREDITS` | `6` | توکن هر پنجره برای کاربر رایگان |
| `CREDIT_WINDOW_HOURS` | `5` | طول پنجره‌ی شارژ توکن |
| `SUB_CREDITS_PER_WINDOW` | `30` | توکن هر پنجره برای مشترک |
| `SUB_IMAGE_WEEKLY_LIMIT` | `10` | سقف عکس هفتگی مشترک |
| `IMAGE_TOKEN_COST` · `IMAGE_WEEKLY_LIMIT` | `5` · `1` | هزینه‌ی هر عکس و سقف هفتگی رایگان |
| `ENHANCE_TOKEN_COST` | `2` | هزینه‌ی `/enhance` |
| `IMAGE_MODEL_XAI` · `IMAGE_MODEL_CF` | — | مدل ساخت عکس برای گروک و Cloudflare |
| `CARD_NUMBER` · `CARD_OWNER` | — | شماره کارت و نام صاحبش؛ خالی باشه، خرید بسته‌ست |

</details>

<details>
<summary><h3>🎨 ظاهر، دیتابیس و کانال</h3></summary>

| متغیر | پیش‌فرض | توضیح |
|---|:-:|---|
| `DB_PATH` | `bot.db` | مسیر دیتابیس SQLite (روی Railway: `/data/bot.db`) |
| `BANNER` | `banner.png` | بنر منوی ربات |
| `BANNER_FONT` | `fonts/Vazirmatn-Bold.ttf` | فونت فارسی |
| `NASTALIQ_FONT` | `fonts/NotoNastaliqUrdu-Regular.ttf` | فونت نستعلیق برای عنوان کارت‌ها |
| `TOKENS_CARD_BG` · `HELP_CARD_BG` · `WEATHER_CARD_BG` · `SUB_CARD_BG` | `assets/…` | پس‌زمینه‌ی کارت‌ها |
| `FORCE_CHANNEL` | — | کانال اجباری مثل `@mychannel`؛ ربات باید توش ادمین باشه |
| `LOG_CHAT_ID` | پیوی سازنده | چت مقصد لاگ زنده |

</details>

---

<h2 align="center">☁️ دیپلوی روی Railway</h2>

1. پروژه رو توی یه ریپوی GitHub بذار. فایل `.env` رو آپلود نکن (`.gitignore` این کار رو می‌کنه).
2. توی Railway: **New Project ← Deploy from GitHub repo**.
3. توی **Variables** متغیرها رو اضافه کن. مهم‌ترین‌ش: `DB_PATH=/data/bot.db`.
4. یه **Volume** با mount path برابر `/data` بساز تا دیتابیس با هر دیپلوی پاک نشه.
5. **Replicas** رو روی `1` بذار؛ ربات با polling کار می‌کنه و بیشتر از یه نسخه تداخل می‌سازه.
6. پوشه‌های `fonts/` و `assets/` باید توی ریپو باشن.

> [!IMPORTANT]
> - `nixpacks.toml` کتابخونه‌ی `libraqm0` رو موقع build نصب می‌کنه. بعد از تغییرش **Redeploy** بزن، نه فقط Restart.
> - بعد از اضافه شدن `pypdf` به `requirements.txt` هم یه بار Redeploy بزن تا خلاصه‌ی PDF کار کنه.
> - اگه روی Railway مقدار قدیمی `DAILY_CREDITS` یا `IMAGE_WEEKLY_LIMIT` ست شده، پیش‌فرض‌های جدید رو بازنویسی می‌کنه. پاکشون کن یا به‌روزشون کن.

---

<h2 align="center">🗂 ساختار پروژه</h2>

```
nobody-bot/
├── main.py              # ربات، پنل، کارت‌ها، حلقه‌ی ایجنت و هندلرها
├── tools.py             # ابزارها، آب‌وهوا، نرخ‌ها، تاریخ شمسی، ویکی، یادداشت، حافظه
├── requirements.txt     # پکیج‌ها
├── .env.example         # نمونه‌ی تنظیمات
├── railway.toml         # اجرا و restart خودکار روی Railway
├── nixpacks.toml        # پکیج سیستمی برای build (libraqm)
├── banner.png · .svg    # بنر منو
├── assets/              # پس‌زمینه‌ی کارت‌ها (.png)
└── fonts/               # Vazirmatn-Bold.ttf و NotoNastaliqUrdu-Regular.ttf
```

---

<h2 align="center">🔒 امنیت</h2>

- کلیدها و توکن‌ها **فقط** توی `.env` یا Variables سرویس باشن؛ هرگز توی کد یا گیت.
- اگه کلیدی لو رفت، فوراً لغوش کن و یکی جدید بساز.
- پنل و دستورهای سازنده فقط با `ADMIN_ID` قابل دسترسی‌ان.
- رسیدهای خرید و شماره کارت فقط برای سازنده فرستاده می‌شن و تأیید دستی‌ان.

---

<h2 align="center">📝 یادداشت‌های فنی</h2>

- دیتابیس SQLite با حالت **WAL** کار می‌کنه؛ کنار `bot.db` فایل‌های `-wal` و `-shm` می‌بینی. این طبیعیه، پاکشون نکن.
- عضویت کانال ۲ دقیقه و تنظیمات ۵ ثانیه کش می‌شن.
- نرخ ارز از API عمومی و نرخ جهانی گرفته می‌شه، نه دلار آزاد تهران. قیمت طلا تخمینیه.
- حالت معلم خصوصی و مرحله‌ی ارسال رسید و PDF توی حافظه‌ی ربات هستن؛ بعد از ری‌استارت، کاربر باید دوباره شروع کنه. رسیدهای ثبت‌شده از بین نمی‌رن.
- فایل‌های PDF و متنی: حداکثر ۱۰ مگابایت، ۲۰۰ صفحه‌ی اول PDF و ۳۰ هزار کاراکتر. PDF اسکن‌شده (بدون متن) پشتیبانی نمی‌شه.
- ساخت عکس و تبدیل پرامپت به انگلیسی به مدل‌های خارجی وابسته‌ان؛ اگه سرویسی تغییر کرد، `IMAGE_MODEL_*` رو عوض کن.

---

<h2 align="center">🗺 نقشه‌ی راه</h2>

- [x] گفتگو با چند سرویس AI و fallback خودکار
- [x] توکن در پنجره‌ی زمانی، اشتراک و رسید دستی
- [x] تحلیل عکس، خلاصه‌ی فایل، پیام صوتی، ترجمه و معلم خصوصی
- [x] حافظه‌ی بلندمدت و پروفایل کاربر
- [x] نرخ ارز و طلا، عکس به PDF
- [x] کارت‌های تصویری و تم‌های متغیر
- [ ] پرداخت خودکار (درگاه)
- [ ] OCR برای PDFهای اسکن‌شده
- [ ] حافظه‌ی مکالمه‌ی گروهی

---

<div align="center">

<br/>

ساخته‌شده با ❤️ و کمی بی‌حوصلگی توسط **nobody**

<sub>ایده یا باگ داری؟ یه Issue باز کن.</sub>

<br/>

</div>
