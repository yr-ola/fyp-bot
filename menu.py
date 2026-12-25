"""The main menu and its information pages."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

import texts

PAGES = {
    "services": texts.SERVICES,
    "faq": texts.FAQ,
    "about": texts.ABOUT,
    "talk": texts.TALK,
}


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(texts.BTN_REQUEST, callback_data="start_request")],
        [
            InlineKeyboardButton(texts.BTN_SERVICES, callback_data="page:services"),
            InlineKeyboardButton(texts.BTN_FAQ, callback_data="page:faq"),
        ],
        [
            InlineKeyboardButton(texts.BTN_ABOUT, callback_data="page:about"),
            InlineKeyboardButton(texts.BTN_TALK, callback_data="page:talk"),
        ],
    ])


def back_to_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(texts.BTN_MENU, callback_data="page:menu")]])


def menu_below() -> InlineKeyboardMarkup:
    """Like back_to_menu, but keeps this message and shows the menu underneath it."""
    return InlineKeyboardMarkup([[InlineKeyboardButton(texts.BTN_MENU, callback_data="page:home")]])


async def send_welcome(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    await context.bot.send_message(chat_id, texts.WELCOME, reply_markup=main_menu())


async def on_page(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    page = query.data.split(":", 1)[1]
    if page == "menu":
        await query.edit_message_text(texts.WELCOME, reply_markup=main_menu())
    elif page == "home":
        await query.edit_message_reply_markup(reply_markup=None)
        await send_welcome(context, query.message.chat.id)
    elif page in PAGES:
        await query.edit_message_text(PAGES[page], parse_mode=ParseMode.HTML, reply_markup=back_to_menu())
