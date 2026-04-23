import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
from telegram.ext import ContextTypes
import database as db

logger = logging.getLogger(__name__)


def calc_discount(amount: int, threshold: int, step: int, pct: float) -> float:
    if amount < threshold:
        return 0.0
    steps = (amount - threshold) // step + 1
    return min(steps * pct, 50.0)


async def shop_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = await db.get_user(user_id)
    img_p   = await db.get_setting("img_price")
    tok_p   = await db.get_setting("tok_price")
    unlim_p = await db.get_setting("unlimited_price")

    text = (
        f"🛒 *Магазин*\n\n"
        f"🖼 1 генерация — *{img_p}⭐*\n"
        f"💬 1 токен — *{tok_p}⭐*\n"
        f"♾ Безлимитный чат — *{unlim_p}⭐*\n\n"
        f"💡 Скидка при покупке 100+ токенов!\n"
        f"Каждые +100 токенов = ещё -5%\n\n"
        f"*Твой баланс:*\n"
        f"🖼 Генерации: `{user['free_gens']}`\n"
        f"💬 Токены: `{user['tokens']:.1f}`\n"
        f"♾ Безлимит: {'✅' if user['unlimited'] else '❌'}"
    )
    kb = [
        [InlineKeyboardButton("🖼 Генерации", callback_data="shop:gens"),
         InlineKeyboardButton("💬 Токены",    callback_data="shop:toks")],
        [InlineKeyboardButton("♾ Безлимитный чат",           callback_data="shop:unlim")],
        [InlineKeyboardButton("⬅️ Главное меню",              callback_data="menu:main")],
    ]
    await _edit_or_send(update, text, kb)


async def gens_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    img_p = int(await db.get_setting("img_price"))
    options = [1, 5, 10, 25, 50]
    kb = [[InlineKeyboardButton(
        f"{n} генерац{'ия' if n==1 else 'ии' if n<5 else 'ий'} — {n*img_p}⭐",
        callback_data=f"pay:gen:{n}:{n*img_p}"
    )] for n in options]
    kb.append([InlineKeyboardButton("⬅️ Назад", callback_data="shop:menu")])
    await query.edit_message_text(
        "🖼 *Купить генерации изображений*\n\nВыбери количество:",
        parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)
    )


async def toks_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tok_p  = int(await db.get_setting("tok_price"))
    thr    = int(await db.get_setting("discount_threshold"))
    step   = int(await db.get_setting("discount_step"))
    pct    = float(await db.get_setting("discount_pct"))
    options = [10, 50, 100, 200, 500, 1000]
    kb = []
    for n in options:
        disc  = calc_discount(n, thr, step, pct)
        price = int(n * tok_p * (1 - disc / 100))
        label = f"{n} токенов — {price}⭐" + (f" (скидка {disc:.0f}%)" if disc else "")
        kb.append([InlineKeyboardButton(label, callback_data=f"pay:tok:{n}:{price}")])
    kb.append([InlineKeyboardButton("⬅️ Назад", callback_data="shop:menu")])
    await query.edit_message_text(
        "💬 *Купить токены*\n\nСкидка начинается с 100 токенов:",
        parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)
    )


async def unlim_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user = await db.get_user(query.from_user.id)
    unlim_p = await db.get_setting("unlimited_price")
    if user["unlimited"]:
        await query.answer("♾ У тебя уже есть безлимит!", show_alert=True)
        return
    kb = [
        [InlineKeyboardButton(f"✅ Купить за {unlim_p}⭐", callback_data=f"pay:unlim:1:{unlim_p}")],
        [InlineKeyboardButton("⬅️ Назад", callback_data="shop:menu")],
    ]
    await query.edit_message_text(
        f"♾ *Безлимитный чат*\n\n"
        f"Пиши AI без ограничений — токены не списываются.\n"
        f"Стоимость: *{unlim_p}⭐*",
        parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb)
    )


async def handle_shop_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data

    if data == "shop:menu":
        await shop_menu(update, context)
    elif data == "shop:gens":
        await gens_menu(update, context)
    elif data == "shop:toks":
        await toks_menu(update, context)
    elif data == "shop:unlim":
        await unlim_menu(update, context)
    elif data.startswith("pay:"):
        parts = data.split(":")
        ptype, amount, stars = parts[1], int(parts[2]), int(parts[3])
        titles = {"gen": f"🖼 {amount} генераций", "tok": f"💬 {amount} токенов", "unlim": "♾ Безлимитный чат"}
        descs  = {"gen": f"Генерации изображений AI ({amount} шт.)",
                  "tok": f"Токены для чата AI ({amount} шт.)",
                  "unlim": "Безлимитный доступ к чату без списания токенов"}
        await q.answer()
        await context.bot.send_invoice(
            chat_id=q.from_user.id,
            title=titles[ptype],
            description=descs[ptype],
            payload=f"{ptype}:{amount}",
            currency="XTR",
            prices=[LabeledPrice(label=titles[ptype], amount=stars)],
        )


async def pre_checkout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.pre_checkout_query.answer(ok=True)


async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payment = update.message.successful_payment
    payload = payment.invoice_payload
    stars   = payment.total_amount
    user_id = update.effective_user.id

    ptype, amount_str = payload.split(":")
    amount = int(amount_str)

    await db.save_purchase(user_id, ptype, amount, stars, payment.telegram_payment_charge_id)

    if ptype == "gen":
        await db.add_gens(user_id, amount)
        txt = f"✅ Добавлено *{amount}* генераций! Оплачено: *{stars}⭐*"
    elif ptype == "tok":
        await db.add_tokens(user_id, amount)
        txt = f"✅ Добавлено *{amount}* токенов! Оплачено: *{stars}⭐*"
    else:
        await db.set_unlimited(user_id, True)
        txt = f"✅ *Безлимитный чат активирован!* Оплачено: *{stars}⭐*"

    await update.message.reply_text(txt, parse_mode="Markdown")


# helpers
async def _edit_or_send(update: Update, text: str, kb: list):
    markup = InlineKeyboardMarkup(kb)
    if update.callback_query:
        await update.callback_query.answer()
        try:
            await update.callback_query.message.edit_text(text, parse_mode="Markdown", reply_markup=markup)
        except Exception:
            await update.callback_query.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)
    else:
        await update.message.reply_text(text, parse_mode="Markdown", reply_markup=markup)
