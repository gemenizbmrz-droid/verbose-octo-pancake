import asyncio
import json
import os
import random
import time

from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, PreCheckoutQuery
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, ContextTypes, filters,
    PreCheckoutQueryHandler,
)

TOKEN          = "8305188157:AAFjCZGT6-I3fpysNrdZBvRy6p-1kuHQp3c"
OWNER_ID       = 8547898258
DB_FILE        = "data.json"
DAILY_BONUS    = 2500
BONUS_COOLDOWN = 86400

MINES_MULT  = [1.00,1.33,1.65,2.10,2.70,3.50,4.50,6.00,8.00,10.00,
               13.00,17.00,22.00,30.00,40.00,55.00,75.00,100.00]
MINES_COUNT = 7
GRID_SIZE   = 25

# ── Пакеты доната ────────────────────────────
DONATE_PACKAGES = [
    {"inter": 10_000,   "stars": 5,    "label": "🌱 Стартовый"},
    {"inter": 50_000,   "stars": 25,   "label": "⚡ Популярный"},
    {"inter": 100_000,  "stars": 50,   "label": "🔥 Горящий"},
    {"inter": 200_000,  "stars": 100,  "label": "💎 Премиум"},
    {"inter": 500_000,  "stars": 250,  "label": "👑 VIP"},
    {"inter": 1_000_000,"stars": 500,  "label": "🚀 Легенда"},
]

# ── DB ───────────────────────────────────────
def load_db():
    if not os.path.exists(DB_FILE): return {}
    with open(DB_FILE,"r",encoding="utf-8") as f: return json.load(f)

def save_db(db):
    with open(DB_FILE,"w",encoding="utf-8") as f: json.dump(db,f,ensure_ascii=False,indent=2)

def get_user(db, uid, name):
    k = str(uid)
    if k not in db:
        db[k] = {"username": name, "balance": 0, "last_bonus": 0, "mines": None, "uid": uid, "gram": 0}
    else:
        db[k]["username"] = name or db[k].get("username","")
        db[k]["uid"] = uid
        if "mines" not in db[k]: db[k]["mines"] = None
        if "gram"  not in db[k]: db[k]["gram"]  = 0
    return db[k]

def find_by_username(db, username):
    username = username.lstrip("@").lower()
    for k, v in db.items():
        if v.get("username","").lower() == username:
            return k, v
    return None, None

# ── UTILS ────────────────────────────────────
def fmt(n): return f"{int(n):,}".replace(",", " ")

def link(usr):
    """Красивое упоминание: синее имя со ссылкой на TG аккаунт."""
    name    = usr.get("username","")
    uid     = usr.get("uid", 0)
    display = name if name else "игрок"
    return f"[{display}](tg://user?id={uid})"

def can_bonus(u): return time.time() - u["last_bonus"] >= BONUS_COOLDOWN

def time_left(u):
    r = BONUS_COOLDOWN - (time.time() - u["last_bonus"])
    if r <= 0: return "0ч 0м"
    return f"{int(r//3600)}ч {int((r%3600)//60)}м"

def is_admin(uid): return uid == OWNER_ID

# ── ADMIN PANEL ──────────────────────────────
def admin_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💸 Выдать GRAM по @username", callback_data="adm_gram_prompt")],
        [InlineKeyboardButton("🗑 Обнулить баланс",          callback_data="adm_zero_prompt")],
        [InlineKeyboardButton("➕ Начислить Inter себе",     callback_data="adm_give_prompt")],
        [InlineKeyboardButton("📊 Статистика",               callback_data="adm_stats")],
    ])

async def cmd_admin(update: Update, ctx):
    u = update.effective_user
    if not is_admin(u.id):
        await update.message.reply_text("❌ Нет доступа."); return

    db = load_db()
    users_count = len(db)
    total_inter = sum(v.get("balance",0) for v in db.values())

    await update.message.reply_text(
        "👑 *АДМИН-ПАНЕЛЬ*\n"
        "━━━━━━━━━━━━━━━━━━━\n\n"
        f"👥 Пользователей: `{users_count}`\n"
        f"💰 Inter в обороте: `{fmt(total_inter)}`\n\n"
        "━━━━━━━━━━━━━━━━━━━\n"
        "Выбери действие:",
        parse_mode="Markdown",
        reply_markup=admin_keyboard()
    )

