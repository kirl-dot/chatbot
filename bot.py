import os
import logging
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, PreCheckoutQueryHandler,
    filters, ContextTypes,
)

import database as db
import shop
import chat
import images
import admin

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ["BOT_TOKEN"]


# ──────────────────────── MAIN MENU ────────────────────────────────────────────

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await db.create_user(user.id, user.username, user.full_name)
    context.user_data["mode"] = None
    await _send_main_menu(update, context)


async def _send_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    db_user = await db.restore_tokens_if_needed(user_id)
    bot_name = await db.get_setting("bot_name")

    restore_h = int(await db.get_setting("restore_hours"))
    restored_at = datetime.fromisoformat(db_user["restored_at"])
    diff_sec = (datetime.utcnow() - restored_at).total_seconds()
    remaining = max(0, restore_h * 3600 - diff_sec)
    h = int(remaining // 3600)
    m = int((remaining % 3600) // 60)

    token_status = "♾ Безлимит" if db_user["unlimited"] else f"{db_user['tokens']:.1f} токенов (восст. через {h}ч {m}м)"

    text = (
        f"👋 *{update.effective_user.first_name}*, добро пожаловать!\n\n"
        f"🤖 *{bot_name}*\n\n"
        f"🖼 Генерации: *{db_user['free_gens']}*\n"
        f"💬 {token_status}\n\n"
        f"Что хочешь сделать?"
    )
    kb = [
        [InlineKeyboardButton("🖼 Генератор картинок", callback_data="menu:image")],
        [InlineKeyboardButton("💬 Чат с AI",           callback_data="menu:chat")],
        [InlineKeyboardButton("🛒 Магазин",            callback_data="menu:shop")],
        [InlineKeyboardButton("👤 Мой профиль",        callback_data="menu:profile")],
    ]

    msg = update.message or update.callback_query.message
    if update.callback_query:
        await update.callback_query.answer()
        try:
            await msg.edit_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
        except Exception:
            await msg.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
    else:
        await msg.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))


async def cmd_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    update.callback_query = None  # treat as message
    await _profile_page(update, context)


async def _profile_page(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    u = await db.restore_tokens_if_needed(user_id)
    restore_h = int(await db.get_setting("restore_hours"))
    restore_a = float(await db.get_setting("restore_amount"))
    restored_at = datetime.fromisoformat(u["restored_at"])
    diff_sec = (datetime.utcnow() - restored_at).total_seconds()
    remaining = max(0, restore_h * 3600 - diff_sec)
    h = int(remaining // 3600)
    m = int((remaining % 3600) // 60)

    text = (
        f"👤 *Твой профиль*\n\n"
        f"🖼 Генерации: *{u['free_gens']}*\n"
        f"💬 Токены: *{u['tokens']:.1f} / {u['max_tokens']:.1f}*\n"
        f"♾ Безлимит: *{'✅ Активен' if u['unlimited'] else '❌'}*\n"
        f"⏱ Пополнение через: *{h}ч {m}м* (+{restore_a:.0f} токенов)\n\n"
        f"📅 В боте с: {u['created_at'][:10]}"
    )
    kb = [[InlineKeyboardButton("⬅️ Главное меню", callback_data="menu:main")]]
    msg = update.message or update.callback_query.message
    if update.callback_query:
        await update.callback_query.answer()
        await msg.edit_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))
    else:
        await msg.reply_text(text, parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb))


# ──────────────────────── GLOBAL CALLBACK ROUTER ───────────────────────────────

async def global_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data

    # Ensure user exists
    user = update.effective_user
    await db.create_user(user.id, user.username, user.full_name)

    if data == "menu:main":
        context.user_data["mode"] = None
        await _send_main_menu(update, context)
    elif data == "menu:image":
        await images.image_enter(update, context)
    elif data == "menu:chat":
        await chat.chat_enter(update, context)
    elif data == "menu:shop":
        await shop.shop_menu(update, context)
    elif data == "menu:profile":
        await _profile_page(update, context)
    elif data.startswith("shop:") or data.startswith("pay:"):
        await shop.handle_shop_callback(update, context)
    elif data.startswith("img:"):
        await images.image_callback(update, context)
    elif data.startswith("chat:"):
        await chat.chat_callback(update, context)
    elif data.startswith("adm:"):
        await admin.handle_admin_callback(update, context)
    else:
        await q.answer()


# ──────────────────────── TEXT MESSAGE ROUTER ──────────────────────────────────

async def global_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await db.create_user(user.id, user.username, user.full_name)

    # Admin text input takes priority
    if await admin.handle_admin_text(update, context):
        return

    # Route by current mode
    mode = context.user_data.get("mode")

    if mode == "chat":
        await chat.handle_chat_message(update, context)
    elif mode == "image":
        await images.handle_image_message(update, context)
    else:
        # No mode selected — show menu hint
        kb = [
            [InlineKeyboardButton("🖼 Генератор картинок", callback_data="menu:image")],
            [InlineKeyboardButton("💬 Чат с AI",           callback_data="menu:chat")],
            [InlineKeyboardButton("🛒 Магазин",            callback_data="menu:shop")],
        ]
        await update.message.reply_text(
            "Выбери раздел:",
            reply_markup=InlineKeyboardMarkup(kb)
        )


# ──────────────────────── ENTRY POINT ──────────────────────────────────────────

async def post_init(app: Application):
    await db.init_db()
    logger.info("Bot started")


def main():
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start",   cmd_start))
    app.add_handler(CommandHandler("profile", cmd_profile))
    app.add_handler(CommandHandler("admin",   admin.admin_panel))
    app.add_handler(CommandHandler("shop",    shop.shop_menu))

    app.add_handler(PreCheckoutQueryHandler(shop.pre_checkout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, shop.successful_payment))

    app.add_handler(CallbackQueryHandler(global_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, global_message))

    logger.info("Polling...")
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
