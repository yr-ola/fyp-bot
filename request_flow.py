"""The request: proposal, a few questions, the summary screen and sending.

A student's progress is kept in context.user_data["req"], which is saved to disk,
so they can close Telegram and pick up where they left off.
"""

import html
import logging
from dataclasses import dataclass

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup, Message, Update, User
from telegram.constants import ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

import menu
import storage
import team
import texts

log = logging.getLogger(__name__)
esc = html.escape
HTML = ParseMode.HTML


@dataclass(frozen=True)
class Step:
    key: str
    kind: str                 # "proposal", "text", "choice" or "extra"
    question: str
    hint: str = ""
    options: tuple = ()
    optional: bool = False
    profile: bool = False     # skipped when a returning student confirms their saved details
    no_proposal: bool = False # only asked when the student has no proposal to send


STEPS = [
    Step("proposal", "proposal", texts.Q_PROPOSAL, texts.H_PROPOSAL),
    Step("name", "text", texts.Q_NAME, texts.H_NAME, profile=True),
    Step("department", "text", texts.Q_DEPARTMENT, texts.H_DEPARTMENT, profile=True),
    Step("title", "text", texts.Q_TITLE, texts.H_TITLE, optional=True, no_proposal=True),
    Step("description", "text", texts.Q_DESCRIPTION, texts.H_DESCRIPTION, no_proposal=True),
    Step("service", "choice", texts.Q_SERVICE, texts.H_SERVICE, tuple(texts.SERVICE_OPTIONS)),
    Step("deadline", "choice", texts.Q_DEADLINE, texts.H_DEADLINE, tuple(texts.DEADLINE_OPTIONS)),
    Step("extra", "extra", texts.Q_EXTRA, texts.H_EXTRA, optional=True),
]
BY_KEY = {s.key: s for s in STEPS}

MAX_FILES = 20
MAX_LENGTH = {"name": 100, "department": 100, "title": 300}


# ---------- small helpers ----------

def get_req(context: ContextTypes.DEFAULT_TYPE) -> dict | None:
    req = context.user_data.get("req")
    if req is not None and "proposal" not in req:
        # Left over from an older version of the bot: start fresh.
        context.user_data.pop("req", None)
        return None
    return req


def active_steps(req: dict) -> list[Step]:
    return [
        s for s in STEPS
        if not (s.profile and req.get("use_profile"))
        and not (s.no_proposal and req.get("has_proposal"))
    ]


def neighbour(req: dict, key: str, offset: int) -> str | None:
    keys = [s.key for s in active_steps(req)]
    if key not in keys:
        return None
    i = keys.index(key) + offset
    return keys[i] if 0 <= i < len(keys) else None


def next_missing(req: dict) -> str | None:
    """The first question that still needs an answer, if any."""
    for s in active_steps(req):
        if s.kind == "proposal" and req.get("has_proposal") is None:
            return s.key
        if s.kind in ("text", "choice") and not s.optional and not req["answers"].get(s.key):
            return s.key
    return None


def first_name(req: dict, user: User) -> str:
    name = req["answers"].get("name") or user.first_name or "there"
    return name.split()[0]


async def clear_buttons(context, chat_id: int, message_id: int | None) -> None:
    if not message_id:
        return
    try:
        await context.bot.edit_message_reply_markup(chat_id, message_id, reply_markup=None)
    except TelegramError:
        pass  # already gone or unchanged


async def delete(context, chat_id: int, message_id: int | None) -> None:
    if not message_id:
        return
    try:
        await context.bot.delete_message(chat_id, message_id)
    except TelegramError:
        pass


async def retire_current(context, chat_id: int, req: dict) -> None:
    """Take the buttons off the question that's showing, and remove any status message."""
    await clear_buttons(context, chat_id, req.pop("q_msg", None))
    await delete(context, chat_id, req.pop("status_msg", None))


# ---------- asking questions ----------