async def cb_admin(update: Update, ctx):
    q = update.callback_query
    u = q.from_user
    if not is_admin(u.id):
        await q.answer("Нет доступа", show_alert=True); return
    await q.answer()
    data = q.data

    if data == "adm_zero_prompt":
        await q.edit_message_text(
            "🗑 *Обнуление баланса*\n\n"
            "Напиши в чат:\n"
            "`обнулить @username`",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("← Назад", callback_data="adm_back")
            ]])
        )
    elif data == "adm_give_prompt":
        await q.edit_message_text(
            "➕ *Начислить Inter себе*\n\n"
            "Напиши в чат:\n"
            "`выдать <сумма>`\n\n"
            "Например: `выдать 100000`",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("← Назад", callback_data="adm_back")
            ]])
        )
    elif data == "adm_gram_prompt":
        await q.edit_message_text(
            "💸 *Выдать GRAM по @username*\n\n"
            "Напиши в чат:\n"
            "`грам @username <сумма>`\n\n"
            "Например: `грам @mrz 5000`\n\n"
            "_(Пользователь получит GRAM на баланс)_",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("← Назад", callback_data="adm_back")
            ]])
        )
    elif data == "adm_stats":
        db = load_db()
        users_count = len(db)
        total_inter = sum(v.get("balance",0) for v in db.values())
        total_gram  = sum(v.get("gram",0)    for v in db.values())
        top = sorted(db.values(), key=lambda x: x.get("balance",0), reverse=True)[:5]
        top_text = ""
        for i, v in enumerate(top, 1):
            n = v.get("username","???")
            b = v.get("balance",0)
            top_text += f"  {i}. @{n} — `{fmt(b)} Inter`\n"

        await q.edit_message_text(
            "📊 *СТАТИСТИКА*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"👥 Всего игроков: `{users_count}`\n"
            f"💰 Inter в обороте: `{fmt(total_inter)}`\n"
            f"🏦 GRAM выдано: `{fmt(total_gram)}`\n\n"
            "🏆 *Топ-5 богачей:*\n"
            f"{top_text}\n"
            "━━━━━━━━━━━━━━━━━━━",
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton("← Назад", callback_data="adm_back")
            ]])
        )
    elif data == "adm_back":
        db = load_db()
        users_count = len(db)
        total_inter = sum(v.get("balance",0) for v in db.values())
        await q.edit_message_text(
            "👑 *АДМИН-ПАНЕЛЬ*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"👥 Пользователей: `{users_count}`\n"
            f"💰 Inter в обороте: `{fmt(total_inter)}`\n\n"
            "━━━━━━━━━━━━━━━━━━━\n"
            "Выбери действие:",
            parse_mode="Markdown",
            reply_markup=admin_keyboard()
        )

async def cmd_obnu(update: Update, ctx):
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if not args:
        await update.message.reply_text("Укажи: `обнулить @username`", parse_mode="Markdown"); return

    db = load_db()
    uid_k, usr = find_by_username(db, args[0])
    if not usr:
        await update.message.reply_text(f"❌ Пользователь `{args[0]}` не найден.", parse_mode="Markdown"); return

    old_bal = usr["balance"]
    usr["balance"] = 0
    save_db(db)
    await update.message.reply_text(
        f"✅ Баланс `@{usr['username']}` обнулён.\n"
        f"Было: `{fmt(old_bal)} Inter`",
        parse_mode="Markdown"
    )

