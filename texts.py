"""Everything the bot says lives here, so wording can be changed without touching the logic.

Text inside <b>...</b> shows in bold, <i>...</i> in italics.
Words in {curly brackets} are filled in by the bot, so leave those as they are.
"""

STUDIO_NAME = "[Studio Name]"

# ---------- Main menu ----------

WELCOME = (
    f"Welcome to {STUDIO_NAME}.\n\n"
    "We help final year students with their software projects: building it, finishing or "
    "fixing it, and making sure you understand it before your defence.\n\n"
    "It takes about a minute to tell us what you need, and someone from our team will "
    "get back to you within 24 hours."
)

SERVICES = (
    "<b>Our services</b>\n\n"
    "We're finalising our list of services. In the meantime, tap Get started and "
    "tell us what you need. We'll let you know how we can help."
)

FAQ = (
    "<b>Common questions</b>\n\n"
    "We're putting these together. If you have a question now, tap Get started and "
    "ask it at the end. We'll answer it directly."
)

ABOUT = (
    f"<b>About {STUDIO_NAME}</b>\n\n"
    "We're a small team that helps final year students with their software projects."
)

TALK = (
    "<b>Talk to someone</b>\n\n"
    "This is coming soon. For now, tap Get started and a team member will reach out to you."
)

# ---------- The request ----------

REQUEST_INTRO = "Let's get started. It takes about a minute, and you can cancel at any time."

PROGRESS = "Question {n} of {total}"

PROFILE_CHECK = (
    "Welcome back, {first_name}. Are these details still correct?\n\n"
    "<b>{name}</b>\n{department}"
)

# Each question: the main line, then an optional hint underneath.
Q_PROPOSAL = "Send us your project proposal, the one from your mini defence."
H_PROPOSAL = (
    "We'll read it, so you don't have to type everything out. "
    "A PDF, a Word document or photos of the pages all work."
)

Q_NAME = "What's your full name?"
H_NAME = ""

Q_DEPARTMENT = "What department are you in?"
H_DEPARTMENT = ""

Q_TITLE = "What's your project title?"
H_TITLE = "If you don't have one yet, tap Skip."

Q_DESCRIPTION = "Tell us a bit about your project."
H_DESCRIPTION = "You don't need technical terms. Just explain it in your own words."

Q_SERVICE = "What do you need from us?"
H_SERVICE = ""
SERVICE_OPTIONS = [  # Placeholders until the services are final.
    "Build my project",
    "Build it with me",
    "Finish or fix my project",
    "Help me understand my project",
    "Something else",
]

Q_DEADLINE = "When do you need it ready?"
H_DEADLINE = ""
DEADLINE_OPTIONS = [
    "Within a week",
    "2–4 weeks",
    "1–2 months",
    "Not sure yet",
]

Q_EXTRA = "Anything else you'd like to add or ask us?"
H_EXTRA = "You can also send screenshots or other files. If not, tap That's all."

# Short names for each answer, used on the summary screen and in the team group.
LABELS = {
    "proposal": "Proposal",
    "name": "Name",
    "department": "Department",
    "title": "Project title",
    "description": "About the project",
    "service": "Needs",
    "deadline": "Needed by",
    "files": "Other files",
    "extra": "Anything else",
}

PROPOSAL_RECEIVED = "✓ Received: {name}"
PROPOSAL_PAGES_ONE = "Got it ✓\n\n1 page so far. Send more pages, or tap Done."
PROPOSAL_PAGES_MANY = "Got it ✓\n\n{count} pages so far. Send more pages, or tap Done."
PROPOSAL_NONE = "No proposal yet"
PROPOSAL_EXPECTED = "Please send your proposal as a file or photos, or tap \"I don't have one yet\"."

EXTRA_STATUS = "Got it ✓ Anything more? Send it, or tap That's all."

FILES_LIMIT = "That's the most files we can take for one request. Tap That's all to continue."
FILES_NOT_NOW = "Thanks! You'll be able to send files at the end of this request."
FILES_NO_REQUEST = "If you'd like to share files with us, tap Get started and you can send them there."

HINT_TAP = "Please choose one of the options above."
TOO_LONG_NAME = "That looks a bit long. Could you send just your full name?"
TOO_LONG = "That's a bit long for this one. Could you shorten it?"
NOT_PROVIDED = "Not provided"
SKIPPED = "Skipped"

REVIEW_TITLE = "Here's your request. Please check it before sending."
REVIEW_PRIVACY = (
    "Only our team will see your details and files, and we'll use them only to help with your request."
)

CANCEL_CONFIRM = "Cancel this request? Your answers won't be saved."
CANCELLED = "Request cancelled. You can start a new one any time."
RESUME_PROMPT = "You have a request in progress. Would you like to continue where you left off?"
RESET_DONE = "Done. The bot has forgotten you, so you can try it as a brand-new student."

STALE_BUTTON = "That question has already been answered."

SENT_CONFIRMATION = (
    "Thank you, {first_name}. We've received your request.\n\n"
    "Your reference number is <b>{ref}</b>.\n\n"
    "Someone from our team will message you on Telegram within 24 hours."
)

CLAIMED_NOTICE = (
    "Hi {first_name}, {handler} from our team will be handling your request ({ref}) "
    "and will message you shortly."
)

# ---------- Team group ----------

TEAM_NEW = "🆕 New request {ref}"
TEAM_RETURNING = "Returning customer: request no. {count}"
TEAM_NO_USERNAME = "(no username, tap the name to open their profile)"
TEAM_ATTACHED = "attached below"
TEAM_FILES_BELOW = "{count} (attached below)"
TEAM_PROPOSAL_CAPTION = "{ref} · Proposal"
TEAM_FULL_TEXT = "{ref}: {label} (full text)"
TEAM_CLAIMED = "✅ Being handled by {name}"
TEAM_CLAIM_DONE = "You're handling this one."
TEAM_ALREADY = "Already being handled by {name}."
TEAM_CONNECT = (
    "Hi! To connect this group, add this line to the bot's .env file and restart the bot:\n\n"
    "<code>TEAM_CHAT_ID={chat_id}</code>"
)
TEAM_CONNECTED = "This group is connected. New requests will appear here."
TEAM_FIND_USAGE = "Send the reference number, like this: /find 7"
TEAM_NOT_FOUND = "I couldn't find request {ref}."

# ---------- Buttons ----------

BTN_REQUEST = "Get started"
BTN_SERVICES = "Our services"
BTN_FAQ = "Common questions"
BTN_ABOUT = "About us"
BTN_TALK = "Talk to someone"
BTN_MENU = "« Back to menu"

BTN_BACK = "« Back"
BTN_SKIP = "Skip"
BTN_CANCEL = "Cancel"
BTN_DONE = "Done"
BTN_NO_PROPOSAL = "I don't have one yet"
BTN_KEEP_PROPOSAL = "Keep the one I sent"
BTN_THATS_ALL = "That's all"
BTN_CLEAR_EXTRA = "Clear what I added"
BTN_DETAILS_OK = "Yes, continue"
BTN_DETAILS_UPDATE = "Update my details"
BTN_SEND = "Send request"
BTN_CHANGE = "Change something"
BTN_BACK_SUMMARY = "« Back to summary"
BTN_CANCEL_YES = "Yes, cancel"
BTN_CANCEL_NO = "No, keep going"
BTN_CONTINUE = "Continue"
BTN_START_OVER = "Start over"
BTN_CLAIM = "I'll handle this"
