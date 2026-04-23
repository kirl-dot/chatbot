import asyncio
import aiohttp
import urllib.parse
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from telegram.constants import ChatAction
import database as db

logger = logging.getLogger(__name__)

STYLES = {
    "🎨 Без стиля":   "",
    "📸 Реализм":     "photorealistic, ultra detailed, 8k",
    "🌸 Аниме":       "anime style, manga, vibrant colors",
    "🎭 Цифровое арт":"digital art, concept art, artstation",
    "🖌 Масло":       "oil painting, classical art, museum quality",
    "🌆 Киберпанк":   "cyberpunk, neon lights, futuristic city",
    "🏔 Фэнтези":     "fantasy art, epic, magical, mystical",
}


async def image_enter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    user = await db.get_user(user_id)
    context.user_data["mode"] = "image"
    current_style = context.user_data.get("img_style", "🎨 Без стиля")

    kb = [
        [InlineKeyboardButton("🎨 Сменить стиль", callback_data="img:style_menu")],
        [InlineKeyboardButton("🛒 Купить генерации", callback_data="shop:gens")],
        [InlineKeyboardButton("⬅️ Главное меню", callback_data="menu:main")],
    ]
    msg = update.message or update.callback_query.message
    if update.callback_query:
        await update.callback_query.answer()

    await msg.reply_text(
        f"🖼 *Генератор изображений*\n\n"
        f"Генераций: *{user['free_gens']}*\n"
        f"Стиль: *{current_style}*\n\n"
        f"Напиши описание картинки и я нарисую!",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(kb),
    )


async def image_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data

    if data == "img:style_menu":
        await q.answer()
        current = context.user_data.get("img_style", "🎨 Без стиля")
        kb = []
        for s in STYLES:
            mark = "✅ " if s == current else ""
            kb.append([InlineKeyboardButton(f"{mark}{s}", callback_data=f"img:set:{s}")])
        kb.append([InlineKeyboardButton("⬅️ Назад", callback_data="img:menu")])
        await q.edit_message_text("🎨 Выбери стиль:", reply_markup=InlineKeyboardMarkup(kb))

    elif data.startswith("img:set:"):
        style = data[8:]
        context.user_data["img_style"] = style
        await q.answer(f"Стиль: {style}")
        # Refresh style menu
        current = style
        kb = []
        for s in STYLES:
            mark = "✅ " if s == current else ""
            kb.append([InlineKeyboardButton(f"{mark}{s}", callback_data=f"img:set:{s}")])
        kb.append([InlineKeyboardButton("⬅️ Назад", callback_data="img:menu")])
        await q.edit_message_text("🎨 Выбери стиль:", reply_markup=InlineKeyboardMarkup(kb))

    elif data == "img:menu":
        await image_enter(update, context)

    elif data.startswith("img:regen:"):
        prompt = data[10:]
        await q.answer("Генерирую заново...")
        await _generate(q.message, q.from_user.id, prompt, context)


async def handle_image_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if context.user_data.get("mode") != "image":
        return False

    user_id = update.effective_user.id
    user = await db.get_user(user_id)

    if user["free_gens"] <= 0:
        kb = [[InlineKeyboardButton("🛒 Купить генерации", callback_data="shop:gens")]]
        await update.message.reply_text(
            "🔴 *Генерации закончились!*\n\nКупи ещё в магазине:",
            parse_mode="Markdown", reply_markup=InlineKeyboardMarkup(kb),
        )
        return True

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action=ChatAction.UPLOAD_PHOTO)
    wait = await update.message.reply_text("🎨 Генерирую...")
    await _generate(update.message, user_id, update.message.text, context)
    try:
        await wait.delete()
    except Exception:
        pass
    return True


async def _generate(message, user_id: int, prompt: str, context: ContextTypes.DEFAULT_TYPE):
    user = await db.get_user(user_id)
    if user["free_gens"] <= 0:
        kb = [[InlineKeyboardButton("🛒 Купить", callback_data="shop:gens")]]
        await message.reply_text("🔴 Генерации закончились!", reply_markup=InlineKeyboardMarkup(kb))
        return

    style_name = context.user_data.get("img_style", "🎨 Без стиля")
    suffix = STYLES.get(style_name, "")
    full_prompt = f"{prompt}, {suffix}" if suffix else prompt
    encoded = urllib.parse.quote(full_prompt)
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1024&height=1024&nologo=true&enhance=true"

    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(url, timeout=aiohttp.ClientTimeout(total=60)) as r:
                if r.status == 200:
                    img = await r.read()
                    await db.add_gens(user_id, -1)
                    after = await db.get_user(user_id)
                    kb = [
                        [InlineKeyboardButton("🔄 Заново", callback_data=f"img:regen:{prompt[:60]}")],
                        [InlineKeyboardButton("🛒 Купить ещё", callback_data="shop:gens")],
                    ]
                    await message.reply_photo(
                        photo=img,
                        caption=(
                            f"🎨 *{prompt[:200]}*\n"
                            f"🖌 Стиль: {style_name}\n"
                            f"🖼 Осталось генераций: *{after['free_gens']}*"
                        ),
                        parse_mode="Markdown",
                        reply_markup=InlineKeyboardMarkup(kb),
                    )
                else:
                    await message.reply_text("❌ Ошибка генерации. Попробуй другое описание.")
    except asyncio.TimeoutError:
        await message.reply_text("⏰ Время истекло. Попробуй ещё раз.")
    except Exception as e:
        logger.error(f"Image gen error: {e}")
        await message.reply_text("❌ Ошибка. Попробуй позже.")
