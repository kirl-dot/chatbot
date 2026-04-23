import os
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
import database as db

logger = logging.getLogger(__name__)
ADMIN_IDS = [int(x) for x in os.environ.get("ADMIN_IDS", "7015237625").split(",") if x.strip().isdigit()]

# Per-admin state machine
_state: dict[int, dict] = {}


def is_admin(uid: int) -> bool:
    return uid in ADMIN_IDS


# ─────────────────────────────── MAIN PANEL ───────────────────────────────────

async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        msg = update.message or update.callback_query.message
        await msg.reply_text("❌ Нет доступа.")
        return

    _state.pop(uid, None)  # clear any pending state
    total   = await db.get_users_count()
    stats   = await db.get_purchases_stats()
    unlims  = await db.get_unlimited_count()
    bot_name = await db.get_setting("bot_name")
    purchases_cnt = stats[0] or 0
    stars_total   = stats[1] or 0

    text = (
        f"🔧 *Панель администратора*\n\n"
        f"Бот: *{bot_name}*\n"
        f"👥 Пользователей: *{total}*\n"
        f"♾ С безлимитом: *{unlims}*\n"
        f"💳 Покупок: *{purchases_cnt}* на *{stars_total}⭐*"
    )
    kb = [
        [InlineKeyboardButton("👤 Пользователь",   callback_data="adm:user")],
        [InlineKeyboardButton("⚙️ Настройки цен", callback_data="adm:prices"),
         InlineKeyboardButton("🤖 Настройки AI",  callback_data="adm:ai")],
        [InlineKeyboardButton("📊 Статистика",    callback_data="adm:stats")],
        [InlineKeyboardButton("❌ Закрыть",        callback_data="adm:close")],
    ]
    await _reply(update, text, kb)


# ─────────────────────────────── USER SECTION ─────────────────────────────────

async def user_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [
        [InlineKeyboardButton("🎁 Дать токены",     callback_data="adm:do:give_tok")],
        [InlineKeyboardButton("🖼 Дать генерации",  callback_data="adm:do:give_gen")],
        [InlineKeyboardButton("♾ Дать безлимит",   callback_data="adm:do:give_unlim")],
        [InlineKeyboardButton("💸 Возврат средств", callback_data="adm:do:refund")],
        [InlineKeyboardButton("🔍 Инфо о юзере",   callback_data="adm:do:info")],
        [InlineKeyboardButton("⬅️ Назад",            callback_data="adm:main")],
    ]
    await q.edit_message_text("👤 *Управление пользователями*\n\nВыбери действие:",
                              parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))


# ─────────────────────────────── PRICES ──────────────────────────────────────

async def prices_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    img_p   = await db.get_setting("img_price")
    tok_p   = await db.get_setting("tok_price")
    unlim_p = await db.get_setting("unlimited_price")
    rh      = await db.get_setting("restore_hours")
    ra      = await db.get_setting("restore_amount")
    disc    = await db.get_setting("discount_pct")
    kb = [
        [InlineKeyboardButton(f"🖼 Цена генерации: {img_p}⭐",    callback_data="adm:do:set:img_price")],
        [InlineKeyboardButton(f"💬 Цена токена: {tok_p}⭐",       callback_data="adm:do:set:tok_price")],
        [InlineKeyboardButton(f"♾ Цена безлимита: {unlim_p}⭐",  callback_data="adm:do:set:unlimited_price")],
        [InlineKeyboardButton(f"⏱ Часов до восст.: {rh}ч",       callback_data="adm:do:set:restore_hours")],
        [InlineKeyboardButton(f"🔋 Кол-во восст.: {ra} tok",      callback_data="adm:do:set:restore_amount")],
        [InlineKeyboardButton(f"💰 Скидка за шаг: {disc}%",      callback_data="adm:do:set:discount_pct")],
        [InlineKeyboardButton("⬅️ Назад",                          callback_data="adm:main")],
    ]
    await q.edit_message_text("⚙️ *Настройки цен*\n\nНажми на параметр:",
                              parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))


# ─────────────────────────────── AI SETTINGS ─────────────────────────────────

