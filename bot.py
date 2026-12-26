"""Starts the bot. Run it with:  python3 bot.py"""

import logging
import os

from dotenv import load_dotenv
from telegram import BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    PicklePersistence,
    filters,
)

import menu
import request_flow
import storage
import team

logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("bot")

STATE_FILE = storage.DATA_DIR / "bot_state.pickle"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/start: the menu, or an offer to continue if they're halfway through a request."""
    if request_flow.get_req(context):
        await request_flow.begin_request(context, update.effective_chat.id, update.effective_user)
    else:
        await menu.send_welcome(context, update.effective_chat.id)


async def new_request(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await request_flow.begin_request(context, update.effective_chat.id, update.effective_user)


async def unknown_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await menu.send_welcome(context, update.effective_chat.id)


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.error("Something went wrong", exc_info=context.error)


async def setup_commands(app: Application) -> None:
    await app.bot.set_my_commands(
        [BotCommand("start", "Main menu"), BotCommand("new", "Start a new request")],
        scope=BotCommandScopeAllPrivateChats(),
    )
    await app.bot.set_my_commands(
        [BotCommand("find", "Show a request again, e.g. /find 7")],
        scope=BotCommandScopeAllGroupChats(),
    )
    log.info("Connected to Telegram as @%s. Bot is running. Press Ctrl+C to stop.", app.bot.username)
    if team.team_chat_id() is None:
        log.info("No team group connected yet. Add the bot to your team group to connect it.")


def add_handlers(app: Application) -> None:
    private = filters.ChatType.PRIVATE
    groups = filters.ChatType.GROUPS
    files = filters.Document.ALL | filters.PHOTO | filters.VIDEO | filters.VOICE

    # Students (private chat with the bot)
    app.add_handler(CommandHandler("start", start, filters=private))
    app.add_handler(CommandHandler("new", new_request, filters=private))
    app.add_handler(MessageHandler(private & filters.COMMAND, unknown_command))
    app.add_handler(MessageHandler(private & filters.TEXT, request_flow.on_text))
    app.add_handler(MessageHandler(private & files, request_flow.on_file))

    # Team group
    app.add_handler(CommandHandler("find", team.find, filters=groups))
    app.add_handler(CommandHandler("connect", team.connect, filters=groups))
    app.add_handler(ChatMemberHandler(team.on_my_membership, ChatMemberHandler.MY_CHAT_MEMBER))

    # Buttons
    app.add_handler(CallbackQueryHandler(menu.on_page, pattern=r"^page:"))
    app.add_handler(CallbackQueryHandler(team.on_claim, pattern=r"^claim:"))
    app.add_handler(CallbackQueryHandler(request_flow.on_callback))

    app.add_error_handler(on_error)


def main() -> None:
    load_dotenv()
    token = os.environ.get("BOT_TOKEN", "").strip()  # pasted tokens often carry a stray line break
    if not token or token == "paste-your-token-here":
        raise SystemExit("BOT_TOKEN is missing. On your laptop, put it in the .env file. "
                         "On Railway, add it in the service's Variables tab.")

    storage.init()
    app = (
        Application.builder()
        .token(token)
        .persistence(PicklePersistence(filepath=STATE_FILE))
        .post_init(setup_commands)
        .build()
    )
    add_handlers(app)

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
