"""Everything that happens in the private team group."""

import html
import logging
import os
import re

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import storage
import texts

log = logging.getLogger(__name__)
esc = html.escape

PREVIEW_LIMIT = 1500   # long answers are cut here in the main message...
CHUNK = 3500           # ...and sent in full in follow-up messages of this size.


def team_chat_id() -> int | None:
    value = os.environ.get("TEAM_CHAT_ID", "").strip()
    try:
        return int(value) if value else None
    except ValueError:
        log.warning("TEAM_CHAT_ID in .env isn't a number: %r", value)
        return None


def _contact(row: dict) -> str:
    name = esc(row["telegram_name"] or row["full_name"] or "Student")
    link = f'<a href="tg://user?id={row["user_id"]}">{name}</a>'
    if row["username"]:
        return f"{link} (@{esc(row['username'])})"
    return f"{link} {texts.TEAM_NO_USERNAME}"


def _build(row: dict) -> tuple[str, list[tuple[str, str]]]:
    """The team message, plus any long answers that need sending in full afterwards."""
    ref = storage.format_ref(row["id"])
    a = row["answers"]
    lines = [f"<b>{texts.TEAM_NEW.format(ref=ref)}</b>"]
    if row["customer_request_number"] > 1:
        lines.append(texts.TEAM_RETURNING.format(count=row["customer_request_number"]))
    lines.append("")

    def field(key: str, value: str | None = None) -> None:
        value = value if value is not None else a.get(key)
        if value:
            lines.append(f"<b>{texts.LABELS[key]}:</b> {esc(value)}")

    proposal = [f for f in row["files"] if f.get("role") == "proposal"]
    others = [f for f in row["files"] if f.get("role") != "proposal"]

    field("name")
    field("department")
    lines.append(f"<b>Telegram:</b> {_contact(row)}")
    field("service")
    field("deadline")
    field("title")
    if proposal:
        lines.append(f"<b>{texts.LABELS['proposal']}:</b> {texts.TEAM_ATTACHED}")
    if others:
        lines.append(f"<b>{texts.LABELS['files']}:</b> {texts.TEAM_FILES_BELOW.format(count=len(others))}")

    overflow = []
    for key in ("description", "extra"):
        value = a.get(key)
        if not value:
            continue
        if len(value) > PREVIEW_LIMIT:
            overflow.append((texts.LABELS[key], value))
            value = value[:PREVIEW_LIMIT] + "…"
        lines += ["", f"<b>{texts.LABELS[key]}:</b>", esc(value)]

    if row["claimed_by"]:
        lines += ["", texts.TEAM_CLAIMED.format(name=esc(row["claimed_by"]))]
    return "\n".join(lines), overflow


def _claim_button(ref: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(texts.BTN_CLAIM, callback_data=f"claim:{ref}")]])


async def send_request(bot: Bot, ref: int, chat_id: int | None = None) -> None:
    """Post a request (summary + files) to the team group."""
    chat_id = chat_id or team_chat_id()
    if chat_id is None:
        log.warning("Request %s saved, but no team group is connected yet (TEAM_CHAT_ID is empty).",
                    storage.format_ref(ref))
        return
    row = storage.get_request(ref)
    if not row:
        return
    text, overflow = _build(row)
    markup = None if row["claimed_by"] else _claim_button(ref)
    await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML, reply_markup=markup,
                           disable_web_page_preview=True)

    label_ref = storage.format_ref(ref)
    for label, full in overflow:
        for i in range(0, len(full), CHUNK):
            header = f"<b>{texts.TEAM_FULL_TEXT.format(ref=label_ref, label=label)}</b>\n" if i == 0 else ""
            await bot.send_message(chat_id, header + esc(full[i:i + CHUNK]), parse_mode=ParseMode.HTML)

    senders = {
        "photo": bot.send_photo,
        "video": bot.send_video,
        "voice": bot.send_voice,
        "document": bot.send_document,
    }
    ordered = sorted(row["files"], key=lambda f: f.get("role") != "proposal")  # proposal first
    for f in ordered:
        base = texts.TEAM_PROPOSAL_CAPTION.format(ref=label_ref) if f.get("role") == "proposal" else label_ref
        caption = base + (f": {f['caption']}" if f.get("caption") else "")
        try:
            await senders.get(f["kind"], bot.send_document)(chat_id, f["file_id"], caption=caption[:1000])
        except TelegramError as e:
            log.warning("Couldn't forward a file for %s: %s", label_ref, e)


async def on_claim(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query.message or query.message.chat.id != team_chat_id():
        await query.answer()
        return
    ref = int(query.data.split(":", 1)[1])
    who = query.from_user
    claimed_now, holder = storage.claim(ref, who.id, who.first_name)
    if not claimed_now:
        await query.answer(texts.TEAM_ALREADY.format(name=holder), show_alert=True)
        return

    await query.answer(texts.TEAM_CLAIM_DONE)
    await query.edit_message_text(
        query.message.text_html + "\n\n" + texts.TEAM_CLAIMED.format(name=esc(who.first_name)),
        parse_mode=ParseMode.HTML,
        disable_web_page_preview=True,
    )

    row = storage.get_request(ref)
    first_name = (row["full_name"] or row["telegram_name"] or "there").split()[0]
    try:
        await context.bot.send_message(
            row["user_id"],
            texts.CLAIMED_NOTICE.format(first_name=esc(first_name), handler=esc(who.first_name),
                                        ref=storage.format_ref(ref)),
            parse_mode=ParseMode.HTML,
        )
    except TelegramError as e:
        log.warning("Couldn't tell the student about the claim on %s: %s", storage.format_ref(ref), e)


async def find(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/find 7 in the team group: shows request #0007 again."""
    if update.effective_chat.id != team_chat_id():
        return
    digits = re.sub(r"\D", "", " ".join(context.args))
    if not digits:
        await update.message.reply_text(texts.TEAM_FIND_USAGE)
        return
    ref = int(digits)
    if not storage.get_request(ref):
        await update.message.reply_text(texts.TEAM_NOT_FOUND.format(ref=storage.format_ref(ref)))
        return
    await send_request(context.bot, ref, chat_id=update.effective_chat.id)


async def connect(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """/connect in a group: tells you the line to put in .env."""
    chat = update.effective_chat
    team = team_chat_id()
    if team is None:
        await update.message.reply_text(texts.TEAM_CONNECT.format(chat_id=chat.id), parse_mode=ParseMode.HTML)
    elif chat.id == team:
        await update.message.reply_text(texts.TEAM_CONNECTED)


async def on_my_membership(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """When the bot is added to a group: help connect it, or leave if it's not the team group."""
    change = update.my_chat_member
    chat = change.chat
    if chat.type not in ("group", "supergroup"):
        return
    if change.new_chat_member.status not in ("member", "administrator"):
        return
    team = team_chat_id()
    if team is None:
        log.info("Added to group %r. Its ID is %s.", chat.title, chat.id)
        await context.bot.send_message(chat.id, texts.TEAM_CONNECT.format(chat_id=chat.id),
                                       parse_mode=ParseMode.HTML)
    elif chat.id != team:
        log.info("Added to an unknown group %r (%s), leaving it.", chat.title, chat.id)
        await context.bot.leave_chat(chat.id)
