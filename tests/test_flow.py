"""Runs the real bot code against a pretend Telegram, playing the part of students and the team.

Run it with:  python3 tests/test_flow.py

The pretend Telegram is strict in the same ways the real one is: it rejects broken formatting,
messages that are too long, edits to messages that no longer exist, edits that change nothing,
buttons whose data is too long, and button taps answered twice. Any of those, or any crash in
the bot, makes the run fail.
"""

import asyncio
import os
import sys
import tempfile
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP = Path(tempfile.mkdtemp(prefix="botsim-"))
TEAM_ID = -1005550001
os.environ["TEAM_CHAT_ID"] = str(TEAM_ID)

from telegram import (CallbackQuery, Chat, ChatMemberLeft, ChatMemberMember, ChatMemberUpdated,  # noqa: E402
                      Document, Message, MessageEntity, PhotoSize, Update, User)
from telegram.error import BadRequest  # noqa: E402
from telegram.ext import Application, ExtBot, PicklePersistence  # noqa: E402

import bot  # noqa: E402
import storage  # noqa: E402

storage.DB_PATH = TMP / "studio.db"
storage.init()

ALLOWED_TAGS = {"b", "i", "u", "s", "a", "code", "pre"}
ENTITY = {"b": MessageEntity.BOLD, "i": MessageEntity.ITALIC, "u": MessageEntity.UNDERLINE,
          "s": MessageEntity.STRIKETHROUGH, "code": MessageEntity.CODE, "pre": MessageEntity.PRE,
          "a": MessageEntity.TEXT_LINK}


def u16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