async def ai_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    tpw    = await db.get_setting("token_per_word")
    tmin   = await db.get_setting("token_min_cost")
    prompt = await db.get_setting("chat_prompt")
    short_prompt = prompt[:60] + "..." if len(prompt) > 60 else prompt
    kb = [
        [InlineKeyboardButton(f"📝 Промт AI (изменить)", callback_data="adm:do:set:chat_prompt")],
        [InlineKeyboardButton(f"📏 Токенов/слово: {tpw}", callback_data="adm:do:set:token_per_word")],
        [InlineKeyboardButton(f"⬇️ Мин. стоимость: {tmin}", callback_data="adm:do:set:token_min_cost")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="adm:main")],
    ]
    await q.edit_message_text(
        f"🤖 *Настройки AI*\n\n"
        f"Текущий промт:\n`{short_prompt}`",
        parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)
    )


# ─────────────────────────────── STATS ───────────────────────────────────────

async def stats_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    total  = await db.get_users_count()
    stats  = await db.get_purchases_stats()
    unlims = await db.get_unlimited_count()
    kb = [[InlineKeyboardButton("⬅️ Назад", callback_data="adm:main")]]
    await q.edit_message_text(
        f"📊 *Статистика*\n\n"
        f"👥 Пользователей: *{total}*\n"
        f"♾ С безлимитом: *{unlims}*\n"
        f"💳 Покупок: *{stats[0] or 0}*\n"
        f"⭐ Звёзд получено: *{stats[1] or 0}*",
        parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)
    )


# ─────────────────────────────── CALLBACK ROUTER ─────────────────────────────

async def handle_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    uid = q.from_user.id
    if not is_admin(uid):
        await q.answer("❌ Нет доступа", show_alert=True)
        return

    data = q.data

    if data == "adm:main":
        await admin_panel(update, context)
    elif data == "adm:user":
        await user_menu(update, context)
    elif data == "adm:prices":
        await prices_menu(update, context)
    elif data == "adm:ai":
        await ai_menu(update, context)
    elif data == "adm:stats":
        await stats_menu(update, context)
    elif data == "adm:close":
        await q.answer()
        await q.message.delete()
    elif data == "adm:cancel":
        _state.pop(uid, None)
        await admin_panel(update, context)
    elif data.startswith("adm:do:"):
        action = data[7:]
        await _start_action(q, uid, action, context)


async def _start_action(q, uid: int, action: str, context: ContextTypes.DEFAULT_TYPE):
    await q.answer()
    cancel_kb = [[InlineKeyboardButton("❌ Отмена", callback_data="adm:cancel")]]

    if action.startswith("set:"):
        key = action[4:]
        current = await db.get_setting(key)
        _state[uid] = {"action": "set_setting", "key": key}
        label = {
            "img_price": "Цена генерации (звёзд)",
            "tok_price": "Цена токена (звёзд)",
            "unlimited_price": "Цена безлимита (звёзд)",
            "restore_hours": "Часов до восстановления токенов",
            "restore_amount": "Сколько токенов восстанавливается",
            "discount_pct": "Скидка за каждые 100 токенов (%)",
            "chat_prompt": "Системный промт для Gemini AI",
            "token_per_word": "Токенов за одно слово (напр. 0.2)",
            "token_min_cost": "Минимальная стоимость сообщения",
        }.get(key, key)
        await q.edit_message_text(
            f"✏️ *{label}*\n\nТекущее: `{current}`\n\nОтправь новое значение:",
            parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(cancel_kb)
        )

    elif action in ("give_tok", "give_gen", "give_unlim", "refund", "info"):
        _state[uid] = {"action": action, "step": "wait_id"}
        prompts = {
            "give_tok":   "🎁 Введи *Telegram ID* пользователя, которому дать токены:",
            "give_gen":   "🖼 Введи *Telegram ID* пользователя, которому дать генерации:",
            "give_unlim": "♾ Введи *Telegram ID* пользователя, которому дать безлимит:",
            "refund":     "💸 Введи *Telegram ID* пользователя для возврата средств:",
            "info":       "🔍 Введи *Telegram ID* пользователя:",
        }
        await q.edit_message_text(prompts[action], parse_mode="Markdown",
                                  reply_markup=InlineKeyboardMarkup(cancel_kb))


# ─────────────────────────────── TEXT INPUT HANDLER ──────────────────────────