def step_keyboard(req: dict, step: Step) -> InlineKeyboardMarkup:
    rows = []
    if step.kind == "choice":
        rows += [[Btn(opt, callback_data=f"ans:{step.key}:{i}")] for i, opt in enumerate(step.options)]
    elif step.kind == "proposal":
        if req["proposal"] and req.get("replace_proposal"):
            rows.append([Btn(texts.BTN_KEEP_PROPOSAL, callback_data="proposal_done:proposal")])
            rows.append([Btn(texts.BTN_NO_PROPOSAL, callback_data="no_proposal:proposal")])
        elif req["proposal"]:
            rows.append([Btn(texts.BTN_DONE, callback_data="proposal_done:proposal")])
        else:
            rows.append([Btn(texts.BTN_NO_PROPOSAL, callback_data="no_proposal:proposal")])
    elif step.kind == "extra":
        row = [Btn(texts.BTN_THATS_ALL, callback_data="extra_done:extra")]
        if req.get("editing") and (req["answers"].get("extra") or req["files"]):
            row.append(Btn(texts.BTN_CLEAR_EXTRA, callback_data="extra_clear:extra"))
        rows.append(row)

    nav = []
    if req.get("editing"):
        nav.append(Btn(texts.BTN_BACK_SUMMARY, callback_data="review"))
    elif neighbour(req, step.key, -1):
        nav.append(Btn(texts.BTN_BACK, callback_data=f"back:{step.key}"))
    if step.optional and step.kind == "text":
        nav.append(Btn(texts.BTN_SKIP, callback_data=f"skip:{step.key}"))
    if not req.get("editing"):
        nav.append(Btn(texts.BTN_CANCEL, callback_data="cancel"))
    rows.append(nav)
    return InlineKeyboardMarkup(rows)


def question_text(req: dict, step: Step) -> str:
    parts = []
    if not req.get("intro_shown"):
        parts.append(texts.REQUEST_INTRO + "\n")
        req["intro_shown"] = True
    counted = [s.key for s in active_steps(req) if s.kind != "proposal"]
    if not req.get("editing") and step.key in counted:
        parts.append(f"<i>{texts.PROGRESS.format(n=counted.index(step.key) + 1, total=len(counted))}</i>")
    parts.append(f"<b>{step.question}</b>")
    if step.hint:
        parts.append(step.hint)
    return "\n".join(parts)


async def ask(context, chat_id: int, req: dict, key: str) -> None:
    req["step"] = key
    if key == "proposal" and req["proposal"]:
        req["replace_proposal"] = True  # a new upload replaces the old one
    step = BY_KEY[key]
    text = question_text(req, step)
    msg = await context.bot.send_message(chat_id, text, parse_mode=HTML, reply_markup=step_keyboard(req, step))
    req["q_msg"] = msg.message_id
    req["q_text"] = text


async def after_answer(context, chat_id: int, req: dict, key: str) -> None:
    if req.get("editing"):
        missing = next_missing(req)
        if missing:
            await ask(context, chat_id, req, missing)
        else:
            await show_review(context, chat_id, req)
        return
    nxt = neighbour(req, key, +1)
    if nxt:
        await ask(context, chat_id, req, nxt)
    else:
        await show_review(context, chat_id, req)


# ---------- starting and resuming ----------

async def begin_request(context, chat_id: int, user: User) -> None:
    if get_req(context):
        await context.bot.send_message(chat_id, texts.RESUME_PROMPT, reply_markup=InlineKeyboardMarkup([[
            Btn(texts.BTN_CONTINUE, callback_data="resume"),
            Btn(texts.BTN_START_OVER, callback_data="restart"),
        ]]))
        return
    await start_new(context, chat_id, user)


async def start_new(context, chat_id: int, user: User) -> None:
    req = {"answers": {}, "proposal": [], "files": [], "step": None, "has_proposal": None}
    context.user_data["req"] = req
    profile = storage.last_profile(user.id)
    if profile:
        req["profile"] = profile
        await show_profile_check(context, chat_id, req)
    else:
        await ask(context, chat_id, req, STEPS[0].key)


async def show_profile_check(context, chat_id: int, req: dict) -> None:
    req["step"] = "profile"
    p = req["profile"]
    text = texts.PROFILE_CHECK.format(first_name=esc(p["name"].split()[0]), name=esc(p["name"]),
                                      department=esc(p["department"]))
    msg = await context.bot.send_message(chat_id, text, parse_mode=HTML, reply_markup=InlineKeyboardMarkup([
        [Btn(texts.BTN_DETAILS_OK, callback_data="profile_ok")],
        [Btn(texts.BTN_DETAILS_UPDATE, callback_data="profile_update")],
        [Btn(texts.BTN_CANCEL, callback_data="cancel")],
    ]))
    req["q_msg"] = msg.message_id


