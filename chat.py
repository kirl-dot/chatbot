import os
import logging
import aiohttp
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ChatAction
import database as db

logger = logging.getLogger(__name__)
GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_URL = (
    "https://generativelanguage.googleapis.com/v1beta/models/"
    f"gemini-1.5-flash:generateContent?key={GEMINI_KEY}"
)


async def _call_gemini(user_text: str, system_prompt: str) -> str:
    payload = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_text}]}],
        "generationConfig": {"maxOutputTokens": 350, "temperature": 1.0},
    }
    async with aiohttp.ClientSession() as s:
        async with s.post(GEMINI_URL, json=payload, timeout=aiohttp.ClientTimeout(total=30)) as r:
            data = await r.json()
            if "candidates" in data:
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
            raise Exception(data.get("error", {}).get("message", "Gemini error"))


async def chat_enter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Called when user taps 💬 Чат with AI."""
    user_id = update.effective_user.id
    user = await db.restore_tokens_if_needed(user_id)
    context.user_data["mode"] = "chat"

    restore_h = int(await db.get_setting("restore_hours"))
    restore_a = float(await db.get_setting("restore_amount"))

    restored_at = datetime.fromisoformat(user["restored_at"])
    now = datetime.utcnow()
    diff_sec = (now - restored_at).total_seconds()
    remaining = max(0, restore_h * 3600 - diff_sec)
    h = int(remaining // 3600)
    m = int((remaining % 3600) // 60)

    if user["unlimited"]:
        status = "♾ *Безлимит активен* — пиши сколько хочешь!"
    elif user["tokens"] <= 0:
        status = f"🔴 Токены закончились.\n⏱ Восстановление через *{h}ч {m}м* (+{restore_a:.0f} токенов)"
    else:
        status = (
            f"💬 Токенов: *{user['tokens']:.1f}*\n"
            f"⏱ Пополнение через *{h}ч {m}м* (+{restore_a:.0f})\n"
            f"📏 Стоимость: ~0.2 токена за слово (мин. 0.5)"
        )

    kb = [[InlineKeyboardButton("🛑 Выйти из чата", callback_data="chat:exit")]]
    msg = update.message or update.callback_query.message
    if update.callback_query:
        await update.callback_query.answer()

    await msg.reply_text(
        f"💬 *Режим чата с AI*\n\n{status}\n\nПиши своё сообщение:",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb),
    )


async def handle_chat_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Returns True if the message was handled as a chat message."""
    if context.user_data.get("mode") != "chat":
        return False

    user_id = update.effective_user.id
    text = update.message.text.strip()

    user = await db.restore_tokens_if_needed(user_id)

    per_word = float(await db.get_setting("token_per_word"))
    min_cost = float(await db.get_setting("token_min_cost"))
    cost = db.calc_token_cost(text, per_word, min_cost)

    # Check tokens
    if not user["unlimited"]:
        if user["tokens"] <= 0:
            restore_h = int(await db.get_setting("restore_hours"))
            restored_at = datetime.fromisoformat(user["restored_at"])
            remaining = max(0, restore_h * 3600 - (datetime.utcnow() - restored_at).total_seconds())
            h = int(remaining // 3600)
            m = int((remaining % 3600) // 60)
            kb = [
                [InlineKeyboardButton("💬 Купить токены", callback_data="shop:toks")],
                [InlineKeyboardButton("♾ Безлимит",      callback_data="shop:unlim")],
            ]
            await update.message.reply_text(
                f"🔴 *Токены закончились!*\n\n"
                f"⏱ Восстановление через *{h}ч {m}м*\n\n"
                f"Или купи прямо сейчас:",
                parse_mode="Markdown",
                reply_markup=InlineKeyboardMarkup(kb),
            )
            return True

        if user["tokens"] < cost:
            await update.message.reply_text(
                f"⚠️ Мало токенов!\n"
                f"Нужно: *{cost}*, есть: *{user['tokens']:.1f}*\n\n"
                f"Напиши покороче или пополни баланс.",
                parse_mode="Markdown",
            )
            return True

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.TYPING)

    system_prompt = await db.get_setting("chat_prompt")
    try:
        response = await _call_gemini(text, system_prompt)
    except Exception as e:
        logger.error(f"Gemini error: {e}")
        await update.message.reply_text("❌ Ошибка AI. Попробуй позже.")
        return True

    # Deduct tokens
    if not user["unlimited"]:
        await db.deduct_tokens(user_id, cost)
        user_after = await db.get_user(user_id)
        footer = f"\n\n💬 *−{cost} токенов* | Осталось: *{user_after['tokens']:.1f}*"
    else:
        footer = "\n\n♾ *Безлимит*"

    kb = [[InlineKeyboardButton("🛑 Выйти из чата", callback_data="chat:exit")]]
    await update.message.reply_text(
        response + footer,
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb),
    )
    return True


async def chat_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query.data == "chat:exit":
        context.user_data["mode"] = None
        await update.callback_query.answer("Вышел из чата")
        await update.callback_query.edit_message_text("✅ Вышел из чата.")