async def cmd_vydat(update: Update, ctx):
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("Укажи: `выдать <сумма>`", parse_mode="Markdown"); return

    amount = int(args[0])
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    usr["balance"] += amount
    save_db(db)
    await update.message.reply_text(
        f"➕ Начислено: `+{fmt(amount)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

async def cmd_gram(update: Update, ctx):
    """Выдать GRAM пользователю по @username (только для админа)."""
    u = update.effective_user
    if not is_admin(u.id): return
    args = ctx.args
    if len(args) < 2 or not args[1].isdigit():
        await update.message.reply_text(
            "Укажи: `грам @username <сумма>`\n"
            "Пример: `грам @mrz 5000`",
            parse_mode="Markdown"
        ); return

    amount = int(args[1])
    db = load_db()
    uid_k, target = find_by_username(db, args[0])
    if not target:
        await update.message.reply_text(f"❌ Пользователь `{args[0]}` не найден.", parse_mode="Markdown"); return

    target["gram"] = target.get("gram", 0) + amount
    save_db(db)

    await update.message.reply_text(
        f"✅ *GRAM выдан!*\n\n"
        f"👤 Получатель: `@{target['username']}`\n"
        f"🏦 Сумма: `{fmt(amount)} GRAM`\n"
        f"💼 Итого GRAM: `{fmt(target['gram'])} GRAM`",
        parse_mode="Markdown"
    )

    # Уведомление пользователю
    try:
        await ctx.bot.send_message(
            chat_id=target["uid"],
            text=f"💸 *Тебе выдан GRAM!*\n\n"
                 f"🏦 Сумма: `{fmt(amount)} GRAM`\n"
                 f"💼 Твой баланс GRAM: `{fmt(target['gram'])} GRAM`",
            parse_mode="Markdown"
        )
    except Exception:
        pass

# ── /start ───────────────────────────────────
async def cmd_start(update: Update, ctx):
    u = update.effective_user
    db = load_db(); get_user(db, u.id, u.username or u.first_name); save_db(db)

    kbd = InlineKeyboardMarkup([
        [InlineKeyboardButton("💎 Купить Inter", callback_data="donate_menu")],
    ])

    await update.message.reply_text(
        "💎 *INTER Casino*\n\n"
        "Валюта чата — *Inter* 🪙\n\n"
        "🎮 *Игры:*\n"
        "🎰 Слоты  •  📈 Краш  •  💣 Мины\n\n"
        "📋 *Команды:*\n"
        "`б` — баланс\n"
        "`бонус` — ежедневный бонус\n"
        "`слоты <сумма>`\n"
        "`краш <сумма> <коэф>`\n"
        "`мины <сумма>`\n\n"
        "Удачи! 🍀",
        parse_mode="Markdown",
        reply_markup=kbd
    )

# ── БАЛАНС ───────────────────────────────────
async def cmd_balance(update: Update, ctx):
    u = update.effective_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    save_db(db)

    kbd = None; extra = ""
    if can_bonus(usr):
        extra = "\n🎁 *Доступен ежедневный бонус!*"
        kbd = InlineKeyboardMarkup([[
            InlineKeyboardButton("🎁 Забрать 2 500 Inter", callback_data="claim_bonus")
        ]])

    gram_line = ""
    if usr.get("gram", 0) > 0:
        gram_line = f"\n🏦 GRAM: `{fmt(usr['gram'])} GRAM`"

    text = (
        f"{link(usr)}\n"
        f"💰 Баланс: `{fmt(usr['balance'])} Inter`"
        f"{gram_line}"
        f"{extra}"
    )
    await update.message.reply_text(text, parse_mode="Markdown", reply_markup=kbd)

# ── БОНУС ────────────────────────────────────
async def cmd_bonus(update: Update, ctx):
    u = update.effective_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if not can_bonus(usr):
        await update.message.reply_text(
            f"⏳ *Бонус уже получен!*\n"
            f"💰 Баланс: `{fmt(usr['balance'])} Inter`\n"
            f"🕐 Следующий через: `{time_left(usr)}`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] += DAILY_BONUS
    usr["last_bonus"] = time.time()
    save_db(db)
    await update.message.reply_text(
        f"{link(usr)}, вы забрали бонус!\n"
        f"💰 Сумма: `{fmt(DAILY_BONUS)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

async def cb_bonus(update: Update, ctx):
    q = update.callback_query; await q.answer()
    u = q.from_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if not can_bonus(usr):
        await q.edit_message_text(
            f"⏳ *Бонус уже получен!*\n"
            f"💰 Баланс: `{fmt(usr['balance'])} Inter`\n"
            f"🕐 Следующий через: `{time_left(usr)}`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] += DAILY_BONUS
    usr["last_bonus"] = time.time()
    save_db(db)
    await q.edit_message_text(
        f"{link(usr)}, вы забрали бонус!\n"
        f"💰 Сумма: `{fmt(DAILY_BONUS)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

# ── ДОНАТ МЕНЮ ───────────────────────────────
def donate_keyboard():
    rows = []
    for i, pkg in enumerate(DONATE_PACKAGES):
        rows.append([InlineKeyboardButton(
            f"{pkg['label']}  {fmt(pkg['inter'])} Inter — {pkg['stars']} ⭐",
            callback_data=f"buy_{i}"
        )])
    return InlineKeyboardMarkup(rows)

async def cmd_donate(update: Update, ctx):
    u = update.effective_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    save_db(db)

    await update.message.reply_text(
        "💎 *Купить Inter*\n"
        "━━━━━━━━━━━━━━━━━━━\n\n"
        f"Твой баланс: `{fmt(usr['balance'])} Inter`\n\n"
        "Выбери пакет — оплата звёздами Telegram ⭐:\n",
        parse_mode="Markdown",
        reply_markup=donate_keyboard()
    )

async def cb_donate(update: Update, ctx):
    q = update.callback_query
    data = q.data

    if data == "donate_menu":
        await q.answer()
        u = q.from_user
        db = load_db()
        usr = get_user(db, u.id, u.username or u.first_name)
        save_db(db)
        await q.edit_message_text(
            "💎 *Купить Inter*\n"
            "━━━━━━━━━━━━━━━━━━━\n\n"
            f"Твой баланс: `{fmt(usr['balance'])} Inter`\n\n"
            "Выбери пакет — оплата звёздами Telegram ⭐:\n",
            parse_mode="Markdown",
            reply_markup=donate_keyboard()
        )
        return

    if data.startswith("buy_"):
        await q.answer()
        idx = int(data[4:])
        pkg = DONATE_PACKAGES[idx]

        await ctx.bot.send_invoice(
            chat_id=q.from_user.id,
            title=f"{pkg['label']} — {fmt(pkg['inter'])} Inter",
            description=(
                f"Вы получите {fmt(pkg['inter'])} Inter на баланс в INTER Casino.\n"
                f"Оплата: {pkg['stars']} звёзд Telegram ⭐"
            ),
            payload=f"inter_{idx}_{q.from_user.id}",
            currency="XTR",
            prices=[LabeledPrice(label=f"{fmt(pkg['inter'])} Inter", amount=pkg["stars"])],
            provider_token="",
        )

async def precheckout(update: Update, ctx):
    query = update.pre_checkout_query
    await query.answer(ok=True)

async def successful_payment(update: Update, ctx):
    u = update.effective_user
    payment = update.message.successful_payment
    payload = payment.invoice_payload  # inter_{idx}_{uid}

    parts = payload.split("_")
    idx = int(parts[1])
    pkg = DONATE_PACKAGES[idx]
    stars = pkg["stars"]
    inter = pkg["inter"]

    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    usr["balance"] += inter
    save_db(db)

    # Подтверждение пользователю
    await update.message.reply_text(
        f"✅ *Оплата прошла!*\n\n"
        f"💎 Пакет: {pkg['label']}\n"
        f"⭐ Звёзд потрачено: `{stars}`\n"
        f"➕ Начислено: `{fmt(inter)} Inter`\n"
        f"💼 Баланс: `{fmt(usr['balance'])} Inter`\n\n"
        f"Спасибо за поддержку! 🙏",
        parse_mode="Markdown"
    )

    # Уведомление админу
    try:
        name = u.username or u.first_name or str(u.id)
        await ctx.bot.send_message(
            chat_id=OWNER_ID,
            text=(
                f"💸 *НОВЫЙ ДОНАТ!*\n"
                f"━━━━━━━━━━━━━━━━━━━\n\n"
                f"👤 Пользователь: [{name}](tg://user?id={u.id})\n"
                f"🆔 ID: `{u.id}`\n"
                f"📦 Пакет: {pkg['label']}\n"
                f"⭐ Сумма: `{stars} звёзд`\n"
                f"💰 Inter выдано: `{fmt(inter)}`\n"
                f"💼 Баланс игрока: `{fmt(usr['balance'])} Inter`\n\n"
                f"━━━━━━━━━━━━━━━━━━━"
            ),
            parse_mode="Markdown",
            reply_markup=InlineKeyboardMarkup([[
                InlineKeyboardButton(
                    f"💸 Выдать GRAM @{name}",
                    callback_data=f"adm_gram_user_{u.id}"
                )
            ]])
        )
    except Exception:
        pass

async def cb_gram_user(update: Update, ctx):
    """Быстрая выдача GRAM из уведомления о донате."""
    q = update.callback_query
    u = q.from_user
    if not is_admin(u.id):
        await q.answer("Нет доступа", show_alert=True); return
    await q.answer()

    data = q.data  # adm_gram_user_{uid}
    target_uid = int(data.split("_")[-1])

    db = load_db()
    target = db.get(str(target_uid))
    if not target:
        await q.edit_message_text("❌ Пользователь не найден в базе."); return

    uname = target.get("username","???")
    await q.edit_message_text(
        f"💸 *Выдать GRAM → @{uname}*\n\n"
        f"Напиши в чат:\n"
        f"`грам @{uname} <сумма>`\n\n"
        f"Например: `грам @{uname} 5000`",
        parse_mode="Markdown"
    )

# ── СЛОТЫ ────────────────────────────────────
SLOT_SYMS = ["💎","🍒","🍋","🔔","⭐","💀"]
SLOT_W    = [5,20,20,20,20,15]
SLOT_PAY  = {"💎":20,"🍒":5,"🍋":4,"🔔":4,"⭐":6}

async def cmd_slots(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("🎰 Укажи ставку: `слоты 500`", parse_mode="Markdown"); return
    bet = int(args[0])
    if bet < 1: await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    r1,r2,r3 = random.choices(SLOT_SYMS, weights=SLOT_W, k=3)
    if r1==r2==r3:
        if r1=="💀":
            usr["balance"] -= bet
            result = f"{link(usr)}, вы проиграли!\n💸 Ставка: `{fmt(bet)} Inter`"
            icons = "💀 💀 💀"
        else:
            mult=SLOT_PAY[r1]; profit=bet*mult-bet; usr["balance"]+=profit
            result = f"{link(usr)}, вы выиграли!\n💰 Сумма: `{fmt(profit)} Inter`"
            icons = f"{r1} {r2} {r3}"
    elif r1==r2 or r2==r3 or r1==r3:
        profit=int(bet*0.5); usr["balance"]+=profit
        result = f"{link(usr)}, вы выиграли!\n💰 Сумма: `{fmt(profit)} Inter`"
        icons = f"{r1} {r2} {r3}"
    else:
        usr["balance"]-=bet
        result = f"{link(usr)}, вы проиграли!\n💸 Ставка: `{fmt(bet)} Inter`"
        icons = f"{r1} {r2} {r3}"
    save_db(db)
    await update.message.reply_text(
        f"🎰 *СЛОТЫ*\n\n{result}\n\n{icons}\n\n💼 Баланс: `{fmt(usr['balance'])} Inter`",
        parse_mode="Markdown"
    )

# ── КРАШ ─────────────────────────────────────
def crash_point():
    r = random.random()
    if r < 0.12: return round(random.uniform(1.00,1.30),2)
    if r < 0.30: return round(random.uniform(1.30,2.00),2)
    if r < 0.65: return round(random.uniform(2.00,6.00),2)
    return round(random.uniform(6.00,30.0),2)

def bar(val):
    filled = min(int(val/1.8),12)
    return "█"*filled+"░"*(12-filled)

async def cmd_crash(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if len(args) < 2:
        await update.message.reply_text("📈 Укажи ставку и коэффициент:\n`краш 500 2.5`", parse_mode="Markdown"); return
    if not args[0].isdigit():
        await update.message.reply_text("❌ Ставка — целое число"); return
    bet = int(args[0])
    try: target = float(args[1].replace(",","."))
    except: await update.message.reply_text("❌ Коэффициент — число, например `2.5`", parse_mode="Markdown"); return
    if bet < 1: await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    if target < 1.01: await update.message.reply_text("❌ Минимальный коэффициент: 1.01"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return

    cap = crash_point()

    def frame(val):
        return (
            f"📈 *КРАШ*\n\n"
            f"{link(usr)}\n"
            f"💰 Ставка: `{fmt(bet)} Inter`\n"
            f"🎯 Цель: `{target:.2f}×`\n\n"
            f"🚀 `{val:.2f}×`  {bar(val)}"
        )

    msg = await update.message.reply_text(frame(1.00), parse_mode="Markdown")
    stop_at = min(cap, target)
    anim = [round(1.0+(stop_at-1.0)*i/8, 2) for i in range(1, 9)]
    for val in anim:
        await asyncio.sleep(0.5)
        try: await msg.edit_text(frame(val), parse_mode="Markdown")
        except: pass
    await asyncio.sleep(0.35)

    if cap >= target:
        profit = int(bet*target)-bet
        usr["balance"] += profit; save_db(db)
        await msg.edit_text(
            f"📈 *КРАШ*\n\n"
            f"{link(usr)}, вы выиграли!\n"
            f"💰 Сумма: `{fmt(profit)} Inter`\n\n"
            f"💥 Краш на: `{cap:.2f}×`\n"
            f"✅ Вышел на `{target:.2f}×` — вовремя!\n\n"
            f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        )
    else:
        usr["balance"] -= bet; save_db(db)
        await msg.edit_text(
            f"📈 *КРАШ*\n\n"
            f"{link(usr)}, вы проиграли!\n"
            f"💸 Ставка: `{fmt(bet)} Inter`\n\n"
            f"💥 Краш на: `{cap:.2f}×`\n"
            f"❌ Хотел `{target:.2f}×` — не успел!\n\n"
            f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        )

# ── МИНЫ ─────────────────────────────────────
def mines_kbd(session, reveal=False):
    mines_set  = set(session["mines"])
    opened_set = set(session["opened"])
    rows = []
    for row in range(5):
        btns = []
        for col in range(5):
            idx = row*5+col
            if idx in opened_set:
                btns.append(InlineKeyboardButton("✅", callback_data="mn_no"))
            elif reveal:
                btns.append(InlineKeyboardButton("💣" if idx in mines_set else "✅", callback_data="mn_no"))
            else:
                btns.append(InlineKeyboardButton("❓", callback_data=f"mn_{idx}"))
        rows.append(btns)

    if not reveal and session.get("active") and session["opened"]:
        step = len(session["opened"])
        mult = MINES_MULT[min(step, len(MINES_MULT)-1)]
        win  = int(session["bet"]*mult)
        rows.append([InlineKeyboardButton(
            f"💰 Забрать {fmt(win)} Inter (×{mult})", callback_data="mn_cash"
        )])
    return InlineKeyboardMarkup(rows)

def mines_text(session, usr):
    step = len(session["opened"])
    mult = MINES_MULT[min(step, len(MINES_MULT)-1)]
    nxt  = MINES_MULT[min(step+1, len(MINES_MULT)-1)]
    win  = int(session["bet"]*mult)
    return (
        f"💣 *МИНЫ*\n\n"
        f"{link(usr)}\n"
        f"💸 Ставка: `{fmt(session['bet'])} Inter`\n"
        f"✅ Открыто: `{step}` клеток\n"
        f"📊 Текущий ×: `{mult}`\n"
        f"⬆️ Следующий ×: `{nxt}`\n"
        f"💼 Потенциал: `{fmt(win)} Inter`\n\n"
        f"Нажми ❓ чтобы открыть клетку"
    )

async def cmd_mines(update: Update, ctx):
    u = update.effective_user; args = ctx.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("💣 Укажи ставку: `мины 500`", parse_mode="Markdown"); return
    bet = int(args[0])
    if bet < 1: await update.message.reply_text("❌ Минимальная ставка: 1 Inter"); return
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    if usr["balance"] < bet:
        await update.message.reply_text(
            f"❌ Недостаточно Inter!\n💰 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown"
        ); save_db(db); return
    usr["balance"] -= bet
    usr["mines"] = {"bet": bet, "mines": random.sample(range(GRID_SIZE), MINES_COUNT), "opened": [], "active": True}
    save_db(db)
    await update.message.reply_text(mines_text(usr["mines"], usr), parse_mode="Markdown", reply_markup=mines_kbd(usr["mines"]))

async def cb_mines(update: Update, ctx):
    q = update.callback_query; await q.answer()
    u = q.from_user
    db = load_db()
    usr = get_user(db, u.id, u.username or u.first_name)
    session = usr.get("mines")
    if not session or not session.get("active"):
        await q.answer("Нет активной игры. Начни: мины <сумма>", show_alert=True); return
    data = q.data
    if data == "mn_no": return

    if data == "mn_cash":
        step = len(session["opened"])
        mult = MINES_MULT[min(step, len(MINES_MULT)-1)]
        win  = int(session["bet"]*mult)
        profit = win - session["bet"]
        usr["balance"] += win
        session["active"] = False
        save_db(db)
        await q.edit_message_text(
            f"💣 *МИНЫ*\n\n"
            f"{link(usr)}, вы забрали выигрыш!\n"
            f"💰 Сумма: `{fmt(profit)} Inter`\n\n"
            f"✅ Открыто: `{step}` клеток  🏆 ×{mult}\n\n"
            f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
            parse_mode="Markdown", reply_markup=mines_kbd(session, reveal=True)
        ); return

    if data.startswith("mn_"):
        idx = int(data[3:])
        if idx in session["opened"]: return
        if idx in session["mines"]:
            session["active"] = False
            save_db(db)
            await q.edit_message_text(
                f"💣 *МИНЫ*\n\n"
                f"{link(usr)}, вы проиграли!\n"
                f"💸 Ставка: `{fmt(session['bet'])} Inter`\n\n"
                f"💥 Попал на мину!\n\n"
                f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
                parse_mode="Markdown", reply_markup=mines_kbd(session, reveal=True)
            )
            await q.answer("💥 БУМ! Мина!", show_alert=True)
        else:
            session["opened"].append(idx)
            step = len(session["opened"])
            safe_left = GRID_SIZE - MINES_COUNT - step
            if safe_left == 0:
                mult = MINES_MULT[min(step, len(MINES_MULT)-1)]
                win  = int(session["bet"]*mult)
                profit = win - session["bet"]
                usr["balance"] += win
                session["active"] = False
                save_db(db)
                await q.edit_message_text(
                    f"💣 *МИНЫ*\n\n"
                    f"{link(usr)}, вы забрали выигрыш!\n"
                    f"💰 Сумма: `{fmt(profit)} Inter`\n\n"
                    f"🏆 Все безопасные клетки открыты! ×{mult}\n\n"
                    f"💼 Баланс: `{fmt(usr['balance'])} Inter`",
                    parse_mode="Markdown", reply_markup=mines_kbd(session, reveal=True)
                )
            else:
                save_db(db)
                await q.edit_message_text(
                    mines_text(session, usr),
                    parse_mode="Markdown", reply_markup=mines_kbd(session)
                )

# ── ROUTER ───────────────────────────────────
async def router(update: Update, ctx):
    if not update.message or not update.message.text: return
    txt = update.message.text.strip()
    tl  = txt.lower()

    if tl == "б":                   await cmd_balance(update, ctx)
    elif tl == "бонус":             await cmd_bonus(update, ctx)
    elif tl == "админ":             await cmd_admin(update, ctx)
    elif tl.startswith("слоты "):
        ctx.args = tl.split()[1:]; await cmd_slots(update, ctx)
    elif tl.startswith("краш "):
        ctx.args = tl.split()[1:]; await cmd_crash(update, ctx)
    elif tl.startswith("мины "):
        ctx.args = tl.split()[1:]; await cmd_mines(update, ctx)
    elif tl.startswith("обнулить "):
        ctx.args = txt.split()[1:]; await cmd_obnu(update, ctx)
    elif tl.startswith("выдать "):
        ctx.args = tl.split()[1:]; await cmd_vydat(update, ctx)
    elif tl.startswith("грам "):
        ctx.args = txt.split()[1:]; await cmd_gram(update, ctx)
    elif tl == "слоты": await update.message.reply_text("💡 Пример: `слоты 500`", parse_mode="Markdown")
    elif tl == "краш":  await update.message.reply_text("💡 Пример: `краш 500 2.5`", parse_mode="Markdown")
    elif tl == "мины":  await update.message.reply_text("💡 Пример: `мины 500`", parse_mode="Markdown")

# ── MAIN ─────────────────────────────────────
def main():
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start",   cmd_start))
    app.add_handler(CommandHandler("donate",  cmd_donate))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CallbackQueryHandler(cb_bonus,     pattern="^claim_bonus$"))
    app.add_handler(CallbackQueryHandler(cb_admin,     pattern="^adm_(zero|give|gram_prompt|stats|back)"))
    app.add_handler(CallbackQueryHandler(cb_gram_user, pattern="^adm_gram_user_"))
    app.add_handler(CallbackQueryHandler(cb_donate,    pattern="^(donate_menu|buy_)"))
    app.add_handler(CallbackQueryHandler(cb_mines,     pattern="^mn_"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, router))
    print("✅ InterBot запущен!")
    app.run_polling(allowed_updates=Update.ALL_TYPES, drop_pending_updates=True)

if __name__ == "__main__":
    main()