async def show_current(context, chat_id: int, req: dict) -> None:
    """Show whatever the student was looking at last."""
    step = req.get("step")
    if step == "profile":
        await show_profile_check(context, chat_id, req)
    elif step in BY_KEY:
        await ask(context, chat_id, req, step)
    else:
        await show_review(context, chat_id, req)


# ---------- summary screen ----------

def preview(value: str, limit: int = 300) -> str:
    return value if len(value) <= limit else value[:limit] + "…"


def file_names(files: list) -> str:
    return preview(", ".join(f["name"] for f in files), 200)


def review_text(req: dict) -> str:
    a = req["answers"]
    lines = [f"<b>{texts.REVIEW_TITLE}</b>", ""]
    proposal = esc(file_names(req["proposal"])) if req["proposal"] else texts.NOT_PROVIDED
    lines.append(f"<b>{texts.LABELS['proposal']}:</b> {proposal}")
    for s in active_steps(req):
        if s.kind not in ("text", "choice"):
            continue
        value = a.get(s.key) or texts.NOT_PROVIDED
        if s.key == "description" and a.get(s.key):
            lines.append(f"<b>{texts.LABELS[s.key]}:</b>\n{esc(preview(value))}")
        else:
            lines.append(f"<b>{texts.LABELS[s.key]}:</b> {esc(preview(value, 200))}")
    if req["files"]:
        lines.append(f"<b>{texts.LABELS['files']}:</b> {len(req['files'])} ({esc(file_names(req['files']))})")
    if a.get("extra"):
        lines.append(f"<b>{texts.LABELS['extra']}:</b>\n{esc(preview(a['extra']))}")
    lines += ["", f"<i>{texts.REVIEW_PRIVACY}</i>"]
    return "\n".join(lines)


def review_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [Btn(texts.BTN_SEND, callback_data="send")],
        [Btn(texts.BTN_CHANGE, callback_data="change")],
        [Btn(texts.BTN_CANCEL, callback_data="cancel")],
    ])


def change_keyboard(req: dict) -> InlineKeyboardMarkup:
    buttons = [Btn(texts.LABELS[s.key], callback_data=f"edit:{s.key}") for s in active_steps(req)]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([Btn(texts.BTN_BACK_SUMMARY, callback_data="review_back")])
    return InlineKeyboardMarkup(rows)


async def show_review(context, chat_id: int, req: dict) -> None:
    req["step"] = "review"
    req["editing"] = False
    msg = await context.bot.send_message(chat_id, review_text(req), parse_mode=HTML,
                                         reply_markup=review_keyboard())
    req["q_msg"] = msg.message_id


async def submit(context, chat_id: int, req: dict, user: User) -> None:
    files = req["proposal"] + req["files"]
    ref = storage.save_request(user.id, user.username, user.full_name, req["answers"], files)
    context.user_data.pop("req", None)
    await context.bot.send_message(
        chat_id,
        texts.SENT_CONFIRMATION.format(first_name=esc(first_name(req, user)), ref=storage.format_ref(ref)),
        parse_mode=HTML,
        reply_markup=menu.menu_below(),
    )
    try:
        await team.send_request(context.bot, ref)
    except TelegramError:
        log.exception("Request %s is saved, but posting it to the team group failed.", storage.format_ref(ref))


# ---------- incoming messages ----------

async def send_status(context, msg: Message, req: dict, text: str) -> None:
    """One up-to-date status message at the bottom, carrying the step's buttons."""
    await retire_current(context, msg.chat.id, req)
    sent = await msg.reply_text(text, reply_markup=step_keyboard(req, BY_KEY[req["step"]]))
    req["status_msg"] = sent.message_id


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    msg = update.message
    req = get_req(context)
    if not req:
        await menu.send_welcome(context, chat_id)
        return

    step = BY_KEY.get(req.get("step"))
    if step is None or step.kind == "choice":
        await msg.reply_text(texts.HINT_TAP)
        return
    if step.kind == "proposal":
        await msg.reply_text(texts.PROPOSAL_EXPECTED)
        return

    text = msg.text.strip()
    if step.kind == "extra":
        previous = req["answers"].get("extra")
        req["answers"]["extra"] = f"{previous}\n\n{text}" if previous else text
        await send_status(context, msg, req, texts.EXTRA_STATUS)
        return

    limit = MAX_LENGTH.get(step.key)
    if limit and len(text) > limit:
        await msg.reply_text(texts.TOO_LONG_NAME if step.key == "name" else texts.TOO_LONG)
        return
    req["answers"][step.key] = text
    await retire_current(context, chat_id, req)
    await after_answer(context, chat_id, req, step.key)