async def handle_admin_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    uid = update.effective_user.id
    if not is_admin(uid) or uid not in _state:
        return False

    st   = _state[uid]
    text = update.message.text.strip()
    cancel_kb = [[InlineKeyboardButton("❌ Отмена", callback_data="adm:cancel")]]

    # ── Set a bot setting ──
    if st["action"] == "set_setting":
        await db.set_setting(st["key"], text)
        _state.pop(uid)
        await update.message.reply_text(f"✅ `{st['key']}` → `{text}`", parse_mode="Markdown")
        return True

    # ── Actions that need a user ID first ──
    if st.get("step") == "wait_id":
        try:
            target_id = int(text)
        except ValueError:
            await update.message.reply_text("❌ Неверный ID. Введи числовой Telegram ID:")
            return True

        target = await db.get_user(target_id)
        if not target:
            await update.message.reply_text("❌ Пользователь не найден.")
            _state.pop(uid)
            return True

        action = st["action"]

        # info — show and done
        if action == "info":
            _state.pop(uid)
            await update.message.reply_text(
                f"👤 *{target['full_name']}* (`{target_id}`)\n"
                f"@{target['username'] or '—'}\n\n"
                f"💬 Токены: `{target['tokens']:.1f}/{target['max_tokens']:.1f}`\n"
                f"🖼 Генерации: `{target['free_gens']}`\n"
                f"♾ Безлимит: {'✅' if target['unlimited'] else '❌'}\n"
                f"📅 С: {target['created_at'][:10]}",
                parse_mode="Markdown"
            )
            return True

        # give_unlim — instant
        if action == "give_unlim":
            await db.set_unlimited(target_id, True)
            _state.pop(uid)
            await update.message.reply_text(f"✅ Безлимит выдан {target['full_name']} (`{target_id}`)", parse_mode="Markdown")
            try:
                await context.bot.send_message(target_id, "🎁 Администратор выдал тебе *безлимитный чат*!", parse_mode="Markdown")
            except Exception:
                pass
            return True

        # refund — instant
        if action == "refund":
            await db.refund_user(target_id, uid)
            _state.pop(uid)
            await update.message.reply_text(f"✅ Возврат выполнен для {target['full_name']} (`{target_id}`)\nВсё сброшено.", parse_mode="Markdown")
            try:
                await context.bot.send_message(target_id, "⚠️ Администратор выполнил возврат. Покупки отменены.")
            except Exception:
                pass
            return True

        # give_tok / give_gen — need amount next
        _state[uid] = {"action": action, "step": "wait_amount", "target_id": target_id, "target_name": target["full_name"]}
        noun = "токенов" if action == "give_tok" else "генераций"
        await update.message.reply_text(
            f"Пользователь: *{target['full_name']}*\nСколько *{noun}* выдать?",
            parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(cancel_kb)
        )
        return True

    # ── Amount input ──
    if st.get("step") == "wait_amount":
        try:
            amount = float(text)
            assert amount > 0
        except Exception:
            await update.message.reply_text("❌ Введи положительное число:")
            return True

        target_id   = st["target_id"]
        target_name = st["target_name"]
        action      = st["action"]
        _state.pop(uid)

        if action == "give_tok":
            await db.add_tokens(target_id, amount)
            await update.message.reply_text(f"✅ Выдано *{amount}* токенов → {target_name}", parse_mode="Markdown")
            try:
                await context.bot.send_message(target_id, f"🎁 Тебе выдано *{amount}* токенов!", parse_mode="Markdown")
            except Exception:
                pass
        else:
            amt = int(amount)
            await db.add_gens(target_id, amt)
            await update.message.reply_text(f"✅ Выдано *{amt}* генераций → {target_name}", parse_mode="Markdown")
            try:
                await context.bot.send_message(target_id, f"🎁 Тебе выдано *{amt}* генераций!", parse_mode="Markdown")
            except Exception:
                pass
        return True

    return False


# helpers
async def _reply(update: Update, text: str, kb: list):
    markup = InlineKeyboardMarkup(kb)
    if update.callback_query:
        await update.callback_query.answer()
        try:
            await update.callback_query.message.edit_text(text, parse_mode="Markdown", reply_markup=markup)
        except Exception:
            await update.callback_query.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)
    else:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)
