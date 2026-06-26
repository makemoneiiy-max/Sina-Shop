import requests
import sqlite3
import json
import time

# =========================
# CONFIG
# =========================

TOKEN = "8889097082:AAFRKhlonEdntKOoqii8lOTtn2Tge2zrtIw"
ADMIN_ID = 7178202912

URL = f"https://api.telegram.org/bot{TOKEN}"

# =========================
# DATABASE
# =========================

db = sqlite3.connect("nexrahbiusbot.db", check_same_thread=False)
cur = db.cursor()

# =========================
# TABLES
# =========================

cur.execute("""
CREATE TABLE IF NOT EXISTS users(
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    first_name TEXT,
    balance REAL DEFAULT 0,
    stars REAL DEFAULT 0,
    ref_by INTEGER,
    total_orders INTEGER DEFAULT 0,
    done_orders INTEGER DEFAULT 0,
    banned INTEGER DEFAULT 0,
    created_at TEXT
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS products(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT,
    description TEXT,
    price REAL,
    product_type TEXT DEFAULT 'single',
    bulk_prices TEXT DEFAULT NULL,
    style TEXT DEFAULT 'primary',
    emoji_id TEXT,
    active INTEGER DEFAULT 1,
    receiver_type TEXT DEFAULT 'none'
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS orders(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    product_id INTEGER,
    product_title TEXT,
    quantity INTEGER DEFAULT 1,
    status TEXT DEFAULT 'pending',
    price REAL,
    created_at TEXT
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS deposits(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    amount REAL,
    status TEXT DEFAULT 'pending',
    created_at TEXT
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS kyc(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    card_photo TEXT,
    national_photo TEXT,
    fullname TEXT,
    status TEXT DEFAULT 'pending',
    created_at TEXT
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS settings(
    key TEXT PRIMARY KEY,
    value TEXT
)
""")

cur.execute("""
CREATE TABLE IF NOT EXISTS forced_channels(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id TEXT,
    channel_title TEXT,
    channel_link TEXT
)
""")

try:
    cur.execute("ALTER TABLE products ADD COLUMN product_type TEXT DEFAULT 'single'")
except:
    pass
try:
    cur.execute("ALTER TABLE products ADD COLUMN bulk_prices TEXT DEFAULT NULL")
except:
    pass
try:
    cur.execute("ALTER TABLE orders ADD COLUMN quantity INTEGER DEFAULT 1")
except:
    pass
try:
    cur.execute("ALTER TABLE products ADD COLUMN receiver_type TEXT DEFAULT 'none'")
except:
    pass
try:
    cur.execute("ALTER TABLE users ADD COLUMN ref_rewarded INTEGER DEFAULT 0")
except:
    pass

db.commit()

# =========================
# MEMORY
# =========================

user_step = {}
kyc_temp = {}

# =========================
# SETTINGS HELPERS
# =========================

def get_setting(key):
    cur.execute("SELECT value FROM settings WHERE key=?", (key,))
    row = cur.fetchone()
    return row[0] if row else None

def set_setting(key, value):
    cur.execute(
        "INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)",
        (key, value)
    )
    db.commit()

# =========================
# SEND MESSAGE
# =========================

def send(chat_id, text, keyboard=None, photo=None):
    payload = {
        "chat_id": chat_id,
        "parse_mode": "HTML"
    }

    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}

    if photo:
        data_payload = {k: (json.dumps(v) if isinstance(v, dict) else v)
                        for k, v in payload.items()}
        data_payload["caption"] = text
        requests.post(URL + "/sendPhoto", data=data_payload)
    else:
        payload["text"] = text
        requests.post(URL + "/sendMessage", json=payload)

def answer_callback(callback_id, text="✅"):
    requests.post(URL + "/answerCallbackQuery", data={
        "callback_query_id": callback_id,
        "text": text
    })

# =========================
# BUTTON BUILDER (با استایل رنگی تلگرام)
# =========================

def btn(text, callback_data, style="primary", icon_custom_emoji_id=None):
    b = {
        "text": text,
        "callback_data": callback_data
    }
    if style in ("success", "danger", "primary"):
        b["style"] = style
    if icon_custom_emoji_id:
        b["icon_custom_emoji_id"] = icon_custom_emoji_id
    return b

# =========================
# USER HELPERS
# =========================

def get_user(uid):
    cur.execute("SELECT * FROM users WHERE user_id=?", (uid,))
    return cur.fetchone()

def ensure_user(user):
    uid = user["id"]
    username = user.get("username", "")
    first_name = user.get("first_name", "")
    cur.execute("""
        INSERT OR IGNORE INTO users(
            user_id, username, first_name,
            balance, stars, total_orders,
            done_orders, banned, created_at
        )
        VALUES(?,?,?,0,0,0,0,0,datetime('now'))
    """, (uid, username, first_name))
    db.commit()

def is_banned(uid):
    cur.execute("SELECT banned FROM users WHERE user_id=?", (uid,))
    row = cur.fetchone()
    return row and row[0] == 1

# =========================
# FORCED JOIN CHECK
# =========================

def check_forced_channels(chat_id):
    cur.execute("SELECT channel_id, channel_title, channel_link FROM forced_channels")
    channels = cur.fetchall()
    not_joined = []
    for ch_id, ch_title, ch_link in channels:
        try:
            resp = requests.get(URL + "/getChatMember", params={
                "chat_id": ch_id,
                "user_id": chat_id
            }, timeout=5).json()
            status = resp.get("result", {}).get("status", "left")
            if status in ("left", "kicked"):
                not_joined.append((ch_id, ch_title, ch_link))
        except:
            pass
    return not_joined

def send_join_required(chat_id, not_joined):
    keyboard = []
    for ch_id, ch_title, ch_link in not_joined:
        link = ch_link if ch_link else f"https://t.me/{ch_id.lstrip('@')}"
        keyboard.append([{"text": f"📢 {ch_title or ch_id}", "url": link}])
    keyboard.append([btn("✅ عضو شدم، بررسی کن", "check_join", "success", "5913770259755572521")])
    send(chat_id, """
⚠️ <b>عضویت اجباری</b>

برای ورود به ربات باید در کانال‌های زیر عضو باشی:
""", keyboard)


# =========================
# START - منوی اصلی
# =========================

def start(chat_id):
    not_joined = check_forced_channels(chat_id)
    if not_joined:
        send_join_required(chat_id, not_joined)
        return

    try_confirm_referral_reward(chat_id)

    shop_name = get_setting("shop_name") or "𝗦𝗶𝗻𝗮𝗚𝘂𝗮𝗿𝗱"

    keyboard = [
        [
            btn("خدمات", "products", "primary", "5938517659451658781")
        ],
        [
            btn("حساب کاربری", "profile", "success", "5830223696920318502"),
            btn("شارژ کیف پول", "deposit", "success", "5913489175620886311")
        ],
        [
            btn("دعوت از دوستان", "ref", "success", "6258234230396949553"),
            btn("تاریخچه سفارشات", "orders", "success", "5911315831974796908")
        ],
        [
            btn("خرید و فروش رمز ارز", "exchange", "primary", "5913489175620886311")
        ],
        [
            btn("پیگیری سفارش", "track", "danger", "5938483969728188084")
        ],
        [
            btn("پشتیبانی", "support", "danger", "5938359183748370657")
        ]
    ]

    text = f"""
🏬 <b>{shop_name}</b>

👋 سلام! به ربات ما خوش اومدی.
یکی از گزینه‌های زیر رو انتخاب کن:
"""

    send(chat_id, text, keyboard)

# =========================
# EXCHANGE - خرید و فروش ارز
# =========================

def exchange_menu(chat_id):
    send(chat_id, """
💱 <b>خرید و فروش ارز</b>

لطفاً نوع درخواست خودت رو انتخاب کن:
""", [
        [
            btn("🟢 خرید ارز", "exchange_buy", "success", "5913770259755572521"),
            btn("🔴 فروش ارز", "exchange_sell", "danger", "5911438448996131018")
        ],
        [btn("🔙 بازگشت به منو", "home", "primary", "5911014767652249510")]
    ])

def exchange_buy_menu(chat_id):
    exchange_admin = get_setting("exchange_admin") or "@admin"
    send(chat_id, f"""
🟢 <b>خرید ارز</b>

برای خرید ارز با ادمین در ارتباط باشید:
👤 {exchange_admin}

⏰ ساعت پاسخ‌گویی: ۹ صبح تا ۱۱ شب
""", [
        [btn("🔙 بازگشت", "exchange", "primary", "5911014767652249510")]
    ])

def exchange_sell_menu(chat_id):
    exchange_admin = get_setting("exchange_admin") or "@admin"
    send(chat_id, f"""
🔴 <b>فروش ارز</b>

برای فروش ارز با ادمین در ارتباط باشید:
👤 {exchange_admin}

⏰ ساعت پاسخ‌گویی: ۹ صبح تا ۱۱ شب
""", [
        [btn("🔙 بازگشت", "exchange", "primary", "5911014767652249510")]
    ])

# =========================
# PROFILE
# =========================