class TelegramHTML(HTMLParser):
    """Turns bot HTML into plain text + formatting, rejecting anything Telegram would reject."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.stack, self.entities = "", [], []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            raise BadRequest(f"Can't parse entities: unsupported start tag \"{tag}\"")
        self.stack.append((tag, u16(self.text), dict(attrs)))

    def handle_endtag(self, tag):
        if not self.stack or self.stack[-1][0] != tag:
            raise BadRequest(f"Can't parse entities: unexpected end tag \"{tag}\"")
        tag, start, attrs = self.stack.pop()
        length = u16(self.text) - start
        if length:
            self.entities.append(MessageEntity(ENTITY[tag], start, length, url=attrs.get("href")))

    def handle_data(self, data):
        self.text += data

    @classmethod
    def parse(cls, html_text):
        p = cls()
        p.feed(html_text)
        p.close()
        if p.stack:
            raise BadRequest(f"Can't parse entities: unclosed tag \"{p.stack[-1][0]}\"")
        return p.text, p.entities


class FakeTelegram(ExtBot):
    """Stands in for Telegram's servers. Keeps every chat's messages and enforces the rules."""

    def __setattr__(self, key, value):  # the library locks bot objects; our test bot needs to change
        object.__setattr__(self, key, value)

    def __init__(self):
        super().__init__(token="123456:TEST")
        self.chats: dict[int, dict[int, Message]] = {}
        self.next_id: dict[int, int] = {}
        self.log: list[str] = []
        self.answered: set[str] = set()
        self.alerts: list[str] = []
        self.left_chats: list[int] = []
        self.me = User(999, "Studio Bot", is_bot=True, username="studio_test_bot")

    async def get_me(self, *a, **k):
        self._bot_user = self.me
        return self.me

    # --- helpers -------------------------------------------------------
    def new_id(self, chat_id):
        self.next_id[chat_id] = self.next_id.get(chat_id, 0) + 1
        return self.next_id[chat_id]

    def chat_obj(self, chat_id):
        return Chat(chat_id, Chat.PRIVATE if chat_id > 0 else Chat.SUPERGROUP)

    @staticmethod
    def check_markup(markup):
        if markup is None:
            return
        for row in markup.inline_keyboard:
            for b in row:
                if b.callback_data and len(b.callback_data.encode()) > 64:
                    raise BadRequest("BUTTON_DATA_INVALID")

    def render(self, text, parse_mode):
        if not text:
            raise BadRequest("Message text is empty")
        plain, entities = TelegramHTML.parse(text) if parse_mode == "HTML" else (text, [])
        if len(plain) > 4096:
            raise BadRequest("Message is too long")
        return plain, entities

    def store(self, chat_id, plain, entities, markup, **extra):
        self.check_markup(markup)
        mid = self.new_id(chat_id)
        msg = Message(mid, datetime.now(timezone.utc), self.chat_obj(chat_id), from_user=self.me,
                      text=plain, entities=entities or None, reply_markup=markup, **extra)
        msg.set_bot(self)
        self.chats.setdefault(chat_id, {})[mid] = msg
        return msg

    def existing(self, chat_id, message_id):
        msg = self.chats.get(chat_id, {}).get(message_id)
        if msg is None:
            raise BadRequest("Message to edit not found")
        return msg

    # --- the Telegram methods the bot uses -----------------------------
    async def send_message(self, chat_id, text, parse_mode=None, reply_markup=None, **kw):
        plain, entities = self.render(text, parse_mode)
        msg = self.store(chat_id, plain, entities, reply_markup)
        self.log.append(f"[{chat_id}] BOT: {plain}" + self.buttons_str(reply_markup))
        return msg

    async def edit_message_text(self, text, chat_id=None, message_id=None, parse_mode=None,
                                reply_markup=None, **kw):
        old = self.existing(chat_id, message_id)
        plain, entities = self.render(text, parse_mode)
        if plain == old.text and reply_markup == old.reply_markup and (entities or None) == (old.entities or None):
            raise BadRequest("Message is not modified")
        self.check_markup(reply_markup)
        new = Message(message_id, old.date, old.chat, from_user=self.me, text=plain,
                      entities=entities or None, reply_markup=reply_markup)
        new.set_bot(self)
        self.chats[chat_id][message_id] = new
        self.log.append(f"[{chat_id}] (edited #{message_id}) {plain}" + self.buttons_str(reply_markup))
        return new

    async def edit_message_reply_markup(self, chat_id=None, message_id=None, reply_markup=None, **kw):
        old = self.existing(chat_id, message_id)
        if reply_markup == old.reply_markup:
            raise BadRequest("Message is not modified")
        self.check_markup(reply_markup)
        new = Message(message_id, old.date, old.chat, from_user=old.from_user, text=old.text,
                      entities=old.entities or None, reply_markup=reply_markup)
        new.set_bot(self)
        self.chats[chat_id][message_id] = new
        return new

    async def delete_message(self, chat_id, message_id, **kw):
        if message_id not in self.chats.get(chat_id, {}):
            raise BadRequest("Message to delete not found")
        del self.chats[chat_id][message_id]
        return True

    async def answer_callback_query(self, callback_query_id, text=None, show_alert=None, **kw):
        if callback_query_id in self.answered:
            raise BadRequest("Query is too old and response timeout expired or query id is invalid")
        self.answered.add(callback_query_id)
        if text:
            self.alerts.append(text)
        return True

    async def _send_file(self, kind, chat_id, file_id, caption=None, **kw):
        if caption and len(caption) > 1024:
            raise BadRequest("Message caption is too long")
        msg = self.store(chat_id, f"<{kind} {file_id}>", None, None)
        self.log.append(f"[{chat_id}] BOT sends {kind} {file_id} | caption: {caption}")
        return msg

    async def send_document(self, chat_id, document, caption=None, **kw):
        return await self._send_file("document", chat_id, document, caption)

    async def send_photo(self, chat_id, photo, caption=None, **kw):
        return await self._send_file("photo", chat_id, photo, caption)

    async def send_video(self, chat_id, video, caption=None, **kw):
        return await self._send_file("video", chat_id, video, caption)

    async def send_voice(self, chat_id, voice, caption=None, **kw):
        return await self._send_file("voice", chat_id, voice, caption)

    async def leave_chat(self, chat_id, **kw):
        self.left_chats.append(chat_id)
        return True

    async def set_my_commands(self, *a, **k):
        return True

    @staticmethod
    def buttons_str(markup):
        if not markup:
            return ""
        return "\n      " + "  ".join(f"[{b.text}]" for row in markup.inline_keyboard for b in row)


class Sim:
    """Plays users. Builds real Telegram updates and feeds them through the real bot."""

    def __init__(self, persistence_file: Path):
        self.tg = FakeTelegram()
        self.persistence_file = persistence_file
        self.app = None
        self.errors: list[BaseException] = []
        self.update_id = 0
        self.query_id = 0

    async def start(self):
        self.app = (Application.builder().bot(self.tg)
                    .persistence(PicklePersistence(filepath=self.persistence_file))
                    .updater(None).build())
        bot.add_handlers(self.app)

        async def capture(update, context):
            self.errors.append(context.error)

        self.app.add_error_handler(capture)
        await self.app.initialize()

    async def restart(self):
        """Like stopping the bot with Ctrl+C and starting it again."""
        await self.app.update_persistence()
        await self.app.persistence.flush()
        await self.app.shutdown()
        old_tg = self.tg
        self.tg = FakeTelegram()
        self.tg.chats, self.tg.next_id = old_tg.chats, old_tg.next_id  # Telegram keeps the chats
        self.tg.log = old_tg.log
        await self.start()

    async def feed(self, update):
        self.update_id += 1
        await self.app.process_update(update)
        if self.errors:
            raise AssertionError(f"Bot crashed: {self.errors[0]!r}") from self.errors[0]

    def user_message(self, user, chat_id, **kw):
        mid = self.tg.new_id(chat_id)
        chat = Chat(chat_id, Chat.PRIVATE if chat_id > 0 else Chat.SUPERGROUP, title=None if chat_id > 0 else "Team")
        msg = Message(mid, datetime.now(timezone.utc), chat, from_user=user, **kw)
        msg.set_bot(self.tg)
        self.tg.chats.setdefault(chat_id, {})[mid] = msg
        return msg

    async def say(self, user, text, chat_id=None):
        chat_id = chat_id or user.id
        entities = None
        if text.startswith("/"):
            cmd = text.split()[0]
            entities = [MessageEntity(MessageEntity.BOT_COMMAND, 0, len(cmd))]
        self.tg.log.append(f"[{chat_id}] {user.first_name}: {text}")
        msg = self.user_message(user, chat_id, text=text, entities=entities)
        await self.feed(Update(self.update_id, message=msg))

    async def send_doc(self, user, name):
        self.tg.log.append(f"[{user.id}] {user.first_name} sends file: {name}")
        doc = Document(f"file-{name}", f"u-{name}", file_name=name)
        await self.feed(Update(self.update_id, message=self.user_message(user, user.id, document=doc)))

    async def send_photo(self, user, tag="photo", caption=None):
        self.tg.log.append(f"[{user.id}] {user.first_name} sends a photo ({tag})" + (f": {caption}" if caption else ""))
        photo = [PhotoSize(f"file-{tag}", f"u-{tag}", 800, 600)]
        msg = self.user_message(user, user.id, photo=photo, caption=caption)
        await self.feed(Update(self.update_id, message=msg))

    def visible_buttons(self, chat_id):
        found = []
        for msg in sorted(self.tg.chats.get(chat_id, {}).values(), key=lambda m: m.message_id, reverse=True):
            if msg.reply_markup:
                found += [(msg, b) for row in msg.reply_markup.inline_keyboard for b in row]
        return found

    def find_button(self, chat_id, label):
        for msg, b in self.visible_buttons(chat_id):
            if b.text == label:
                return msg, b
        names = [b.text for _, b in self.visible_buttons(chat_id)]
        raise AssertionError(f"No button '{label}' visible in chat {chat_id}. Visible: {names}")

    def make_query(self, user, msg, data):
        self.query_id += 1
        q = CallbackQuery(str(self.query_id), user, "inst", message=msg, data=data)
        q.set_bot(self.tg)
        return q

    async def tap(self, user, label, chat_id=None):
        chat_id = chat_id or user.id
        msg, b = self.find_button(chat_id, label)
        self.tg.log.append(f"[{chat_id}] {user.first_name} taps [{label}]")
        await self.feed(Update(self.update_id, callback_query=self.make_query(user, msg, b.callback_data)))
        assert str(self.query_id) in self.tg.answered, f"Tapping [{label}] left the button spinning"

    async def double_tap(self, user, label):
        """Two taps on the same button before the bot has replied to the first."""
        msg, b = self.find_button(user.id, label)
        self.tg.log.append(f"[{user.id}] {user.first_name} double-taps [{label}]")
        q1, q2 = self.make_query(user, msg, b.callback_data), self.make_query(user, msg, b.callback_data)
        await self.feed(Update(self.update_id, callback_query=q1))
        await self.feed(Update(self.update_id, callback_query=q2))

    async def tap_old(self, user, msg, data):
        """Taps a button on an old message that may have changed since."""
        self.tg.log.append(f"[{user.id}] {user.first_name} taps an OLD button ({data})")
        await self.feed(Update(self.update_id, callback_query=self.make_query(user, msg, data)))

    def last_bot_text(self, chat_id):
        msgs = [m for m in self.tg.chats.get(chat_id, {}).values() if m.from_user and m.from_user.is_bot]
        return max(msgs, key=lambda m: m.message_id).text if msgs else ""

    def all_text(self, chat_id):
        return "\n".join(m.text or "" for m in self.tg.chats.get(chat_id, {}).values())


def check(cond, what):
    if not cond:
        raise AssertionError(what)
    print(f"  ✓ {what}")


ADA = User(1001, "Ada", is_bot=False, last_name="Okafor", username="ada_o")
TUNDE = User(1002, "Tunde", is_bot=False)          # no username
CHIOMA = User(1003, "Chioma", is_bot=False, username="chi")
STEPH = User(2001, "Stephanie", is_bot=False)
TOBI = User(2002, "Tobi", is_bot=False)


async def scenario_main_flow(sim: Sim):
    print("\n1. New student with a PDF proposal, full journey")
    await sim.say(ADA, "/start")
    check("Welcome to" in sim.last_bot_text(ADA.id), "/start shows the welcome")
    await sim.tap(ADA, "Our services")
    await sim.tap(ADA, "« Back to menu")
    await sim.tap(ADA, "Get started")
    check("Send us your project proposal" in sim.last_bot_text(ADA.id), "first question asks for the proposal")
    await sim.say(ADA, "here it is")
    check("Please send your proposal" in sim.last_bot_text(ADA.id), "typing instead of a file gets a gentle hint")
    await sim.send_doc(ADA, "proposal.pdf")
    check("Question 1 of 5" in sim.last_bot_text(ADA.id), "PDF accepted, moves on with a counter (1 of 5)")
    await sim.say(ADA, "Ada Okafor")
    await sim.send_photo(ADA)
    check("send files at the end" in sim.last_bot_text(ADA.id), "a photo at the wrong time is handled kindly")
    await sim.say(ADA, "Computer & Information Sciences <CIS>")
    service_q = max(sim.tg.chats[ADA.id].values(), key=lambda m: m.message_id)
    await sim.say(ADA, "build it pls")
    check("choose one of the options" in sim.last_bot_text(ADA.id), "typing on a tap-question gets a hint")
    await sim.tap(ADA, "Build my project")
    await sim.tap_old(ADA, service_q, "ans:service:1")
    check("already been answered" in sim.tg.alerts[-1], "tapping an old answered question is ignored politely")
    await sim.tap(ADA, "« Back")
    check("What do you need from us?" in sim.last_bot_text(ADA.id), "Back goes to the previous question")
    await sim.tap(ADA, "Build it with me")
    await sim.tap(ADA, "2–4 weeks")
    check("Anything else" in sim.last_bot_text(ADA.id), "last step: anything else")
    await sim.say(ADA, "Can I pay in parts? Also is <b>Flutter</b> ok & fine?")
    await sim.send_photo(ADA, "error-screenshot", caption="this error")
    check("Anything more?" in sim.last_bot_text(ADA.id), "extra text and screenshot accepted")
    await sim.tap(ADA, "That's all")
    review = sim.last_bot_text(ADA.id)
    check("Proposal: proposal.pdf" in review and "Needs: Build it with me" in review, "summary shows the answers")
    check("<b>Flutter</b>" in review, "student's own < > & characters shown safely")
    await sim.tap(ADA, "Change something")
    await sim.tap(ADA, "Needed by")
    await sim.tap(ADA, "Within a week")
    check("Needed by: Within a week" in sim.last_bot_text(ADA.id), "changing an answer returns to the summary")
    await sim.double_tap(ADA, "Send request")
    sent = sim.last_bot_text(ADA.id)
    check("reference number is #0001" in sent, "request sent with reference #0001")
    check(sim.all_text(ADA.id).count("reference number") == 1, "double-tapping Send only sends once")

    team = sim.all_text(TEAM_ID)
    check("New request #0001" in team and "Needs: Build it with me" in team, "team group got the request")
    check("<document file-proposal.pdf>" in team and "<photo file-error-screenshot>" in team,
          "proposal and screenshot forwarded to the team")
    check(any("#0001 · Proposal" in line for line in sim.tg.log), "proposal labelled in the group")

    print("\n   Team picks it up")
    await sim.tap(STEPH, "I'll handle this", chat_id=TEAM_ID)
    check("Being handled by Stephanie" in sim.all_text(TEAM_ID), "group message shows who's handling it")
    check("Stephanie from our team will be handling" in sim.last_bot_text(ADA.id), "student is told Stephanie has it")
    claim_msg = next(m for m in sim.tg.chats[TEAM_ID].values() if m.text and "New request #0001" in m.text)
    await sim.tap_old(TOBI, claim_msg, "claim:1")
    check("Already being handled by Stephanie" in sim.tg.alerts[-1], "a second claim is refused")
    await sim.say(STEPH, "/find 1", chat_id=TEAM_ID)
    check(sim.all_text(TEAM_ID).count("New request #0001") == 2, "/find 1 shows the request again")
    await sim.say(STEPH, "/find 99", chat_id=TEAM_ID)
    check("couldn't find request #0099" in sim.last_bot_text(TEAM_ID), "/find with a wrong number explains")


async def scenario_returning(sim: Sim):
    print("\n2. Same student comes back, sends photos of the pages")
    await sim.say(ADA, "/new")
    check("Welcome back, Ada" in sim.last_bot_text(ADA.id), "returning student is recognised")
    await sim.tap(ADA, "Yes, continue")
    await sim.send_photo(ADA, "page1")
    await sim.send_photo(ADA, "page2")
    check("2 pages so far" in sim.last_bot_text(ADA.id), "pages are counted")
    await sim.tap(ADA, "Done")
    check("Question 1 of 3" in sim.last_bot_text(ADA.id), "name and department skipped (1 of 3)")
    await sim.tap(ADA, "Help me understand my project")
    await sim.tap(ADA, "Not sure yet")
    await sim.tap(ADA, "That's all")
    await sim.tap(ADA, "Send request")
    check("#0002" in sim.last_bot_text(ADA.id), "second request is #0002")
    check("Returning customer: request no. 2" in sim.all_text(TEAM_ID), "team sees she's a returning customer")


async def scenario_no_proposal(sim: Sim):
    print("\n3. Student without a proposal, then adds one from the summary")
    await sim.say(TUNDE, "hello")
    check("Welcome to" in sim.last_bot_text(TUNDE.id), "random text with no request shows the menu")
    await sim.say(TUNDE, "/help")
    check("Welcome to" in sim.last_bot_text(TUNDE.id), "unknown command shows the menu")
    await sim.send_doc(TUNDE, "random.pdf")
    check("tap Get started" in sim.last_bot_text(TUNDE.id), "a file with no request explains what to do")
    await sim.tap(TUNDE, "Get started")
    await sim.tap(TUNDE, "I don't have one yet")
    check("Question 1 of 7" in sim.last_bot_text(TUNDE.id), "no proposal means a few more questions (1 of 7)")
    await sim.say(TUNDE, "Tunde Bakare")
    await sim.say(TUNDE, "Mass Communication")
    await sim.tap(TUNDE, "Skip")
    long_desc = "A hostel booking app for students. " * 120
    await sim.say(TUNDE, long_desc[:4000])
    await sim.tap(TUNDE, "Finish or fix my project")
    await sim.tap(TUNDE, "1–2 months")
    await sim.tap(TUNDE, "That's all")
    check("Project title: Not provided" in sim.last_bot_text(TUNDE.id), "skipped title shows as not provided")
    await sim.tap(TUNDE, "Change something")
    await sim.tap(TUNDE, "Proposal")
    await sim.send_doc(TUNDE, "my_proposal.docx")
    review = sim.last_bot_text(TUNDE.id)
    check("Proposal: my_proposal.docx" in review and "About the project" not in review,
          "adding a proposal later removes the describe-your-project questions")
    await sim.tap(TUNDE, "Send request")
    check("#0003" in sim.last_bot_text(TUNDE.id), "request #0003 sent")
    team = sim.all_text(TEAM_ID)
    check("no username, tap the name" in team, "team is told when a student has no username")


async def scenario_remove_proposal(sim: Sim):
    print("\n4. Student removes their proposal at the summary")
    await sim.say(CHIOMA, "/start")
    await sim.tap(CHIOMA, "Get started")
    await sim.send_doc(CHIOMA, "proposal.pdf")
    await sim.say(CHIOMA, "Chioma Eze")
    await sim.say(CHIOMA, "Computer Science")
    await sim.tap(CHIOMA, "Something else")
    await sim.tap(CHIOMA, "Within a week")
    await sim.tap(CHIOMA, "That's all")
    await sim.tap(CHIOMA, "Change something")
    await sim.tap(CHIOMA, "Proposal")
    check("Keep the one I sent" in FakeTelegram.buttons_str(
        max(sim.tg.chats[CHIOMA.id].values(), key=lambda m: m.message_id).reply_markup), "can keep the current proposal")
    await sim.tap(CHIOMA, "I don't have one yet")
    check("Tell us a bit about your project" in sim.last_bot_text(CHIOMA.id),
          "without a proposal, the bot asks them to describe the project")
    await sim.say(CHIOMA, "An attendance system with face recognition.")
    review = sim.last_bot_text(CHIOMA.id)
    check("Proposal: Not provided" in review and "attendance system" in review, "summary updated")
    await sim.tap(CHIOMA, "Send request")
    check("#0004" in sim.last_bot_text(CHIOMA.id), "request #0004 sent")


async def scenario_cancel_and_resume(sim: Sim):
    print("\n5. Cancelling, changing your mind, and picking up after a restart")
    await sim.tap(CHIOMA, "« Back to menu")
    await sim.tap(CHIOMA, "Get started")
    check("Welcome back, Chioma" in sim.last_bot_text(CHIOMA.id), "profile check appears")
    await sim.tap(CHIOMA, "Update my details")
    await sim.tap(CHIOMA, "Cancel")
    await sim.tap(CHIOMA, "No, keep going")
    check("Send us your project proposal" in sim.last_bot_text(CHIOMA.id), "'No, keep going' returns to the question")
    await sim.send_doc(CHIOMA, "v2.pdf")
    await sim.say(CHIOMA, "Chioma N. Eze")
    print("   (bot restarts here)")
    await sim.restart()
    await sim.say(CHIOMA, "/start")
    check("request in progress" in sim.last_bot_text(CHIOMA.id), "after a restart, /start offers to continue")
    await sim.tap(CHIOMA, "Continue")
    check("What department are you in?" in sim.last_bot_text(CHIOMA.id), "continues at the exact question")
    await sim.tap(CHIOMA, "Cancel")
    await sim.tap(CHIOMA, "Yes, cancel")
    check("Request cancelled" in sim.last_bot_text(CHIOMA.id), "cancel clears the request")
    await sim.say(CHIOMA, "/new")
    check("Welcome back, Chioma" in sim.last_bot_text(CHIOMA.id), "a fresh request starts after cancelling")
    await sim.tap(CHIOMA, "Cancel")
    await sim.tap(CHIOMA, "Yes, cancel")


async def scenario_groups(sim: Sim):
    print("\n6. Group safety")
    stranger_group = Chat(-100777, Chat.SUPERGROUP, title="Random group")
    upd = ChatMemberUpdated(stranger_group, STEPH, datetime.now(timezone.utc),
                            ChatMemberLeft(sim.tg.me), ChatMemberMember(sim.tg.me))
    await sim.feed(Update(sim.update_id, my_chat_member=upd))
    check(-100777 in sim.tg.left_chats, "bot leaves a group that isn't the team group")
    await sim.say(STEPH, "/connect", chat_id=TEAM_ID)
    check("This group is connected" in sim.last_bot_text(TEAM_ID), "/connect in the team group confirms it")
    await sim.say(STEPH, "/start", chat_id=TEAM_ID)
    check("Welcome to" not in sim.last_bot_text(TEAM_ID), "/start in the team group doesn't start a request")


async def scenario_reset(sim: Sim):
    print("\n7. Testing reset (/resetme)")
    os.environ.pop("ALLOW_RESET", None)
    await sim.say(ADA, "/resetme")
    check("Welcome to" in sim.last_bot_text(ADA.id), "with testing mode off, /resetme just shows the menu")
    check(storage.last_profile(ADA.id) is not None, "...and nothing is deleted")
    os.environ["ALLOW_RESET"] = "1"
    await sim.say(ADA, "/resetme")
    check("forgotten you" in sim.all_text(ADA.id), "with testing mode on, the bot confirms the reset")
    check(storage.last_profile(ADA.id) is None, "her saved requests are gone")
    await sim.say(ADA, "/new")
    check("Send us your project proposal" in sim.last_bot_text(ADA.id), "she now starts as a brand-new student")
    os.environ.pop("ALLOW_RESET", None)


async def main():
    sim = Sim(TMP / "state.pickle")
    await sim.start()
    scenarios = [scenario_main_flow, scenario_returning, scenario_no_proposal,
                 scenario_remove_proposal, scenario_cancel_and_resume, scenario_groups, scenario_reset]
    try:
        for s in scenarios:
            await s(sim)
    except AssertionError as e:
        print(f"\n✗ FAILED: {e}\n\nLast things that happened:")
        print("\n".join(sim.tg.log[-25:]))
        raise SystemExit(1)
    finally:
        if "--transcript" in sys.argv:
            print("\n\n========== FULL TRANSCRIPT ==========")
            print("\n".join(sim.tg.log))
    print(f"\nAll {len(scenarios)} scenarios passed.")


if __name__ == "__main__":
    asyncio.run(main())