def file_from(msg: Message) -> dict | None:
    if msg.document:
        f = {"kind": "document", "file_id": msg.document.file_id, "name": msg.document.file_name or "Document"}
    elif msg.photo:
        f = {"kind": "photo", "file_id": msg.photo[-1].file_id, "name": "Photo"}
    elif msg.video:
        f = {"kind": "video", "file_id": msg.video.file_id, "name": msg.video.file_name or "Video"}
    elif msg.voice:
        f = {"kind": "voice", "file_id": msg.voice.file_id, "name": "Voice note"}
    else:
        return None
    if msg.caption:
        f["caption"] = msg.caption
    return f


async def on_file(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    chat_id = msg.chat.id
    req = get_req(context)
    if not req:
        await msg.reply_text(texts.FILES_NO_REQUEST, reply_markup=menu.main_menu())
        return
    f = file_from(msg)
    if not f:
        return

    if req.get("step") == "proposal":
        f["role"] = "proposal"
        if req.pop("replace_proposal", False):
            req["proposal"] = []
        if len(req["proposal"]) >= MAX_FILES:
            await msg.reply_text(texts.FILES_LIMIT)
            return
        req["proposal"].append(f)
        req["has_proposal"] = True
        if f["kind"] == "document" and len(req["proposal"]) == 1:
            # A single PDF or Word file: that's the proposal, move straight on.
            q_msg, q_text = req.pop("q_msg", None), req.get("q_text", "")
            await delete(context, chat_id, req.pop("status_msg", None))
            if q_msg:
                try:
                    await context.bot.edit_message_text(
                        q_text + "\n\n" + texts.PROPOSAL_RECEIVED.format(name=esc(f["name"])),
                        chat_id=chat_id, message_id=q_msg, parse_mode=HTML)
                except TelegramError:
                    pass
            await after_answer(context, chat_id, req, "proposal")
        else:
            # Photos of pages: keep collecting until they tap Done.
            count = len(req["proposal"])
            text = texts.PROPOSAL_PAGES_ONE if count == 1 else texts.PROPOSAL_PAGES_MANY.format(count=count)
            await send_status(context, msg, req, text)

    elif req.get("step") == "extra":
        if len(req["files"]) >= MAX_FILES:
            await msg.reply_text(texts.FILES_LIMIT)
            return
        f["role"] = "extra"
        req["files"].append(f)
        await send_status(context, msg, req, texts.EXTRA_STATUS)

    else:
        await msg.reply_text(texts.FILES_NOT_NOW)


# ---------- button presses ----------

STEP_ACTIONS = ("ans", "skip", "back", "no_proposal", "proposal_done", "extra_done", "extra_clear")


async def on_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if not query.message or query.message.chat.type != "private":
        await query.answer()
        return
    chat_id = query.message.chat.id
    this_msg = query.message.message_id
    user = query.from_user
    req = get_req(context)
    action, _, arg = query.data.partition(":")

    if action == "start_request":
        await query.answer()
        await clear_buttons(context, chat_id, this_msg)
        await begin_request(context, chat_id, user)
        return

    if not req:
        await query.answer(texts.STALE_BUTTON)
        await clear_buttons(context, chat_id, this_msg)
        return

    # Buttons tied to one question must match the question currently showing.
    if action in STEP_ACTIONS and req.get("step") != arg.split(":")[0]:
        await query.answer(texts.STALE_BUTTON)
        await clear_buttons(context, chat_id, this_msg)
        return

    await query.answer()

    if action == "ans":
        key, index = arg.split(":")
        answer = BY_KEY[key].options[int(index)]
        req["answers"][key] = answer
        req.pop("q_msg", None)
        await query.edit_message_text(query.message.text_html + f"\n\n✓ {esc(answer)}", parse_mode=HTML)
        await after_answer(context, chat_id, req, key)

    elif action == "skip":
        req["answers"].pop(arg, None)
        req.pop("q_msg", None)
        await query.edit_message_text(query.message.text_html + f"\n\n<i>{texts.SKIPPED}</i>", parse_mode=HTML)
        await after_answer(context, chat_id, req, arg)

    elif action == "back":
        prev = neighbour(req, arg, -1)
        await retire_current(context, chat_id, req)
        await clear_buttons(context, chat_id, this_msg)
        if prev:
            await ask(context, chat_id, req, prev)

    elif action == "no_proposal":
        req["proposal"] = []
        req["has_proposal"] = False
        req.pop("replace_proposal", None)
        req.pop("q_msg", None)
        await delete(context, chat_id, req.pop("status_msg", None))
        await query.edit_message_text(query.message.text_html + f"\n\n<i>{texts.PROPOSAL_NONE}</i>",
                                      parse_mode=HTML)
        await after_answer(context, chat_id, req, "proposal")

    elif action == "proposal_done":
        req.pop("replace_proposal", None)
        await retire_current(context, chat_id, req)
        await clear_buttons(context, chat_id, this_msg)
        await after_answer(context, chat_id, req, "proposal")

    elif action == "extra_done":
        await retire_current(context, chat_id, req)
        await clear_buttons(context, chat_id, this_msg)
        await after_answer(context, chat_id, req, "extra")

    elif action == "extra_clear":
        req["answers"].pop("extra", None)
        req["files"] = []
        await retire_current(context, chat_id, req)
        await clear_buttons(context, chat_id, this_msg)
        await ask(context, chat_id, req, "extra")

    elif action == "profile_ok":
        p = req["profile"]
        req["answers"]["name"] = p["name"]
        req["answers"]["department"] = p["department"]
        req["use_profile"] = True
        req.pop("q_msg", None)
        await query.edit_message_text(query.message.text_html + "\n\n✓", parse_mode=HTML)
        await ask(context, chat_id, req, STEPS[0].key)

    elif action == "profile_update":
        req["use_profile"] = False
        req.pop("q_msg", None)
        await query.edit_message_reply_markup(reply_markup=None)
        await ask(context, chat_id, req, STEPS[0].key)

    elif action == "resume":
        await query.edit_message_reply_markup(reply_markup=None)
        await retire_current(context, chat_id, req)
        await show_current(context, chat_id, req)

    elif action == "restart":
        await query.edit_message_reply_markup(reply_markup=None)
        await retire_current(context, chat_id, req)
        context.user_data.pop("req", None)
        await start_new(context, chat_id, user)

    elif action == "cancel":
        for slot in ("q_msg", "status_msg"):
            if req.get(slot) == this_msg:
                req.pop(slot)
        await query.edit_message_text(texts.CANCEL_CONFIRM, reply_markup=InlineKeyboardMarkup([[
            Btn(texts.BTN_CANCEL_YES, callback_data="cancel_yes"),
            Btn(texts.BTN_CANCEL_NO, callback_data="cancel_no"),
        ]]))

    elif action == "cancel_yes":
        await retire_current(context, chat_id, req)
        context.user_data.pop("req", None)
        await query.edit_message_text(texts.CANCELLED, reply_markup=menu.back_to_menu())

    elif action == "cancel_no":
        await delete(context, chat_id, this_msg)
        await retire_current(context, chat_id, req)
        await show_current(context, chat_id, req)

    elif action == "change":
        await query.edit_message_reply_markup(reply_markup=change_keyboard(req))

    elif action == "review_back":
        await query.edit_message_reply_markup(reply_markup=review_keyboard())

    elif action == "edit":
        req["editing"] = True
        await retire_current(context, chat_id, req)
        await clear_buttons(context, chat_id, this_msg)
        await ask(context, chat_id, req, arg)

    elif action == "review":
        await retire_current(context, chat_id, req)
        await clear_buttons(context, chat_id, this_msg)
        await show_review(context, chat_id, req)

    elif action == "send":
        if req.get("step") != "review":
            return
        await query.edit_message_reply_markup(reply_markup=None)
        missing = next_missing(req)
        if missing:  # e.g. they removed their proposal, so we now need a description
            req["editing"] = True
            await ask(context, chat_id, req, missing)
            return
        req["step"] = "sending"  # stops a double tap sending twice
        await submit(context, chat_id, req, user)