def profile(chat_id):
    cur.execute("""
        SELECT username, first_name, balance, stars,
               total_orders, done_orders, created_at
        FROM users WHERE user_id=?
    """, (chat_id,))
    row = cur.fetchone()

    if not row:
        send(chat_id, "❌ اطلاعات کاربری یافت نشد")
        return

    username, first_name, balance, stars, total_orders, done_orders, created_at = row

    cur.execute("SELECT status FROM kyc WHERE user_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
    kyc_row = cur.fetchone()
    kyc_status = "❌ تایید نشده"
    if kyc_row:
        if kyc_row[0] == "approved":
            kyc_status = "✅ تایید شده"
        elif kyc_row[0] == "pending":
            kyc_status = "⏳ در انتظار بررسی"
        elif kyc_row[0] == "rejected":
            kyc_status = "❌ رد شده"

    text = f"""
👤 <b>پروفایل کاربری</b>

🆔 شناسه: <code>{chat_id}</code>
📛 نام: {first_name}
🔗 یوزرنیم: @{username if username else 'ندارد'}

💳 موجودی کیف پول: <b>{balance:,.0f} تومان</b>
⭐ ستاره‌های جمع‌شده: {stars}

📦 مجموع سفارشات: {total_orders}
✅ سفارشات تکمیل‌شده: {done_orders}

🪪 وضعیت احراز هویت: {kyc_status}
📅 تاریخ ثبت‌نام: {created_at}
"""

    keyboard = [
        [btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]
    ]
    send(chat_id, text, keyboard)

# =========================
# PRODUCTS MENU
# =========================

def products_menu(chat_id):
    cur.execute("""
        SELECT id, title, price, style, emoji_id, description, product_type, bulk_prices
        FROM products WHERE active=1
    """)
    rows = cur.fetchall()

    if not rows:
        send(chat_id, "😕 در حال حاضر محصولی موجود نیست", [
            [btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]
        ])
        return

    keyboard = []
    for row in rows:
        pid, title, price, style, emoji, desc, ptype, bulk = row
        style = style or "primary"
        ptype = ptype or "single"
        if ptype == "bulk":
            label = f"{title} | عمده"
        else:
            label = f"{title} | {price:,.0f} تومان"
        keyboard.append([
            btn(label, f"product_{pid}", style, emoji)
        ])

    keyboard.append([
        btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")
    ])

    shop_name = get_setting("shop_name") or "فروشگاه"
    send(chat_id, f"🛒 <b>محصولات {shop_name}</b>\n\nیه محصول رو انتخاب کن:", keyboard)

# =========================
# BUY PRODUCT
# =========================

def buy_product(chat_id, product_id):
    cur.execute("""
        SELECT id, title, price, description, product_type, bulk_prices
        FROM products WHERE id=? AND active=1
    """, (product_id,))
    p = cur.fetchone()

    if not p:
        send(chat_id, "❌ محصول یافت نشد یا غیرفعال است")
        return

    pid, title, price, description, ptype, bulk_prices = p
    ptype = ptype or "single"

    if ptype == "bulk":
        bulk_list = []
        if bulk_prices:
            try:
                bulk_list = json.loads(bulk_prices)
            except:
                pass

        price_text = ""
        if bulk_list:
            price_text = "\n\n📊 <b>جدول قیمت‌گذاری:</b>\n"
            for item in bulk_list:
                price_text += f"  • {item['qty']} عدد ← {item['price']:,.0f} تومان\n"
        
        text = f"""
🛒 <b>{title}</b>

{description or ''}
{price_text}

📦 تعداد مورد نظر خود را وارد کنید:
"""
        send(chat_id, text, [
            [btn("❌ انصراف", "products", "danger", "5911438448996131018")]
        ])
        user_step[chat_id] = {"step": "buy_bulk_qty", "pid": pid, "title": title, "bulk_list": bulk_list}

    else:
        text = f"""
🛒 <b>{title}</b>

{description or ''}

💰 قیمت: <b>{price:,.0f} تومان</b>

آیا تأیید می‌کنی؟
"""
        keyboard = [
            [
                btn("✅ تأیید و خرید", f"confirm_buy_{pid}", "success", "5913770259755572521"),
                btn("🎟 کد تخفیف دارم", f"coupon_buy_{pid}", "primary", "5913489175620886311")
            ],
            [btn("❌ انصراف", "products", "danger", "5911438448996131018")]
        ]
        send(chat_id, text, keyboard)

def handle_bulk_qty(chat_id, text_input):
    step = user_step.get(chat_id)
    if not isinstance(step, dict) or step.get("step") != "buy_bulk_qty":
        return False

    try:
        qty = int(text_input.strip())
        if qty <= 0:
            raise ValueError
    except:
        send(chat_id, "❌ تعداد اشتباه است. یک عدد صحیح وارد کنید:")
        return True

    pid = step["pid"]
    title = step["title"]
    bulk_list = step.get("bulk_list", [])

    unit_price = None
    if bulk_list:
        for item in sorted(bulk_list, key=lambda x: x["qty"], reverse=True):
            if qty >= item["qty"]:
                unit_price = item["price"]
                break
        if unit_price is None:
            unit_price = bulk_list[0]["price"] if bulk_list else 0
    
    if unit_price is None:
        send(chat_id, "❌ قیمت‌گذاری تعریف نشده")
        user_step.pop(chat_id, None)
        return True

    total_price = unit_price * qty

    text = f"""
🛒 <b>{title}</b>

📦 تعداد: <b>{qty} عدد</b>
💰 قیمت واحد: <b>{unit_price:,.0f} تومان</b>
💵 مبلغ کل: <b>{total_price:,.0f} تومان</b>

آیا تأیید می‌کنی؟
"""
    user_step[chat_id] = {
        "step": "buy_bulk_confirm",
        "pid": pid,
        "title": title,
        "qty": qty,
        "unit_price": unit_price,
        "total_price": total_price
    }
    send(chat_id, text, [
        [
            btn("✅ تأیید خرید", f"confirm_bulk_buy", "success", "5913770259755572521"),
            btn("❌ انصراف", "products", "danger", "5911438448996131018")
        ]
    ])
    return True

def confirm_bulk_buy_action(chat_id):
    step = user_step.get(chat_id)
    if not isinstance(step, dict) or step.get("step") != "buy_bulk_confirm":
        return

    pid = step["pid"]
    title = step["title"]
    qty = step["qty"]
    total_price = step["total_price"]
    unit_price = step["unit_price"]

    _do_purchase(chat_id, pid, title, total_price, qty)
    user_step.pop(chat_id, None)

def confirm_buy(chat_id, product_id):
    cur.execute("""
        SELECT id, title, price FROM products WHERE id=? AND active=1
    """, (product_id,))
    p = cur.fetchone()
    if not p:
        send(chat_id, "❌ محصول یافت نشد")
        return

    pid, title, price = p

    require_kyc = get_setting("require_kyc") or "0"
    if require_kyc == "1":
        cur.execute("SELECT status FROM kyc WHERE user_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        kyc_row = cur.fetchone()
        if not kyc_row or kyc_row[0] != "approved":
            send(chat_id, """
⚠️ <b>احراز هویت الزامی است</b>

برای خرید ابتدا باید احراز هویت انجام بدی.
""", [[btn("🪪 شروع احراز هویت", "kyc_start", "success", "5913378455658962262")]])
            return

    _do_purchase(chat_id, pid, title, price, 1)

def apply_coupon(code, original_price):
    cur.execute("""
        SELECT id, discount_type, discount_value, max_uses, used_count, active
        FROM coupons WHERE code=?
    """, (code.strip().upper(),))
    row = cur.fetchone()
    if not row:
        return None, 0, "❌ کد تخفیف معتبر نیست"
    cid, dtype, dval, max_uses, used, active = row
    if not active:
        return None, 0, "❌ این کد منقضی شده"
    if used >= max_uses:
        return None, 0, "❌ ظرفیت این کد تمام شده"
    if dtype == "percent":
        discount = original_price * (dval / 100)
        final = original_price - discount
        msg = f"🎟 تخفیف {dval:.0f}٪ اعمال شد"
    else:
        discount = min(dval, original_price)
        final = original_price - discount
        msg = f"🎟 تخفیف {dval:,.0f} تومانی اعمال شد"
    return final, cid, msg

def use_coupon(cid):
    cur.execute("UPDATE coupons SET used_count = used_count + 1 WHERE id=?", (cid,))
    db.commit()

def _do_purchase(chat_id, pid, title, total_price, qty):
    require_kyc = get_setting("require_kyc") or "0"
    if require_kyc == "1":
        cur.execute("SELECT status FROM kyc WHERE user_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        kyc_row = cur.fetchone()
        if not kyc_row or kyc_row[0] != "approved":
            send(chat_id, """
⚠️ <b>احراز هویت الزامی است</b>

برای خرید ابتدا باید احراز هویت انجام بدی.
""", [[btn("🪪 شروع احراز هویت", "kyc_start", "success", "5913378455658962262")]])
            return

    cur.execute("SELECT balance FROM users WHERE user_id=?", (chat_id,))
    bal_row = cur.fetchone()
    if not bal_row:
        send(chat_id, "❌ خطا در دریافت اطلاعات کاربر")
        return

    balance = bal_row[0]

    if balance < total_price:
        send(chat_id, f"""
❌ <b>موجودی کافی نیست</b>

💳 موجودی فعلی: {balance:,.0f} تومان
💸 مبلغ مورد نیاز: {total_price:,.0f} تومان
⚠️ کسری: {total_price - balance:,.0f} تومان
""", [[btn("💳 شارژ کیف پول", "deposit", "success", "5913489175620886311")]])
        return

    cur.execute("SELECT receiver_type FROM products WHERE id=?", (pid,))
    prow = cur.fetchone()
    receiver_type = (prow[0] if prow and prow[0] else "none") or "none"

    if receiver_type == "id":
        user_step[chat_id] = {
            "step": "purchase_receiver_id",
            "pid": pid, "title": title,
            "total_price": total_price, "qty": qty,
            "balance": balance
        }
        send(chat_id, f"""
🛒 <b>{title}</b>

📨 لطفاً <b>آیدی تلگرام</b> دریافت‌کننده را وارد کن:
<i>(مثال: @username یا آیدی عددی)</i>
""", [[btn("❌ انصراف", "products", "danger", "5911438448996131018")]])
        return

    elif receiver_type == "wallet":
        user_step[chat_id] = {
            "step": "purchase_receiver_wallet",
            "pid": pid, "title": title,
            "total_price": total_price, "qty": qty,
            "balance": balance
        }
        send(chat_id, f"""
🛒 <b>{title}</b>

💳 لطفاً <b>آدرس ولت</b> دریافت‌کننده را وارد کن:
""", [[btn("❌ انصراف", "products", "danger", "5911438448996131018")]])
        return

    _finalize_purchase(chat_id, pid, title, total_price, qty, balance, receiver_info=None)


def _finalize_purchase(chat_id, pid, title, total_price, qty, balance, receiver_info):
    cur.execute("""
        UPDATE users SET balance = balance - ?, total_orders = total_orders + 1,
        done_orders = done_orders + 1 WHERE user_id=?
    """, (total_price, chat_id))

    cur.execute("""
        INSERT INTO orders(user_id, product_id, product_title, quantity, status, price, created_at)
        VALUES(?,?,?,?,'confirmed',?,datetime('now'))
    """, (chat_id, pid, title, qty, total_price))
    db.commit()

    order_id = cur.lastrowid

    cur.execute("SELECT username FROM users WHERE user_id=?", (chat_id,))
    urow = cur.fetchone()
    uname = urow[0] if urow and urow[0] else None

    receiver_line = f"\n📨 دریافت‌کننده: <code>{receiver_info}</code>" if receiver_info else ""
    send(chat_id, f"""
✅ <b>خرید موفق بود!</b>

🛒 محصول: <b>{title}</b>
📦 تعداد: {qty} عدد
💰 مبلغ پرداختی: <b>{total_price:,.0f} تومان</b>
🆔 کد سفارش: <code>#{order_id}</code>{receiver_line}

💳 موجودی باقی‌مانده: {balance - total_price:,.0f} تومان
""", [[btn("🔙 بازگشت به منو", "home", "primary", "5911014767652249510")]])

    receiver_admin_line = f"\n📨 دریافت‌کننده: <code>{receiver_info}</code>" if receiver_info else ""
    admin_order_text = f"""
📦 <b>سفارش جدید ثبت شد</b>

🆔 آیدی کاربر: <code>{chat_id}</code>
👤 یوزرنیم: {('@' + uname) if uname else '➖'}
🛒 محصول: {title}
📊 تعداد: {qty} عدد
💰 مبلغ: {total_price:,.0f} تومان
✅ وضعیت: تأیید خودکار{receiver_admin_line}
"""
    send(ADMIN_ID, admin_order_text)

    def censor(val):
        val = str(val)
        if len(val) <= 4:
            return "*" * len(val)
        return val[:2] + "*" * (len(val) - 4) + val[-2:]

    censored_id = censor(chat_id)
    censored_uname = ("@" + censor(uname)) if uname else "***"

    channel_order_text = f"""
📦 <b>سفارش جدید</b>

🛒 محصول: {title}
📊 تعداد: {qty} عدد
💰 مبلغ: {total_price:,.0f} تومان
👤 آیدی: <code>{censored_id}</code>
🔖 یوزرنیم: {censored_uname}
"""
    send_order_to_channel(channel_order_text)

# =========================
# SEND ORDER TO CHANNEL
# =========================

def send_order_to_channel(text):
    channel = get_setting("order_channel")
    if not channel:
        return
    try:
        requests.post(URL + "/sendMessage", data={
            "chat_id": channel,
            "text": text,
            "parse_mode": "HTML"
        })
    except:
        pass

# =========================
# ORDERS MENU
# =========================

def orders_menu(chat_id):
    cur.execute("""
        SELECT id, product_title, quantity, status, price, created_at
        FROM orders WHERE user_id=?
        ORDER BY id DESC LIMIT 10
    """, (chat_id,))
    rows = cur.fetchall()

    if not rows:
        send(chat_id, "📦 هنوز هیچ سفارشی ثبت نکردی", [
            [btn("🛒 رفتن به محصولات", "products", "primary", "5913770259755572521")],
            [btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]
        ])
        return

    text = "📋 <b>تاریخچه سفارشات شما:</b>\n\n"
    for r in rows:
        oid, ptitle, qty, status, price, created = r
        qty = qty or 1
        status_emoji = {"pending": "⏳", "confirmed": "✅", "rejected": "❌", "done": "🎉"}.get(status, "❓")
        qty_text = f" x{qty}" if qty > 1 else ""
        text += f"{status_emoji} <b>#{oid}</b> | {ptitle}{qty_text} | {price:,.0f} ت\n"
        text += f"   📅 {created}\n\n"

    keyboard = [
        [btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]
    ]
    send(chat_id, text, keyboard)

def track_order(chat_id):
    send(chat_id, "🔎 کد سفارش خود را وارد کن (مثال: 42):")
    user_step[chat_id] = "track_order"

# =========================
# DEPOSIT - شارژ کیف پول
# =========================

def deposit_menu(chat_id):
    card = get_setting("card_number") or "تنظیم نشده"
    card_owner = get_setting("card_owner") or ""
    shop_name = get_setting("shop_name") or "شاپ"

    text = f"""
💳 <b>شارژ کیف پول - پرداخت ریالی</b>

💳 شماره کارت واریز:
<code>{card}</code>
👤 به نام: {card_owner}

⚠️ <b>نکات مهم:</b>
• مبلغ دقیق را واریز کنید
• تصویر رسید واریز را ارسال کنید
• بعد از تأیید ادمین، موجودی شما افزایش می‌یابد

━━━━━━━━━━━━━
مبلغ مورد نظر را (تومان) وارد کن:
"""
    send(chat_id, text, [
        [btn("❌ انصراف", "home", "danger", "5911438448996131018")]
    ])
    user_step[chat_id] = "deposit_amount"

def handle_deposit_amount(chat_id, text):
    try:
        amount = float(text.replace(",", "").strip())
        if amount <= 0:
            raise ValueError
    except:
        send(chat_id, "❌ مبلغ وارد شده معتبر نیست. دوباره امتحان کن:")
        return

    if amount >= 500000:
        cur.execute("SELECT status FROM kyc WHERE user_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
        kyc_row = cur.fetchone()
        if not kyc_row or kyc_row[0] != "approved":
            kyc_admin = get_setting("kyc_admin_id") or "@admin"
            send(chat_id, f"""
⚠️ <b>احراز هویت الزامی است</b>

برای واریز بالای ۵۰۰,۰۰۰ تومان، باید ابتدا احراز هویت داشته باشی.

📩 برای احراز هویت با ادمین تماس بگیر:
{kyc_admin}
""", [
                [btn("🪪 شروع احراز هویت", "kyc_start", "success", "5913378455658962262")],
                [btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)
            return

    user_step[chat_id] = {"step": "deposit_photo", "amount": amount}
    send(chat_id, f"""
💰 مبلغ انتخابی: <b>{amount:,.0f} تومان</b>

حالا <b>تصویر رسید</b> واریز را ارسال کن:
""")

def handle_deposit_photo(chat_id, photo_id, amount):
    cur.execute("""
        INSERT INTO deposits(user_id, amount, status, created_at)
        VALUES(?,?,'pending',datetime('now'))
    """, (chat_id, amount))
    db.commit()
    dep_id = cur.lastrowid

    send(chat_id, f"""
⏳ <b>درخواست شارژ ثبت شد</b>

💰 مبلغ: {amount:,.0f} تومان
🆔 شماره درخواست: #{dep_id}

منتظر تأیید ادمین باش...
""", [[btn("🔙 بازگشت به منو", "home", "primary", "5911014767652249510")]])

    caption = f"""
💰 <b>درخواست شارژ #{dep_id}</b>

👤 کاربر: {chat_id}
💵 مبلغ: {amount:,.0f} تومان
"""
    requests.post(URL + "/sendPhoto", data={
        "chat_id": ADMIN_ID,
        "photo": photo_id,
        "caption": caption,
        "parse_mode": "HTML",
        "reply_markup": json.dumps({
            "inline_keyboard": [
                [
                    btn(f"✅ تأیید #{dep_id}", f"admin_dep_ok_{dep_id}_{chat_id}_{int(amount)}", "success", "5913770259755572521"),
                    btn(f"❌ رد #{dep_id}", f"admin_dep_no_{dep_id}_{chat_id}", "danger", "5911438448996131018")
                ]
            ]
        }, ensure_ascii=False)
    })

    user_step.pop(chat_id, None)

# =========================
# KYC - احراز هویت
# =========================

def kyc_start(chat_id):
    cur.execute("SELECT status FROM kyc WHERE user_id=? ORDER BY id DESC LIMIT 1", (chat_id,))
    row = cur.fetchone()

    if row:
        if row[0] == "pending":
            send(chat_id, "⏳ درخواست قبلی شما هنوز در حال بررسی است")
            return
        if row[0] == "approved":
            send(chat_id, "✅ احراز هویت شما قبلاً تأیید شده است")
            return

    send(chat_id, """
🪪 <b>احراز هویت</b>

برای خرید ریالی باید هویتت رو تأیید کنی.

📸 <b>مرحله ۱:</b>
عکس <b>کارت بانکی و کارت ملی کنار هم</b> را ارسال کن.

⚠️ نکته: عکس باید واضح و خوانا باشه
""", [[btn("❌ انصراف", "home", "danger", "5911438448996131018")]])

    kyc_temp[chat_id] = {}
    user_step[chat_id] = {"step": "kyc_cards_photo"}

def handle_kyc_photo(chat_id, photo_id):
    step = user_step.get(chat_id)
    if not isinstance(step, dict):
        return

    if step.get("step") == "kyc_cards_photo":
        kyc_temp[chat_id]["cards_photo"] = photo_id
        user_step[chat_id] = {"step": "kyc_name"}
        send(chat_id, """
✅ عکس دریافت شد.

📝 <b>مرحله ۲:</b>
نام و نام خانوادگی صاحب کارت را بنویس:
""")

def handle_kyc_name(chat_id, text):
    kyc_temp[chat_id]["name"] = text
    cards_photo = kyc_temp[chat_id].get("cards_photo", "")

    cur.execute("""
        INSERT INTO kyc(user_id, card_photo, national_photo, fullname, status, created_at)
        VALUES(?,?,?,?,'pending',datetime('now'))
    """, (chat_id, cards_photo, "", text))
    db.commit()
    kyc_id = cur.lastrowid

    send(chat_id, f"""
⏳ <b>درخواست احراز هویت ثبت شد</b>

👤 نام: {text}
🆔 شماره: #{kyc_id}

منتظر بررسی ادمین باش...
""", [[btn("🔙 بازگشت به منو", "home", "primary", "5911014767652249510")]])

    requests.post(URL + "/sendPhoto", data={
        "chat_id": ADMIN_ID,
        "photo": cards_photo,
        "caption": f"""
🪪 <b>احراز هویت جدید #{kyc_id}</b>

👤 کاربر: {chat_id}
📛 نام: {text}
""",
        "parse_mode": "HTML",
        "reply_markup": json.dumps({
            "inline_keyboard": [
                [
                    btn(f"✅ تأیید #{kyc_id}", f"admin_kyc_ok_{kyc_id}_{chat_id}", "success", "5913770259755572521"),
                    btn(f"❌ رد #{kyc_id}", f"admin_kyc_no_{kyc_id}_{chat_id}", "danger", "5911438448996131018")
                ]
            ]
        }, ensure_ascii=False)
    })

    user_step.pop(chat_id, None)
    kyc_temp.pop(chat_id, None)

# =========================
# REFERRAL - دعوت از دوستان
# =========================

def get_ref_reward():
    val = get_setting("ref_reward")
    try:
        return float(val) if val else 0
    except:
        return 0

def referral_menu(chat_id):
    bot_username = get_setting("bot_username") or "YOURBOT"
    link = f"https://t.me/{bot_username}?start=ref{chat_id}"

    cur.execute("SELECT COUNT(*) FROM users WHERE ref_by=? AND ref_rewarded=1", (chat_id,))
    ref_count = cur.fetchone()[0]

    reward = get_ref_reward()
    reward_text = f"{reward:,.0f} تومان" if reward > 0 else "هنوز توسط ادمین تنظیم نشده"

    send(chat_id, f"""
🤝 <b>دعوت از دوستان</b>

🔗 لینک اختصاصی شما:
<code>{link}</code>

📊 آمار دعوت‌ها:
👤 تعداد دعوت‌های تایید شده: {ref_count} نفر

💡 پاداش هر دعوت: <b>{reward_text}</b>

✅ پاداش پس از عضویت دعوت‌شده در کانال‌های جوین اجباری، تایید و مستقیم به موجودی شما اضافه می‌شود.
""", [
        [btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]
    ])

def add_ref(user_id, ref_id):
    if ref_id == user_id:
        return
    cur.execute("SELECT ref_by FROM users WHERE user_id=?", (user_id,))
    r = cur.fetchone()
    if r and r[0]:
        return
    cur.execute("UPDATE users SET ref_by=? WHERE user_id=?", (ref_id, user_id))
    db.commit()
    try_confirm_referral_reward(user_id)

def try_confirm_referral_reward(user_id):
    cur.execute("SELECT ref_by, ref_rewarded FROM users WHERE user_id=?", (user_id,))
    row = cur.fetchone()
    if not row or not row[0] or row[1]:
        return

    ref_id = row[0]
    not_joined = check_forced_channels(user_id)
    if not_joined:
        return

    reward = get_ref_reward()
    if reward > 0:
        cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (reward, ref_id))
        try:
            send(ref_id, f"🎉 یک نفر با لینک دعوت شما عضو شد و عضویت اجباری را تکمیل کرد!\n💰 <b>{reward:,.0f} تومان</b> به موجودی شما اضافه شد.")
        except:
            pass

    cur.execute("UPDATE users SET ref_rewarded=1 WHERE user_id=?", (user_id,))
    db.commit()

# =========================
# SUPPORT - پشتیبانی
# =========================

def support_menu(chat_id):
    support = get_setting("support_username") or "@Support"
    send(chat_id, f"""
🆘 <b>پشتیبانی</b>

برای ارتباط با تیم پشتیبانی:
👤 {support}

⏰ ساعت پاسخ‌گویی: ۹ صبح تا ۱۱ شب
""", [[btn("🔙 بازگشت به منو", "home", "danger", "5911438448996131018")]])

# =========================
# ADMIN PANEL
# =========================

def admin_panel(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("SELECT COUNT(*) FROM users")
    users_count = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM orders WHERE status='pending'")
    pending_orders = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM deposits WHERE status='pending'")
    pending_deps = cur.fetchone()[0]

    cur.execute("SELECT COUNT(*) FROM kyc WHERE status='pending'")
    pending_kyc = cur.fetchone()[0]

    text = f"""
🔧 <b>پنل مدیریت</b>

👤 کل کاربران: {users_count}
📦 سفارشات معلق: {pending_orders}
💳 شارژهای معلق: {pending_deps}
🪪 KYC معلق: {pending_kyc}
"""

    keyboard = [
        [
            btn("📦 سفارشات", "admin_orders", "primary", "5911315831974796908"),
            btn("💳 شارژها", "admin_deposits", "success", "5913489175620886311")
        ],
        [
            btn("🪪 KYC کاربران", "admin_kyc_list", "success", "5913378455658962262"),
            btn("✅ ثبت احراز دستی", "admin_manual_kyc", "success", "5913378455658962262")
        ],
        [
            btn("📊 آمار کلی", "admin_stats", "primary", "700000000000000004"),
            btn("🛒 محصولات", "admin_products", "primary", "5913770259755572521")
        ],
        [
            btn("👥 کاربران", "admin_users", "success", "700000000000000002"),
            btn("⚙️ تنظیمات", "admin_settings", "success", "700000000000000005")
        ],
        [
            btn("📣 پیام همگانی", "admin_broadcast", "primary", "5913489175620886311"),
            btn("💰 افزایش موجودی", "admin_add_balance", "success", "5913489175620886311")
        ],
        [
            btn("🎟 کوپن‌های تخفیف", "admin_coupons", "primary")
        ]
    ]

    send(chat_id, text, keyboard)

# =========================
# ADMIN - MANUAL KYC
# =========================

def admin_manual_kyc(chat_id):
    if chat_id != ADMIN_ID:
        return
    send(chat_id, """
✅ <b>ثبت احراز هویت دستی</b>

آیدی عددی کاربر مورد نظر را وارد کنید:
(مثال: 123456789)
""", [[btn("❌ انصراف", "admin_panel", "danger", "5911438448996131018")]])
    user_step[chat_id] = {"step": "admin_manual_kyc_id"}

def handle_admin_manual_kyc(chat_id, uid_text):
    try:
        uid = int(uid_text.strip())
    except:
        send(chat_id, "❌ آیدی اشتباه است. یک عدد وارد کنید:")
        return True

    cur.execute("SELECT user_id, first_name, username FROM users WHERE user_id=?", (uid,))
    user_row = cur.fetchone()
    if not user_row:
        send(chat_id, f"❌ کاربر با آیدی {uid} در ربات ثبت نشده")
        user_step.pop(chat_id, None)
        return True

    _, fname, uname = user_row

    cur.execute("UPDATE kyc SET status='rejected' WHERE user_id=? AND status='pending'", (uid,))
    cur.execute("""
        INSERT INTO kyc(user_id, card_photo, national_photo, fullname, status, created_at)
        VALUES(?,?,?,'ثبت دستی توسط ادمین','approved',datetime('now'))
    """, (uid, "", ""))
    db.commit()

    send(uid, "✅ <b>احراز هویت شما توسط ادمین تأیید شد!</b>\n\nاکنون می‌توانی خرید ریالی انجام بدی.")
    send(chat_id, f"""
✅ <b>احراز هویت ثبت شد</b>

👤 کاربر: {fname} (@{uname or 'ندارد'})
🆔 آیدی: {uid}

احراز هویت این کاربر با موفقیت تأیید شد.
""", [[btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]])
    user_step.pop(chat_id, None)
    return True

# =========================
# ADMIN - ORDERS
# =========================

def admin_orders(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("""
        SELECT id, user_id, product_title, quantity, status, price, created_at
        FROM orders ORDER BY id DESC LIMIT 20
    """)
    rows = cur.fetchall()

    text = "📦 <b>آخرین سفارشات:</b>\n\n"
    keyboard = []

    for r in rows:
        oid, uid, ptitle, qty, status, price, created = r
        qty = qty or 1
        emoji = {"pending": "⏳", "confirmed": "✅", "rejected": "❌", "done": "🎉"}.get(status, "❓")
        qty_text = f" x{qty}" if qty > 1 else ""
        text += f"{emoji} <b>#{oid}</b> | {ptitle}{qty_text} | {price:,.0f}ت | user:{uid}\n"
        if status == "pending":
            keyboard.append([
                btn(f"✅ تأیید #{oid}", f"admin_order_ok_{oid}_{uid}", "success", "5913770259755572521"),
                btn(f"❌ رد #{oid}", f"admin_order_no_{oid}_{uid}", "danger", "5911438448996131018")
            ])

    keyboard.append([btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")])
    send(chat_id, text, keyboard)

# =========================
# ADMIN - DEPOSITS
# =========================

def admin_deposits(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("""
        SELECT id, user_id, amount, status, created_at
        FROM deposits ORDER BY id DESC LIMIT 20
    """)
    rows = cur.fetchall()

    text = "💳 <b>درخواست‌های شارژ:</b>\n\n"
    keyboard = []

    for r in rows:
        did, uid, amount, status, created = r
        emoji = {"pending": "⏳", "approved": "✅", "rejected": "❌"}.get(status, "❓")
        text += f"{emoji} <b>#{did}</b> | {amount:,.0f}ت | user:{uid}\n"
        if status == "pending":
            keyboard.append([
                btn(f"✅ تأیید #{did}", f"admin_dep_ok_{did}_{uid}_{int(amount)}", "success", "5913770259755572521"),
                btn(f"❌ رد #{did}", f"admin_dep_no_{did}_{uid}", "danger", "5911438448996131018")
            ])

    keyboard.append([btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")])
    send(chat_id, text, keyboard)

# =========================
# ADMIN - KYC LIST
# =========================

def admin_kyc_list(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("""
        SELECT id, user_id, fullname, status, created_at
        FROM kyc ORDER BY id DESC LIMIT 20
    """)
    rows = cur.fetchall()

    text = "🪪 <b>درخواست‌های احراز هویت:</b>\n\n"
    keyboard = []

    for r in rows:
        kid, uid, fullname, status, created = r
        emoji = {"pending": "⏳", "approved": "✅", "rejected": "❌"}.get(status, "❓")
        text += f"{emoji} <b>#{kid}</b> | {fullname} | user:{uid}\n"
        if status == "pending":
            keyboard.append([
                btn(f"✅ تأیید #{kid}", f"admin_kyc_ok_{kid}_{uid}", "success", "5913770259755572521"),
                btn(f"❌ رد #{kid}", f"admin_kyc_no_{kid}_{uid}", "danger", "5911438448996131018")
            ])

    keyboard.append([btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")])
    send(chat_id, text, keyboard)

# =========================
# ADMIN - STATS
# =========================

def admin_stats(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("SELECT COUNT(*) FROM users")
    users = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM orders")
    orders_total = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM orders WHERE status='pending'")
    orders_pending = cur.fetchone()[0]
    cur.execute("SELECT SUM(price) FROM orders WHERE status='confirmed'")
    revenue = cur.fetchone()[0] or 0
    cur.execute("SELECT SUM(balance) FROM users")
    total_balance = cur.fetchone()[0] or 0
    cur.execute("SELECT COUNT(*) FROM kyc WHERE status='pending'")
    kyc_pending = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM deposits WHERE status='pending'")
    dep_pending = cur.fetchone()[0]

    text = f"""
📊 <b>آمار کلی ربات</b>

👥 کل کاربران: {users}
📦 کل سفارشات: {orders_total}
⏳ سفارشات معلق: {orders_pending}
💰 درآمد کل: {revenue:,.0f} تومان
🏦 موجودی کل کاربران: {total_balance:,.0f} تومان
🪪 KYC معلق: {kyc_pending}
💳 شارژ معلق: {dep_pending}
"""
    send(chat_id, text, [[btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")]])

# =========================
# ADMIN - USERS
# =========================

def admin_users(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("""
        SELECT user_id, first_name, username, balance, stars, banned, total_orders
        FROM users ORDER BY user_id DESC LIMIT 20
    """)
    rows = cur.fetchall()

    text = "👥 <b>کاربران اخیر (۲۰ نفر):</b>\n\n"
    for r in rows:
        uid, fname, uname, balance, stars, banned, t_orders = r
        ban_icon = "⛔" if banned else "✅"
        uname_str = f"@{uname}" if uname else "—"
        text += f"{ban_icon} <code>{uid}</code> | {fname} | {uname_str}\n"
        text += f"   💳 {balance:,.0f} ت | ⭐{stars} | 📦{t_orders} سفارش\n\n"

    send(chat_id, text, [
        [btn("🔍 جستجوی کاربر", "admin_search_user", "primary"),
         btn("🚫 بن/آنبن", "admin_ban_menu", "danger")],
        [btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")]
    ])

def admin_search_user_menu(chat_id):
    if chat_id != ADMIN_ID:
        return
    send(chat_id, "🔍 <b>جستجوی کاربر</b>\n\nآیدی عددی یا یوزرنیم کاربر را وارد کن:", [
        [btn("❌ انصراف", "admin_users", "danger", "5911438448996131018")]
    ])
    user_step[chat_id] = {"step": "admin_search_user"}

def admin_ban_menu(chat_id):
    if chat_id != ADMIN_ID:
        return
    send(chat_id, "🚫 <b>بن/آنبن کاربر</b>\n\nآیدی عددی کاربر را وارد کن:", [
        [btn("❌ انصراف", "admin_users", "danger", "5911438448996131018")]
    ])
    user_step[chat_id] = {"step": "admin_ban_uid"}

# =========================
# ADMIN - PRODUCTS
# =========================

def admin_products_menu(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("SELECT id, title, price, active, product_type FROM products ORDER BY id DESC")
    rows = cur.fetchall()

    keyboard = []
    for r in rows:
        pid, title, price, active, ptype = r
        ptype = ptype or "single"
        icon = "🟢" if active else "🔴"
        type_label = "📦عمده" if ptype == "bulk" else "🔹تکی"
        keyboard.append([
            btn(f"{icon} {title} | {type_label}", f"admin_edit_product_{pid}", "primary", "5913770259755572521")
        ])

    keyboard.append([btn("➕ افزودن محصول", "admin_add_product", "success", "700000000000000002")])
    keyboard.append([btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")])

    send(chat_id, "🛒 <b>مدیریت محصولات:</b>", keyboard)

def admin_add_product(chat_id):
    if chat_id != ADMIN_ID:
        return
    send(chat_id, "📦 <b>نوع محصول را انتخاب کنید:</b>", [
        [
            btn("🔹 تکی (قیمت ثابت)", "admin_add_single", "primary", "5913770259755572521"),
            btn("📦 عمده (قیمت به تعداد)", "admin_add_bulk", "success", "700000000000000002")
        ],
        [btn("❌ انصراف", "admin_products", "danger", "5911438448996131018")]
    ])

def admin_edit_product(chat_id, product_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("SELECT id, title, price, description, active, product_type, bulk_prices FROM products WHERE id=?", (product_id,))
    p = cur.fetchone()
    if not p:
        send(chat_id, "❌ محصول یافت نشد")
        return

    pid, title, price, desc, active, ptype, bulk_prices = p
    ptype = ptype or "single"
    status = "فعال ✅" if active else "غیرفعال ❌"
    type_label = "📦 عمده" if ptype == "bulk" else "🔹 تکی"

    bulk_text = ""
    if ptype == "bulk" and bulk_prices:
        try:
            bl = json.loads(bulk_prices)
            bulk_text = "\n📊 قیمت‌ها:\n"
            for item in bl:
                bulk_text += f"  • {item['qty']} عدد ← {item['price']:,.0f} تومان\n"
        except:
            pass

    send(chat_id, f"""
✏️ <b>ویرایش محصول #{pid}</b>

📝 عنوان: {title}
🏷 نوع: {type_label}
💰 قیمت: {price:,.0f} تومان
📄 توضیحات: {desc or 'ندارد'}
📌 وضعیت: {status}{bulk_text}
""", [
        [btn("✏️ تغییر عنوان", f"admin_edit_title_{pid}", "primary"),
         btn("💰 تغییر قیمت", f"admin_edit_price_{pid}", "primary")],
        [btn("📄 تغییر توضیحات", f"admin_edit_desc_{pid}", "primary")],
        [
            btn("🟢 فعال", f"admin_toggle_product_{pid}_1", "success", "5913770259755572521"),
            btn("🔴 غیرفعال", f"admin_toggle_product_{pid}_0", "danger", "5911438448996131018")
        ],
        [btn("🗑 حذف محصول", f"admin_delete_product_{pid}", "danger", "5911438448996131018")],
        [btn("🔙 بازگشت", "admin_products", "danger", "5911438448996131018")]
    ])

# =========================
# ADMIN - SETTINGS
# =========================

def admin_settings(chat_id):
    if chat_id != ADMIN_ID:
        return

    shop_name = get_setting("shop_name") or "تنظیم نشده"
    card = get_setting("card_number") or "تنظیم نشده"
    card_owner = get_setting("card_owner") or "تنظیم نشده"
    order_channel = get_setting("order_channel") or "❌ تنظیم نشده"
    support_user = get_setting("support_username") or "تنظیم نشده"
    bot_username = get_setting("bot_username") or "تنظیم نشده"
    require_kyc = "✅ فعال" if get_setting("require_kyc") == "1" else "❌ غیرفعال"
    kyc_admin = get_setting("kyc_admin_id") or "تنظیم نشده"
    exchange_admin = get_setting("exchange_admin") or "تنظیم نشده"
    crypto_admin = get_setting("crypto_admin") or "تنظیم نشده"

    cur.execute("SELECT COUNT(*) FROM forced_channels")
    fc_count = cur.fetchone()[0]

    text = f"""
⚙️ <b>تنظیمات فروشگاه</b>

🏬 نام شاپ: {shop_name}
💳 شماره کارت: <code>{card}</code>
👤 صاحب کارت: {card_owner}
📢 کانال سفارشات: {order_channel}
💬 یوزرنیم پشتیبانی: {support_user}
🤖 یوزرنیم ربات: {bot_username}
🪪 KYC اجباری: {require_kyc}
🔐 ادمین احراز (بالای ۵۰۰k): {kyc_admin}
💱 ادمین ارز (خرید/فروش): {exchange_admin}
💎 ادمین پرداخت ارزی: {crypto_admin}
📌 کانال‌های جوین اجباری: {fc_count} کانال
"""

    keyboard = [
        [btn("🏬 نام شاپ", "admin_set_shop_name", "primary"),
         btn("💳 تنظیم کارت", "admin_set_card", "primary")],
        [btn("👤 صاحب کارت", "admin_set_card_owner", "primary"),
         btn("💬 پشتیبانی", "admin_set_support", "primary")],
        [btn("🤖 یوزر ربات", "admin_set_botuser", "primary"),
         btn("🪪 وضعیت KYC", "admin_toggle_kyc", "success")],
        [btn("📢 کانال سفارشات", "admin_set_channel", "success"),
         btn("🔐 ادمین احراز", "admin_set_kyc_admin", "success")],
        [btn("💱 ادمین ارز", "admin_set_exchange_admin", "success"),
         btn("💎 ادمین ارز دیجیتال", "admin_set_crypto_admin", "success")],
        [btn("📌 کانال‌های اجباری", "admin_forced_channels", "primary", "700000000000000001"),
         btn("💲 قیمت‌های نمایشی", "admin_display_prices", "primary")],
        [btn("🔙 بازگشت", "admin_panel", "danger", "5911438448996131018")]
    ]
    send(chat_id, text, keyboard)

# =========================
# ADMIN - DISPLAY PRICES
# =========================

def admin_display_prices(chat_id):
    if chat_id != ADMIN_ID:
        return
    cur.execute("SELECT id, item_name, price FROM display_prices ORDER BY id")
    rows = cur.fetchall()
    text = "💲 <b>ویرایش قیمت‌های نمایشی</b>\n\nروی هر محصول بزن تا قیمتش رو تغییر بدی:\n\n"
    for r in rows:
        rid, name, price = r
        text += f"• {name}: <b>{price} تومان</b>\n"
    keyboard = []
    for r in rows:
        rid, name, price = r
        keyboard.append([btn(f"✏️ {name}", f"edit_dp_{rid}", "primary")])
    keyboard.append([btn("🔙 بازگشت", "admin_settings", "danger", "5911438448996131018")])
    send(chat_id, text, keyboard)

# =========================
# ADMIN - COUPONS
# =========================

def admin_coupons_menu(chat_id):
    if chat_id != ADMIN_ID:
        return
    cur.execute("SELECT id, code, discount_type, discount_value, max_uses, used_count, active FROM coupons ORDER BY id DESC LIMIT 20")
    rows = cur.fetchall()
    text = "🎟 <b>کوپن‌های تخفیف:</b>\n\n"
    keyboard = []
    for r in rows:
        cid, code, dtype, dval, max_uses, used, active = r
        status = "✅" if active else "❌"
        type_label = f"{dval:.0f}%" if dtype == "percent" else f"{dval:,.0f}ت"
        text += f"{status} <code>{code}</code> | {type_label} | {used}/{max_uses} بار\n"
        if active:
            keyboard.append([btn(f"🗑 حذف {code}", f"admin_del_coupon_{cid}", "danger")])
    keyboard.append([btn("➕ کوپن جدید", "admin_add_coupon", "success")])
    keyboard.append([btn("🔙 بازگشت", "admin_panel", "danger")])
    send(chat_id, text if rows else "🎟 هنوز کوپنی ساخته نشده", keyboard)

# =========================
# ADMIN - FORCED CHANNELS
# =========================

def admin_forced_channels(chat_id):
    if chat_id != ADMIN_ID:
        return

    cur.execute("SELECT id, channel_id, channel_title FROM forced_channels")
    rows = cur.fetchall()
    count = len(rows)

    text = f"📌 <b>کانال‌های جوین اجباری ({count}/30)</b>\n\n"

    keyboard = []
    for r in rows:
        fid, ch_id, ch_title = r
        keyboard.append([
            btn(f"🗑 {ch_title or ch_id}", f"admin_del_fc_{fid}", "danger", "5911438448996131018")
        ])

    if count < 30:
        keyboard.append([btn("➕ افزودن کانال", "admin_add_fc", "success", "700000000000000002")])

    keyboard.append([btn("🔙 بازگشت", "admin_settings", "danger", "5911438448996131018")])

    if not rows:
        text += "هنوز کانالی تنظیم نشده\n"

    send(chat_id, text, keyboard)

# =========================
# ADMIN - BROADCAST
# =========================

def admin_broadcast_menu(chat_id):
    if chat_id != ADMIN_ID:
        return
    cur.execute("SELECT COUNT(*) FROM users WHERE banned=0")
    user_count = cur.fetchone()[0]
    send(chat_id, f"""
📣 <b>پیام همگانی</b>

👤 تعداد کاربران فعال: {user_count} نفر

پیام مورد نظر را ارسال کن (متن، عکس، یا هر دو):
""", [
        [btn("❌ انصراف", "admin_panel", "danger", "5911438448996131018")]
    ])
    user_step[chat_id] = {"step": "broadcast_msg"}

def do_broadcast(chat_id, text_msg=None, photo_id=None, caption=None):
    cur.execute("SELECT user_id FROM users WHERE banned=0")
    users = cur.fetchall()
    success, fail = 0, 0
    for u in users:
        uid = u[0]
        try:
            if photo_id:
                requests.post(URL + "/sendPhoto", data={
                    "chat_id": uid,
                    "photo": photo_id,
                    "caption": caption or "",
                    "parse_mode": "HTML"
                }, timeout=5)
            else:
                send(uid, text_msg)
            success += 1
            time.sleep(0.05)
        except:
            fail += 1
    send(chat_id, f"""
✅ <b>پیام همگانی ارسال شد</b>

✅ موفق: {success} نفر
❌ ناموفق: {fail} نفر
""", [[btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]])

# =========================
# ADMIN - ADD BALANCE
# =========================

def admin_add_balance_menu(chat_id):
    if chat_id != ADMIN_ID:
        return
    send(chat_id, """
💰 <b>افزایش موجودی دستی</b>

آیدی عددی کاربر را وارد کن:
""", [[btn("❌ انصراف", "admin_panel", "danger", "5911438448996131018")]])
    user_step[chat_id] = {"step": "admin_addbal_uid"}

# =========================
# ADMIN - BAN/UNBAN
# =========================

def ban_user(admin_id, user_id):
    if admin_id != ADMIN_ID:
        return
    cur.execute("UPDATE users SET banned=1 WHERE user_id=?", (user_id,))
    db.commit()
    send(user_id, "⛔ شما توسط ادمین مسدود شدید")
    send(admin_id, f"✅ کاربر {user_id} مسدود شد")

def unban_user(admin_id, user_id):
    if admin_id != ADMIN_ID:
        return
    cur.execute("UPDATE users SET banned=0 WHERE user_id=?", (user_id,))
    db.commit()
    send(user_id, "✅ مسدودیت شما برداشته شد")
    send(admin_id, f"✅ کاربر {user_id} رفع مسدود شد")

# =========================
# ADMIN - APPROVE/REJECT ORDER
# =========================

def admin_approve_order(admin_id, order_id, user_id):
    cur.execute("UPDATE orders SET status='confirmed' WHERE id=?", (order_id,))
    cur.execute("UPDATE users SET done_orders = done_orders + 1 WHERE user_id=?", (user_id,))
    db.commit()
    send(user_id, f"✅ <b>سفارش #{order_id} تأیید شد!</b>\n\nبه زودی پردازش خواهد شد.")
    send(admin_id, f"✅ سفارش #{order_id} تأیید شد")

def admin_reject_order(admin_id, order_id, user_id):
    cur.execute("SELECT price FROM orders WHERE id=?", (order_id,))
    row = cur.fetchone()
    if row:
        price = row[0]
        cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (price, user_id))
    cur.execute("UPDATE orders SET status='rejected' WHERE id=?", (order_id,))
    db.commit()
    send(user_id, f"❌ <b>سفارش #{order_id} رد شد</b>\n\nمبلغ به کیف پول شما برگشت داده شد.")
    send(admin_id, f"✅ سفارش #{order_id} رد شد")

# =========================
# ADMIN - APPROVE/REJECT DEPOSIT
# =========================

def admin_approve_deposit(admin_id, dep_id, user_id, amount):
    cur.execute("UPDATE deposits SET status='approved' WHERE id=?", (dep_id,))
    cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, user_id))
    db.commit()
    send(user_id, f"✅ <b>{amount:,.0f} تومان</b> به کیف پولت اضافه شد!")
    send(admin_id, f"✅ شارژ #{dep_id} تأیید شد")

def admin_reject_deposit(admin_id, dep_id, user_id):
    cur.execute("UPDATE deposits SET status='rejected' WHERE id=?", (dep_id,))
    db.commit()
    send(user_id, f"❌ درخواست شارژ #{dep_id} رد شد")
    send(admin_id, f"✅ شارژ #{dep_id} رد شد")

# =========================
# ADMIN - APPROVE/REJECT KYC
# =========================

def admin_approve_kyc(admin_id, kyc_id, user_id):
    cur.execute("UPDATE kyc SET status='approved' WHERE id=?", (kyc_id,))
    db.commit()
    send(user_id, "✅ <b>احراز هویت شما تأیید شد!</b>\n\nاکنون می‌توانی خرید ریالی انجام بدی.")
    send(admin_id, f"✅ KYC #{kyc_id} تأیید شد")

def admin_reject_kyc(admin_id, kyc_id, user_id):
    cur.execute("UPDATE kyc SET status='rejected' WHERE id=?", (kyc_id,))
    db.commit()
    send(user_id, "❌ <b>احراز هویت رد شد.</b>\n\nلطفاً مجدداً تلاش کن و عکس واضح‌تری ارسال کن.")
    send(admin_id, f"✅ KYC #{kyc_id} رد شد")

# =========================
# ADMIN TEXT STEP HANDLERS
# =========================

def handle_admin_product_steps(chat_id, text):
    step = user_step.get(chat_id)
    if not isinstance(step, dict):
        return False

    s = step.get("step")

    if s == "add_single_title":
        user_step[chat_id] = {"step": "add_single_price", "title": text}
        send(chat_id, f"✅ عنوان: {text}\n\n💰 قیمت را (تومان) وارد کن:")
        return True

    if s == "add_single_price":
        try:
            price = float(text.replace(",", ""))
        except:
            send(chat_id, "❌ عدد اشتباه")
            return True
        user_step[chat_id] = {"step": "add_single_desc", "title": step["title"], "price": price}
        send(chat_id, f"✅ قیمت: {price:,.0f}\n\n📄 توضیحات محصول را وارد کن (یا بزن /skip):")
        return True

    if s == "add_single_desc":
        desc = "" if text == "/skip" else text
        title = step["title"]
        price = step["price"]
        user_step[chat_id] = {"step": "add_single_receiver", "title": title, "price": price, "desc": desc}
        send(chat_id, f"""✅ توضیحات ثبت شد.

📨 <b>نوع اطلاعات دریافت‌کننده را انتخاب کنید:</b>""", [
            [btn("🆔 آیدی تلگرام", "receiver_type_id_single", "primary"),
             btn("💳 آدرس ولت", "receiver_type_wallet_single", "success")],
            [btn("🚫 نیازی نیست", "receiver_type_none_single", "danger")]
        ])
        return True

    if s == "add_bulk_title":
        user_step[chat_id] = {"step": "add_bulk_prices", "title": text, "bulk_list": []}
        send(chat_id, f"""✅ عنوان: {text}

📊 <b>قیمت به تعداد را وارد کنید</b>
فرمت: تعداد قیمت
مثال:
<code>1 50000</code>
<code>5 45000</code>
<code>10 40000</code>

هر بار یک ردیف وارد کنید.
وقتی تمام شد بنویسید: <b>done</b>
""")
        return True

    if s == "add_bulk_prices":
        if text.strip().lower() == "done":
            bulk_list = step.get("bulk_list", [])
            if not bulk_list:
                send(chat_id, "❌ حداقل یک قیمت باید وارد کنید:")
                return True
            title = step["title"]
            user_step[chat_id] = {"step": "add_bulk_receiver", "title": title, "bulk_list": bulk_list}
            send(chat_id, f"""✅ قیمت‌ها ثبت شدند.

📨 <b>نوع اطلاعات دریافت‌کننده را انتخاب کنید:</b>""", [
                [btn("🆔 آیدی تلگرام", "receiver_type_id_bulk", "primary"),
                 btn("💳 آدرس ولت", "receiver_type_wallet_bulk", "success")],
                [btn("🚫 نیازی نیست", "receiver_type_none_bulk", "danger")]
            ])
        else:
            try:
                parts = text.strip().split()
                qty = int(parts[0])
                price = float(parts[1].replace(",", ""))
                bulk_list = step.get("bulk_list", [])
                bulk_list.append({"qty": qty, "price": price})
                user_step[chat_id] = {**step, "bulk_list": bulk_list}
                send(chat_id, f"✅ اضافه شد: {qty} عدد ← {price:,.0f} تومان\n\nردیف بعدی یا <b>done</b>:")
            except:
                send(chat_id, "❌ فرمت اشتباه! مثال: 5 45000")
        return True

    if s == "add_bulk_desc":
        desc = "" if text == "/skip" else text
        title = step["title"]
        bulk_list = step["bulk_list"]
        base_price = bulk_list[0]["price"] if bulk_list else 0
        cur.execute("""
            INSERT INTO products(title, description, price, product_type, bulk_prices, style, emoji_id, active)
            VALUES(?,?,?,'bulk',?,'primary','5913770259755572521',1)
        """, (title, desc, base_price, json.dumps(bulk_list, ensure_ascii=False)))
        db.commit()
        send(chat_id, f"✅ محصول عمده <b>{title}</b> اضافه شد!", [
            [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")]
        ])
        user_step.pop(chat_id, None)
        return True

    if s == "edit_product_price":
        try:
            price = float(text.replace(",", ""))
        except:
            send(chat_id, "❌ عدد اشتباه")
            return True
        cur.execute("UPDATE products SET price=? WHERE id=?", (price, step["pid"]))
        db.commit()
        send(chat_id, f"✅ قیمت به {price:,.0f} تومان تغییر کرد")
        user_step.pop(chat_id, None)
        return True

    if s == "edit_product_title":
        cur.execute("UPDATE products SET title=? WHERE id=?", (text, step["pid"]))
        db.commit()
        send(chat_id, f"✅ عنوان به '{text}' تغییر کرد")
        user_step.pop(chat_id, None)
        return True

    if s == "edit_product_desc":
        cur.execute("UPDATE products SET description=? WHERE id=?", (text, step["pid"]))
        db.commit()
        send(chat_id, "✅ توضیحات بروز شد")
        user_step.pop(chat_id, None)
        return True

    if s == "set_shop_name":
        set_setting("shop_name", text)
        send(chat_id, f"✅ نام شاپ: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "set_card":
        set_setting("card_number", text)
        send(chat_id, f"✅ کارت ثبت شد: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "set_card_owner":
        set_setting("card_owner", text)
        send(chat_id, f"✅ صاحب کارت: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "set_channel":
        set_setting("order_channel", text)
        send(chat_id, f"""
✅ <b>کانال سفارشات تنظیم شد</b>

📢 کانال: {text}

⚠️ مطمئن شو ربات را ادمین کانال کردی تا بتواند پیام ارسال کند.
""")
        user_step.pop(chat_id, None)
        return True

    if s == "set_support":
        set_setting("support_username", text)
        send(chat_id, f"✅ پشتیبانی: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "set_botuser":
        set_setting("bot_username", text)
        send(chat_id, f"✅ یوزرنیم ربات: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "set_exchange_admin":
        set_setting("exchange_admin", text)
        send(chat_id, f"✅ ادمین ارز تنظیم شد: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "set_crypto_admin":
        set_setting("crypto_admin", text)
        send(chat_id, f"✅ ادمین پرداخت ارزی تنظیم شد: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "admin_search_user":
        query = text.strip()
        if query.startswith("@"):
            query = query[1:]
            cur.execute("SELECT user_id, first_name, username, balance, stars, banned, total_orders FROM users WHERE username=?", (query,))
        else:
            try:
                uid = int(query)
                cur.execute("SELECT user_id, first_name, username, balance, stars, banned, total_orders FROM users WHERE user_id=?", (uid,))
            except:
                send(chat_id, "❌ فرمت اشتباه. آیدی عددی یا @یوزرنیم وارد کن:")
                return True
        row = cur.fetchone()
        if not row:
            send(chat_id, "❌ کاربر پیدا نشد", [[btn("🔙 بازگشت", "admin_users", "danger")]])
            user_step.pop(chat_id, None)
            return True
        uid, fname, uname, balance, stars, banned, t_orders = row
        ban_status = "⛔ بن‌شده" if banned else "✅ فعال"
        send(chat_id, f"""
🔍 <b>نتیجه جستجو</b>

🆔 آیدی: <code>{uid}</code>
📛 نام: {fname}
👤 یوزرنیم: {'@'+uname if uname else '—'}
💳 موجودی: {balance:,.0f} تومان
⭐ ستاره: {stars}
📦 سفارشات: {t_orders}
وضعیت: {ban_status}
""", [
            [btn("🚫 بن کردن" if not banned else "✅ رفع بن", f"toggle_ban_{uid}", "danger" if not banned else "success")],
            [btn("💰 افزایش موجودی", f"quick_addbal_{uid}", "success")],
            [btn("🔙 بازگشت", "admin_users", "danger")]
        ])
        user_step.pop(chat_id, None)
        return True

    if s == "admin_ban_uid":
        try:
            uid = int(text.strip())
            cur.execute("SELECT banned, first_name FROM users WHERE user_id=?", (uid,))
            row = cur.fetchone()
            if not row:
                send(chat_id, "❌ کاربر پیدا نشد")
                user_step.pop(chat_id, None)
                return True
            banned, fname = row
            new_ban = 0 if banned else 1
            cur.execute("UPDATE users SET banned=? WHERE user_id=?", (new_ban, uid))
            db.commit()
            action = "بن شد ⛔" if new_ban else "رفع بن شد ✅"
            send(uid, "⛔ شما توسط ادمین مسدود شدید" if new_ban else "✅ مسدودیت شما برداشته شد")
            send(chat_id, f"✅ کاربر {fname} ({uid}) {action}", [[btn("🔙 کاربران", "admin_users", "danger")]])
        except:
            send(chat_id, "❌ آیدی اشتباه")
        user_step.pop(chat_id, None)
        return True

    if s == "quick_addbal_amount":
        try:
            amount = float(text.replace(",", "").strip())
            uid = step["uid"]
            cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, uid))
            db.commit()
            send(uid, f"✅ <b>{amount:,.0f} تومان</b> به کیف پولت اضافه شد!")
            send(chat_id, f"✅ {amount:,.0f} تومان به کاربر {uid} اضافه شد", [[btn("🔙 پنل ادمین", "admin_panel", "danger")]])
        except:
            send(chat_id, "❌ عدد اشتباه")
        user_step.pop(chat_id, None)
        return True

    if s == "admin_add_coupon_code":
        user_step[chat_id] = {**step, "code": text.strip().upper(), "step": "admin_add_coupon_type"}
        send(chat_id, f"✅ کد: <b>{text.upper()}</b>\n\nنوع تخفیف را انتخاب کن:", [
            [btn("درصدی (%)", "coupon_type_percent", "primary"),
             btn("مقداری (تومان)", "coupon_type_fixed", "success")]
        ])
        return True

    if s == "admin_add_coupon_value":
        try:
            val = float(text.replace(",","").strip())
            code = step["code"]
            dtype = step["dtype"]
            cur.execute("""
                INSERT OR IGNORE INTO coupons(code, discount_type, discount_value, max_uses, used_count, active, created_at)
                VALUES(?,?,?,100,0,1,datetime('now'))
            """, (code, dtype, val))
            db.commit()
            type_label = f"{val:.0f}%" if dtype == "percent" else f"{val:,.0f} تومان"
            send(chat_id, f"✅ کوپن <b>{code}</b> با تخفیف {type_label} ساخته شد!", [[btn("🔙 پنل ادمین", "admin_panel", "danger")]])
        except:
            send(chat_id, "❌ عدد اشتباه")
        user_step.pop(chat_id, None)
        return True

    if s == "admin_manual_kyc_id":
        return handle_admin_manual_kyc(chat_id, text)

    if s == "set_kyc_admin":
        set_setting("kyc_admin_id", text)
        send(chat_id, f"✅ ادمین احراز: {text}")
        user_step.pop(chat_id, None)
        return True

    if s == "edit_dp_price":
        new_price = text.replace(",", "").strip()
        rid = step["rid"]
        name = step.get("name", "")
        cur.execute("UPDATE display_prices SET price=? WHERE id=?", (new_price, rid))
        db.commit()
        send(chat_id, f"✅ قیمت <b>{name}</b> به <b>{new_price} تومان</b> تغییر کرد", [
            [btn("💲 ادامه ویرایش", "admin_display_prices", "primary")],
            [btn("🔙 پنل ادمین", "admin_panel", "danger")]
        ])
        user_step.pop(chat_id, None)
        return True

    if s == "add_fc_id":
        user_step[chat_id] = {**step, "fc_id": text, "step": "add_fc_title"}
        send(chat_id, f"✅ آیدی: {text}\n\n📝 اسم کانال را وارد کن (برای نمایش به کاربر):")
        return True

    if s == "add_fc_title":
        user_step[chat_id] = {**step, "fc_title": text, "step": "add_fc_link"}
        send(chat_id, f"✅ اسم: {text}\n\n🔗 لینک کانال را وارد کن (مثال: https://t.me/mychannel):")
        return True

    if s == "add_fc_link":
        fc_id = step.get("fc_id")
        fc_title = step.get("fc_title")
        fc_link = text
        cur.execute("SELECT COUNT(*) FROM forced_channels")
        count = cur.fetchone()[0]
        if count >= 30:
            send(chat_id, "❌ حداکثر ۳۰ کانال مجاز است")
            user_step.pop(chat_id, None)
            return True
        cur.execute("""
            INSERT INTO forced_channels(channel_id, channel_title, channel_link)
            VALUES(?,?,?)
        """, (fc_id, fc_title, fc_link))
        db.commit()
        send(chat_id, f"✅ کانال <b>{fc_title}</b> اضافه شد!", [
            [btn("📌 کانال‌های اجباری", "admin_forced_channels", "primary")]
        ])
        user_step.pop(chat_id, None)
        return True

    if s == "broadcast_msg":
        do_broadcast(chat_id, text_msg=text)
        user_step.pop(chat_id, None)
        return True

    if s == "admin_addbal_uid":
        try:
            uid = int(text.strip())
            cur.execute("SELECT first_name, username FROM users WHERE user_id=?", (uid,))
            urow = cur.fetchone()
            if not urow:
                send(chat_id, "❌ کاربر یافت نشد")
                user_step.pop(chat_id, None)
                return True
            fname, uname = urow
            user_step[chat_id] = {"step": "admin_addbal_amount", "uid": uid, "fname": fname}
            send(chat_id, f"👤 کاربر: {fname} (@{uname or 'ندارد'})\n\n💰 مبلغ افزایش (تومان):")
        except:
            send(chat_id, "❌ آیدی اشتباه")
            user_step.pop(chat_id, None)
        return True

    if s == "admin_addbal_amount":
        try:
            amount = float(text.replace(",", "").strip())
            uid = step["uid"]
            fname = step.get("fname", "")
            cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, uid))
            db.commit()
            send(uid, f"✅ <b>{amount:,.0f} تومان</b> توسط ادمین به کیف پولت اضافه شد!")
            send(chat_id, f"✅ {amount:,.0f} تومان به کاربر {fname} ({uid}) اضافه شد", [
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
        except:
            send(chat_id, "❌ عدد اشتباه")
        user_step.pop(chat_id, None)
        return True

    return False

# =========================
# ADMIN COMMANDS
# =========================

def handle_admin_commands(chat_id, text):
    if chat_id != ADMIN_ID:
        return False

    if text.startswith("/ban "):
        try:
            uid = int(text.split()[1])
            ban_user(chat_id, uid)
        except:
            send(chat_id, "استفاده: /ban USER_ID")
        return True

    if text.startswith("/unban "):
        try:
            uid = int(text.split()[1])
            unban_user(chat_id, uid)
        except:
            send(chat_id, "استفاده: /unban USER_ID")
        return True

    if text.startswith("/addbalance "):
        try:
            parts = text.split()
            uid = int(parts[1])
            amount = float(parts[2])
            cur.execute("UPDATE users SET balance = balance + ? WHERE user_id=?", (amount, uid))
            db.commit()
            send(uid, f"✅ {amount:,.0f} تومان به کیف پولت اضافه شد")
            send(chat_id, "✅ موجودی اضافه شد")
        except:
            send(chat_id, "استفاده: /addbalance USER_ID AMOUNT")
        return True

    if text.startswith("/kyc "):
        try:
            uid = int(text.split()[1])
            cur.execute("SELECT user_id, first_name FROM users WHERE user_id=?", (uid,))
            urow = cur.fetchone()
            if not urow:
                send(chat_id, f"❌ کاربر {uid} یافت نشد")
                return True
            cur.execute("UPDATE kyc SET status='rejected' WHERE user_id=? AND status='pending'", (uid,))
            cur.execute("""
                INSERT INTO kyc(user_id, card_photo, national_photo, fullname, status, created_at)
                VALUES(?,?,?,'ثبت دستی','approved',datetime('now'))
            """, (uid, "", ""))
            db.commit()
            send(uid, "✅ <b>احراز هویت شما توسط ادمین تأیید شد!</b>")
            send(chat_id, f"✅ احراز هویت کاربر {uid} تأیید شد")
        except:
            send(chat_id, "استفاده: /kyc USER_ID")
        return True

    if text.startswith("/broadcast "):
        msg = text.replace("/broadcast ", "", 1)
        cur.execute("SELECT user_id FROM users WHERE banned=0")
        users = cur.fetchall()
        count = 0
        for u in users:
            try:
                send(u[0], msg)
                count += 1
                time.sleep(0.05)
            except:
                pass
        send(chat_id, f"✅ پیام به {count} کاربر ارسال شد")
        return True

    return False

# =========================
# MESSAGE HANDLER
# =========================

def handle_message(update):
    msg = update.get("message")
    if not msg:
        return

    chat_id = msg["chat"]["id"]
    user = msg["from"]
    text = msg.get("text", "")
    photo = msg.get("photo")

    ensure_user(user)

    if is_banned(chat_id):
        send(chat_id, "⛔ دسترسی شما مسدود شده است")
        return

    step = user_step.get(chat_id)

    if photo:
        file_id = photo[-1]["file_id"]

        if isinstance(step, dict):
            if step.get("step") == "kyc_cards_photo":
                handle_kyc_photo(chat_id, file_id)
                return
            if step.get("step") == "deposit_photo":
                handle_deposit_photo(chat_id, file_id, step["amount"])
                return
            if step.get("step") == "broadcast_msg":
                caption = msg.get("caption", "")
                do_broadcast(chat_id, photo_id=file_id, caption=caption)
                user_step.pop(chat_id, None)
                return

        send(chat_id, "عکس دریافت شد ولی در حال حاضر منتظر متن هستم")
        return

    if not text:
        return

    if chat_id != ADMIN_ID:
        not_joined = check_forced_channels(chat_id)
        if not_joined:
            send_join_required(chat_id, not_joined)
            return

    if step == "deposit_amount":
        handle_deposit_amount(chat_id, text)
        return

    if isinstance(step, dict):
        s = step.get("step")

        if s == "purchase_receiver_id":
            receiver_info = text.strip()
            pid = step["pid"]
            title = step["title"]
            total_price = step["total_price"]
            qty = step["qty"]
            balance = step["balance"]
            user_step.pop(chat_id, None)
            _finalize_purchase(chat_id, pid, title, total_price, qty, balance, receiver_info=receiver_info)
            return

        if s == "purchase_receiver_wallet":
            receiver_info = text.strip()
            pid = step["pid"]
            title = step["title"]
            total_price = step["total_price"]
            qty = step["qty"]
            balance = step["balance"]
            user_step.pop(chat_id, None)
            _finalize_purchase(chat_id, pid, title, total_price, qty, balance, receiver_info=receiver_info)
            return

        if s == "kyc_name":
            handle_kyc_name(chat_id, text)
            return

        if s == "coupon_input":
            pid = step["pid"]
            title = step["title"]
            original_price = step["price"]
            final_price, cid, msg_text = apply_coupon(text, original_price)
            if final_price is None:
                send(chat_id, msg_text, [[btn("❌ انصراف", f"product_{pid}", "danger")]])
                return
            use_coupon(cid)
            send(chat_id, f"""
{msg_text}

🛒 <b>{title}</b>
💰 قیمت اصلی: <s>{original_price:,.0f}</s> تومان
🎟 قیمت با تخفیف: <b>{final_price:,.0f} تومان</b>

آیا تأیید می‌کنی؟
""", [
                [btn("✅ خرید", "confirm_coupon_buy", "success"),
                 btn("❌ انصراف", f"product_{pid}", "danger")]
            ])
            user_step[chat_id] = {"step": "coupon_confirm", "pid": pid, "title": title, "price": final_price, "qty": 1}
            return

        if s == "track_order":
            try:
                oid = int(text.strip())
                cur.execute("""
                    SELECT id, product_title, quantity, status, price, created_at
                    FROM orders WHERE id=? AND user_id=?
                """, (oid, chat_id))
                row = cur.fetchone()
                if row:
                    status_map = {"pending": "⏳ در انتظار", "confirmed": "✅ تأیید شده", "rejected": "❌ رد شده", "done": "🎉 تکمیل"}
                    qty = row[2] or 1
                    qty_text = f"\n📦 تعداد: {qty}" if qty > 1 else ""
                    send(chat_id, f"""
🔎 <b>سفارش #{row[0]}</b>

🛒 محصول: {row[1]}{qty_text}
📌 وضعیت: {status_map.get(row[3], row[3])}
💰 مبلغ: {row[4]:,.0f} تومان
📅 تاریخ: {row[5]}
""")
                else:
                    send(chat_id, "❌ سفارشی با این کد یافت نشد")
            except:
                send(chat_id, "❌ کد سفارش اشتباه است")
            user_step.pop(chat_id, None)
            return

        if s == "buy_bulk_qty":
            handle_bulk_qty(chat_id, text)
            return

        if chat_id == ADMIN_ID:
            if handle_admin_product_steps(chat_id, text):
                return

    if chat_id == ADMIN_ID:
        if handle_admin_commands(chat_id, text):
            return

    if text == "/start":
        start(chat_id)
        return

    if text.startswith("/start ref"):
        try:
            ref_id = int(text.replace("/start ref", "").strip())
            add_ref(chat_id, ref_id)
        except:
            pass
        start(chat_id)
        return

    if text == "/admin" and chat_id == ADMIN_ID:
        admin_panel(chat_id)
        return

    start(chat_id)

# =========================
# CALLBACK HANDLER
# =========================

def handle_callback(update):
    q = update.get("callback_query")
    if not q:
        return

    chat_id = q["message"]["chat"]["id"]
    data = q["data"]
    callback_id = q["id"]

    answer_callback(callback_id)

    if is_banned(chat_id) and data != "home":
        return

    # منوی اصلی
    if data == "home":
        start(chat_id)
    elif data == "products":
        products_menu(chat_id)
    elif data == "profile":
        profile(chat_id)
    elif data == "deposit":
        deposit_menu(chat_id)
    elif data == "ref":
        referral_menu(chat_id)
    elif data == "orders":
        orders_menu(chat_id)
    elif data == "track":
        track_order(chat_id)
    elif data == "support":
        support_menu(chat_id)
    elif data == "claim_stars":
        claim_stars(chat_id)
    elif data == "kyc_start":
        kyc_start(chat_id)

    # خرید و فروش ارز
    elif data == "exchange":
        exchange_menu(chat_id)
    elif data == "exchange_buy":
        exchange_buy_menu(chat_id)
    elif data == "exchange_sell":
        exchange_sell_menu(chat_id)

    # پرداخت ارزی - غیرفعال شده
    elif data == "crypto_payment":
        crypto_admin = get_setting("crypto_admin") or "@admin"
        send(chat_id, f"""
💎 <b>پرداخت ارزی</b>

برای پرداخت با ارز دیجیتال با ادمین در ارتباط باشید:
👤 {crypto_admin}

⏰ ساعت پاسخ‌گویی: ۹ صبح تا ۱۱ شب
""", [[btn("🔙 بازگشت به منو", "home", "primary", "5911014767652249510")]])

    # محصولات
    elif data.startswith("product_"):
        pid = int(data.split("_")[1])
        buy_product(chat_id, pid)
    elif data.startswith("confirm_buy_"):
        pid = int(data.split("_")[2])
        confirm_buy(chat_id, pid)
    elif data == "confirm_bulk_buy":
        confirm_bulk_buy_action(chat_id)
    elif data == "confirm_coupon_buy":
        step = user_step.get(chat_id)
        if isinstance(step, dict) and step.get("step") == "coupon_confirm":
            _do_purchase(chat_id, step["pid"], step["title"], step["price"], step["qty"])
            user_step.pop(chat_id, None)

    # لیست قیمت
    elif data == "price_list":
        price_list(chat_id)

    # پنل ادمین
    elif data == "admin_panel":
        admin_panel(chat_id)
    elif data == "admin_orders":
        admin_orders(chat_id)
    elif data == "admin_deposits":
        admin_deposits(chat_id)
    elif data == "admin_kyc_list":
        admin_kyc_list(chat_id)
    elif data == "admin_manual_kyc":
        admin_manual_kyc(chat_id)
    elif data == "admin_stats":
        admin_stats(chat_id)
    elif data == "admin_products":
        admin_products_menu(chat_id)
    elif data == "admin_users":
        admin_users(chat_id)
    elif data == "admin_settings":
        admin_settings(chat_id)
    elif data == "admin_add_product":
        admin_add_product(chat_id)
    elif data == "admin_add_single":
        user_step[chat_id] = {"step": "add_single_title"}
        send(chat_id, "📝 عنوان محصول تکی را وارد کن:")
    elif data == "admin_add_bulk":
        user_step[chat_id] = {"step": "add_bulk_title"}
        send(chat_id, "📝 عنوان محصول عمده را وارد کن:")

    # تأیید/رد سفارش
    elif data.startswith("admin_order_ok_"):
        parts = data.split("_")
        oid, uid = int(parts[3]), int(parts[4])
        admin_approve_order(chat_id, oid, uid)
    elif data.startswith("admin_order_no_"):
        parts = data.split("_")
        oid, uid = int(parts[3]), int(parts[4])
        admin_reject_order(chat_id, oid, uid)

    # تأیید/رد شارژ
    elif data.startswith("admin_dep_ok_"):
        parts = data.split("_")
        did, uid, amount = int(parts[3]), int(parts[4]), float(parts[5])
        admin_approve_deposit(chat_id, did, uid, amount)
    elif data.startswith("admin_dep_no_"):
        parts = data.split("_")
        did, uid = int(parts[3]), int(parts[4])
        admin_reject_deposit(chat_id, did, uid)

    # تأیید/رد KYC
    elif data.startswith("admin_kyc_ok_"):
        parts = data.split("_")
        kid, uid = int(parts[3]), int(parts[4])
        admin_approve_kyc(chat_id, kid, uid)
    elif data.startswith("admin_kyc_no_"):
        parts = data.split("_")
        kid, uid = int(parts[3]), int(parts[4])
        admin_reject_kyc(chat_id, kid, uid)

    # ویرایش محصول
    elif data.startswith("admin_edit_product_"):
        pid = int(data.split("_")[3])
        admin_edit_product(chat_id, pid)
    elif data.startswith("admin_edit_price_"):
        pid = int(data.split("_")[3])
        user_step[chat_id] = {"step": "edit_product_price", "pid": pid}
        send(chat_id, "💰 قیمت جدید را وارد کن:")
    elif data.startswith("admin_edit_title_"):
        pid = int(data.split("_")[3])
        user_step[chat_id] = {"step": "edit_product_title", "pid": pid}
        send(chat_id, "📝 عنوان جدید را وارد کن:")
    elif data.startswith("admin_edit_desc_"):
        pid = int(data.split("_")[3])
        user_step[chat_id] = {"step": "edit_product_desc", "pid": pid}
        send(chat_id, "📄 توضیحات جدید را وارد کن:")
    elif data.startswith("admin_toggle_product_"):
        parts = data.split("_")
        pid, active = int(parts[3]), int(parts[4])
        cur.execute("UPDATE products SET active=? WHERE id=?", (active, pid))
        db.commit()
        status = "فعال ✅" if active else "غیرفعال ❌"
        send(chat_id, f"✅ محصول {status} شد")
        admin_products_menu(chat_id)
    elif data.startswith("admin_delete_product_"):
        pid = int(data.split("_")[3])
        cur.execute("DELETE FROM products WHERE id=?", (pid,))
        db.commit()
        send(chat_id, "🗑 محصول حذف شد")
        admin_products_menu(chat_id)

    # تنظیمات
    elif data == "admin_set_shop_name":
        user_step[chat_id] = {"step": "set_shop_name"}
        send(chat_id, "🏬 نام جدید فروشگاه را وارد کن:")
    elif data == "admin_set_card":
        user_step[chat_id] = {"step": "set_card"}
        send(chat_id, "💳 شماره کارت را وارد کن:")
    elif data == "admin_set_card_owner":
        user_step[chat_id] = {"step": "set_card_owner"}
        send(chat_id, "👤 نام صاحب کارت را وارد کن:")
    elif data == "admin_set_channel":
        user_step[chat_id] = {"step": "set_channel"}
        send(chat_id, """
📢 <b>تنظیم کانال سفارشات</b>

آیدی کانال را وارد کن.
مثال: @mychannel

⚠️ قبل از ثبت، ربات را ادمین کانال کن!
""")
    elif data == "admin_set_support":
        user_step[chat_id] = {"step": "set_support"}
        send(chat_id, "💬 یوزرنیم پشتیبانی را وارد کن (مثال: @support):")
    elif data == "admin_set_botuser":
        user_step[chat_id] = {"step": "set_botuser"}
        send(chat_id, "🤖 یوزرنیم ربات را وارد کن (بدون @):")
    elif data == "admin_set_exchange_admin":
        user_step[chat_id] = {"step": "set_exchange_admin"}
        send(chat_id, "💱 یوزرنیم ادمین خرید/فروش ارز را وارد کن (مثال: @exchangeadmin):", [
            [btn("❌ انصراف", "admin_settings", "danger", "5911438448996131018")]
        ])
    elif data == "admin_set_crypto_admin":
        user_step[chat_id] = {"step": "set_crypto_admin"}
        send(chat_id, "💎 یوزرنیم ادمین پرداخت ارزی را وارد کن (مثال: @cryptoadmin):", [
            [btn("❌ انصراف", "admin_settings", "danger", "5911438448996131018")]
        ])
    elif data == "admin_toggle_kyc":
        current = get_setting("require_kyc") or "0"
        new_val = "0" if current == "1" else "1"
        set_setting("require_kyc", new_val)
        status = "فعال ✅" if new_val == "1" else "غیرفعال ❌"
        send(chat_id, f"✅ KYC اجباری {status} شد")
        admin_settings(chat_id)

    # کانال جوین اجباری
    elif data == "check_join":
        not_joined = check_forced_channels(chat_id)
        if not_joined:
            send_join_required(chat_id, not_joined)
        else:
            start(chat_id)

    # قابلیت‌های ادمین
    elif data == "admin_broadcast":
        admin_broadcast_menu(chat_id)
    elif data == "admin_add_balance":
        admin_add_balance_menu(chat_id)
    elif data == "admin_forced_channels":
        admin_forced_channels(chat_id)
    elif data == "admin_add_fc":
        user_step[chat_id] = {"step": "add_fc_id"}
        send(chat_id, "📌 آیدی کانال را وارد کن (مثال: @mychannel):", [
            [btn("❌ انصراف", "admin_forced_channels", "danger", "5911438448996131018")]
        ])
    elif data.startswith("admin_del_fc_"):
        fid = int(data.split("_")[3])
        cur.execute("DELETE FROM forced_channels WHERE id=?", (fid,))
        db.commit()
        send(chat_id, "✅ کانال حذف شد")
        admin_forced_channels(chat_id)

    elif data == "admin_set_kyc_admin":
        user_step[chat_id] = {"step": "set_kyc_admin"}
        send(chat_id, "🔐 یوزرنیم ادمین احراز را وارد کن (مثال: @adminuser):", [
            [btn("❌ انصراف", "admin_settings", "danger", "5911438448996131018")]
        ])

    elif data.startswith("coupon_buy_"):
        pid = int(data.split("_")[2])
        cur.execute("SELECT id, title, price FROM products WHERE id=? AND active=1", (pid,))
        p = cur.fetchone()
        if p:
            user_step[chat_id] = {"step": "coupon_input", "pid": p[0], "title": p[1], "price": p[2]}
            send(chat_id, f"🎟 کد تخفیف برای <b>{p[1]}</b> را وارد کن:", [
                [btn("❌ انصراف", f"product_{pid}", "danger")]
            ])

    elif data == "admin_search_user":
        admin_search_user_menu(chat_id)
    elif data == "admin_ban_menu":
        admin_ban_menu(chat_id)
    elif data.startswith("toggle_ban_"):
        uid = int(data.split("_")[2])
        cur.execute("SELECT banned FROM users WHERE user_id=?", (uid,))
        row = cur.fetchone()
        if row:
            new_ban = 0 if row[0] else 1
            cur.execute("UPDATE users SET banned=? WHERE user_id=?", (new_ban, uid))
            db.commit()
            action = "⛔ بن شد" if new_ban else "✅ رفع بن شد"
            send(uid, "⛔ شما توسط ادمین مسدود شدید" if new_ban else "✅ مسدودیت شما برداشته شد")
            send(chat_id, f"✅ کاربر {uid} {action}")
    elif data.startswith("quick_addbal_"):
        uid = int(data.split("_")[2])
        user_step[chat_id] = {"step": "quick_addbal_amount", "uid": uid}
        send(chat_id, f"💰 مبلغ افزایش موجودی برای کاربر {uid} (تومان):", [[btn("❌ انصراف", "admin_users", "danger")]])

    elif data == "admin_coupons":
        admin_coupons_menu(chat_id)
    elif data == "admin_add_coupon":
        user_step[chat_id] = {"step": "admin_add_coupon_code"}
        send(chat_id, "🎟 کد کوپن را وارد کن (مثال: DISC20):", [[btn("❌ انصراف", "admin_coupons", "danger")]])
    elif data == "coupon_type_percent":
        step = user_step.get(chat_id, {})
        user_step[chat_id] = {**step, "dtype": "percent", "step": "admin_add_coupon_value"}
        send(chat_id, "درصد تخفیف را وارد کن (مثال: 20):")
    elif data == "coupon_type_fixed":
        step = user_step.get(chat_id, {})
        user_step[chat_id] = {**step, "dtype": "fixed", "step": "admin_add_coupon_value"}
        send(chat_id, "مقدار تخفیف (تومان) را وارد کن:")
    elif data.startswith("admin_del_coupon_"):
        cid = int(data.split("_")[3])
        cur.execute("UPDATE coupons SET active=0 WHERE id=?", (cid,))
        db.commit()
        send(chat_id, "✅ کوپن غیرفعال شد")
        admin_coupons_menu(chat_id)

    elif data == "receiver_type_id_single":
        step = user_step.get(chat_id, {})
        if isinstance(step, dict) and step.get("step") == "add_single_receiver":
            title, price, desc = step["title"], step["price"], step.get("desc", "")
            cur.execute("""
                INSERT INTO products(title, description, price, product_type, style, emoji_id, active, receiver_type)
                VALUES(?,?,?,'single','primary','5913770259755572521',1,'id')
            """, (title, desc, price))
            db.commit()
            send(chat_id, f"✅ محصول تکی <b>{title}</b> با درخواست آیدی دریافت‌کننده اضافه شد!", [
                [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")],
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)
    elif data == "receiver_type_wallet_single":
        step = user_step.get(chat_id, {})
        if isinstance(step, dict) and step.get("step") == "add_single_receiver":
            title, price, desc = step["title"], step["price"], step.get("desc", "")
            cur.execute("""
                INSERT INTO products(title, description, price, product_type, style, emoji_id, active, receiver_type)
                VALUES(?,?,?,'single','primary','5913770259755572521',1,'wallet')
            """, (title, desc, price))
            db.commit()
            send(chat_id, f"✅ محصول تکی <b>{title}</b> با درخواست ولت دریافت‌کننده اضافه شد!", [
                [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")],
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)
    elif data == "receiver_type_none_single":
        step = user_step.get(chat_id, {})
        if isinstance(step, dict) and step.get("step") == "add_single_receiver":
            title, price, desc = step["title"], step["price"], step.get("desc", "")
            cur.execute("""
                INSERT INTO products(title, description, price, product_type, style, emoji_id, active, receiver_type)
                VALUES(?,?,?,'single','primary','5913770259755572521',1,'none')
            """, (title, desc, price))
            db.commit()
            send(chat_id, f"✅ محصول تکی <b>{title}</b> اضافه شد!", [
                [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")],
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)

    elif data == "receiver_type_id_bulk":
        step = user_step.get(chat_id, {})
        if isinstance(step, dict) and step.get("step") == "add_bulk_receiver":
            title = step["title"]
            bulk_list = step["bulk_list"]
            base_price = bulk_list[0]["price"] if bulk_list else 0
            cur.execute("""
                INSERT INTO products(title, description, price, product_type, bulk_prices, style, emoji_id, active, receiver_type)
                VALUES(?,?,?,'bulk',?,'primary','5913770259755572521',1,'id')
            """, (title, "", base_price, json.dumps(bulk_list, ensure_ascii=False)))
            db.commit()
            send(chat_id, f"✅ محصول عمده <b>{title}</b> با درخواست آیدی دریافت‌کننده اضافه شد!", [
                [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")],
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)
    elif data == "receiver_type_wallet_bulk":
        step = user_step.get(chat_id, {})
        if isinstance(step, dict) and step.get("step") == "add_bulk_receiver":
            title = step["title"]
            bulk_list = step["bulk_list"]
            base_price = bulk_list[0]["price"] if bulk_list else 0
            cur.execute("""
                INSERT INTO products(title, description, price, product_type, bulk_prices, style, emoji_id, active, receiver_type)
                VALUES(?,?,?,'bulk',?,'primary','5913770259755572521',1,'wallet')
            """, (title, "", base_price, json.dumps(bulk_list, ensure_ascii=False)))
            db.commit()
            send(chat_id, f"✅ محصول عمده <b>{title}</b> با درخواست ولت دریافت‌کننده اضافه شد!", [
                [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")],
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)
    elif data == "receiver_type_none_bulk":
        step = user_step.get(chat_id, {})
        if isinstance(step, dict) and step.get("step") == "add_bulk_receiver":
            title = step["title"]
            bulk_list = step["bulk_list"]
            base_price = bulk_list[0]["price"] if bulk_list else 0
            cur.execute("""
                INSERT INTO products(title, description, price, product_type, bulk_prices, style, emoji_id, active, receiver_type)
                VALUES(?,?,?,'bulk',?,'primary','5913770259755572521',1,'none')
            """, (title, "", base_price, json.dumps(bulk_list, ensure_ascii=False)))
            db.commit()
            send(chat_id, f"✅ محصول عمده <b>{title}</b> با {len(bulk_list)} تیر قیمتی اضافه شد!", [
                [btn("🛒 مدیریت محصولات", "admin_products", "primary", "5913770259755572521")],
                [btn("🔙 پنل ادمین", "admin_panel", "danger", "5911438448996131018")]
            ])
            user_step.pop(chat_id, None)

    elif data == "admin_display_prices":
        admin_display_prices(chat_id)
    elif data.startswith("edit_dp_"):
        rid = int(data.split("_")[2])
        cur.execute("SELECT item_name, price FROM display_prices WHERE id=?", (rid,))
        row = cur.fetchone()
        if row:
            user_step[chat_id] = {"step": "edit_dp_price", "rid": rid, "name": row[0]}
            send(chat_id, f"✏️ قیمت جدید برای <b>{row[0]}</b> را وارد کن:\n\nقیمت فعلی: {row[1]} تومان", [
                [btn("❌ انصراف", "admin_display_prices", "danger")]
            ])

# =========================
# GET UPDATES
# =========================

def get_updates(offset=None):
    try:
        return requests.get(
            URL + "/getUpdates",
            params={"offset": offset, "timeout": 30},
            timeout=35
        ).json()
    except:
        return {"result": []}

# =========================
# MAIN LOOP
# =========================

def main():
    offset = None
    print("✅ BOT STARTED...")

    while True:
        try:
            updates = get_updates(offset)

            for u in updates.get("result", []):
                offset = u["update_id"] + 1

                try:
                    if "callback_query" in u:
                        handle_callback(u)
                    elif "message" in u:
                        handle_message(u)
                except Exception as e:
                    print(f"Update error: {e}")

        except Exception as e:
            print(f"Main error: {e}")
            time.sleep(3)

        time.sleep(0.2)

if __name__ == "__main__":
    main()