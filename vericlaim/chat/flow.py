"""Slot-filling conversation of the chat assistant: one question at a time, deterministic.

The session holds the same draft as the web form (policy, date, description, type, amount, photo
and quote names) plus the damaged parts, shown to the handler only. The description is the
client's own words, stored verbatim; it is never reworded. An optional `extractor` (the AI
extraction of `extract.py`) may fill empty fields from a long description: every value it returns
has already gone through the parsers' validators, is flagged in `ai_fields` and shown to the client
for checking. The session never submits anything and never decides anything.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from vericlaim.chat import parse
from vericlaim.chat.texts import CHAT_TEXTS, FIELD_LABELS, PART_LABELS, TYPE_LABELS

SLOTS = (
    "policy_id",
    "incident_date",
    "description",
    "incident_type",
    "damaged_parts",
    "declared_amount",
    "photos",
    "quote",
)
REQUIRED = ("policy_id", "incident_date", "description", "incident_type", "declared_amount")
OPTIONAL = ("damaged_parts", "photos", "quote")
AI_FIELDS = ("incident_date", "incident_type", "damaged_parts", "declared_amount")
MAX_TEXT = 1000  # one chat message
MAX_DESCRIPTION = 2000  # same limit as the form
MIN_DESCRIPTION = 5
MIN_EXTRACT = 40  # the AI helper is only worth calling on a long message
MAX_PHOTOS = 5  # 6 files in total, one of them the repair quote (same as the form)
PART_REPLIES = ("front", "rear", "door", "bumper", "glass")

Extractor = Callable[[str, date], dict[str, Any] | None]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def empty_draft() -> dict[str, Any]:
    return {
        "policy_id": None,
        "incident_date": None,
        "description": None,
        "incident_type": None,
        "damaged_parts": [],
        "declared_amount": None,
        "photos": [],
        "quote": None,
    }


def display(field_name: str, value: Any, lang: str, policy_labels: dict[str, str] | None = None) -> str:
    """A draft value as the client reads it (dates day first, amounts in euros, labels)."""
    none = CHAT_TEXTS[lang]["none"]
    if value in (None, "", []):
        return none
    if field_name == "incident_date":
        return date.fromisoformat(value).strftime("%d/%m/%Y")
    if field_name == "declared_amount":
        text = f"{value:,.2f}".removesuffix(".00")
        return text.replace(",", " ").replace(".", ",") + " €" if lang == "fr" else f"{text} EUR"
    if field_name == "incident_type":
        return TYPE_LABELS[lang].get(value, value)
    if field_name == "damaged_parts":
        return ", ".join(PART_LABELS[lang][tag] for tag in value)
    if field_name == "photos":
        return ", ".join(value)
    if field_name == "policy_id" and value == parse.UNKNOWN_POLICY:
        return CHAT_TEXTS[lang]["qr_policy_unknown"]
    if field_name == "policy_id" and policy_labels and value in policy_labels:
        return policy_labels[value]  # "Tous risques · Contrat auto n° 1"
    return str(value)


@dataclass
class ChatSession:
    """One conversation: the draft, the transcript and what is still to ask."""

    session_id: str
    policies: list[str]
    lang: str = "fr"
    # The client's names of the known policies, set by the API on every turn (api/i18n.py): labels by
    # language ("Tous risques · Contrat auto n° 1") and display numbers. The draft keeps the reference.
    policy_labels: dict[str, dict[str, str]] = field(default_factory=dict)
    policy_numbers: dict[str, int] = field(default_factory=dict)
    draft: dict[str, Any] = field(default_factory=empty_draft)
    answered: list[str] = field(default_factory=list)  # optional questions answered or skipped
    ai_fields: list[str] = field(default_factory=list)  # filled by the AI helper, not yet edited
    pending_type: str | None = None  # incident type suggested from the client's words, to confirm
    transcript: list[dict[str, Any]] = field(default_factory=list)
    created_at: str = field(default_factory=_now)

    # state -----------------------------------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChatSession":
        known = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in data.items() if k in known})

    @property
    def t(self) -> dict[str, str]:
        return CHAT_TEXTS[self.lang]

    def _done(self, slot: str) -> bool:
        if slot in REQUIRED:
            return self.draft[slot] is not None
        if slot == "photos":
            return slot in self.answered or len(self.draft["photos"]) >= MAX_PHOTOS
        return slot in self.answered or bool(self.draft[slot])

    def current_slot(self) -> str:
        return next((s for s in SLOTS if not self._done(s)), "confirm")

    def missing_fields(self) -> list[str]:
        return [s for s in REQUIRED if self.draft[s] is None]

    @property
    def ai_assisted(self) -> bool:
        return any(m.get("ai_used") for m in self.transcript)

    # questions -------------------------------------------------------------------------------
    def _question(self, slot: str) -> str:
        t = self.t
        if slot == "incident_type" and self.pending_type:
            return t["suggest_type"].format(type=TYPE_LABELS[self.lang][self.pending_type])
        if slot == "photos":
            return t["ask_photos"].format(max=MAX_PHOTOS)
        if slot == "confirm":
            return t["ready"]
        return t[f"ask_{slot}"]

    def quick_replies(self) -> list[str]:
        t, slot = self.t, self.current_slot()
        if slot == "policy_id":
            labels = self.policy_labels.get(self.lang, {})
            return [*(labels.get(p, p) for p in self.policies), t["qr_policy_unknown"]]
        if slot == "incident_date":
            return [t["qr_today"], t["qr_yesterday"]]
        if slot == "incident_type":
            if self.pending_type:
                return [t["qr_yes"], t["qr_no"]]
            suggested = parse.incident_type_candidates(self.draft["description"] or "")
            order = [*suggested, *(k for k in parse.INCIDENT_TYPES if k not in suggested)]
            return [TYPE_LABELS[self.lang][k] for k in order]
        if slot == "damaged_parts":
            return [*(PART_LABELS[self.lang][p] for p in PART_REPLIES), t["qr_dont_know"]]
        if slot == "photos":
            return [t["qr_photos_done"] if self.draft["photos"] else t["qr_no_photo"]]
        if slot == "quote":
            return [t["qr_no_quote"]]
        return []

    # transcript ------------------------------------------------------------------------------
    def _log(
        self, role: str, text: str, kind: str = "message", ai_used: bool = False, dictated: bool = False
    ) -> None:
        entry: dict[str, Any] = {"role": role, "kind": kind, "text": text, "at": _now()}
        if role == "assistant":
            entry["ai_used"] = ai_used
        if dictated:
            entry["dictated"] = True
        self.transcript.append(entry)

    def _reply(self, parts: list[str], ai_used: bool = False, error: str | None = None) -> dict[str, Any]:
        text = "\n".join(p for p in parts if p)
        self._log("assistant", text, ai_used=ai_used)
        return self.response(error=error)

    def response(self, error: str | None = None) -> dict[str, Any]:
        """What the API returns after every turn."""
        last = next((m for m in reversed(self.transcript) if m["role"] == "assistant"), None)
        slot = self.current_slot()
        return {
            "session_id": self.session_id,
            "lang": self.lang,
            "reply": last["text"] if last else "",
            "ai_used": bool(last and last.get("ai_used")),
            "quick_replies": self.quick_replies(),
            "draft": dict(self.draft),
            "missing_fields": self.missing_fields(),
            "ai_fields": list(self.ai_fields),
            "slot": slot,
            "ready": slot == "confirm" and not self.missing_fields(),
            "error": error,
            "transcript": list(self.transcript),
        }

    # turns -----------------------------------------------------------------------------------
    def start(self, lang: str) -> dict[str, Any]:
        """Greeting and first question (or the next open question when resuming)."""
        self.lang = lang
        if not self.transcript:
            return self._reply([self.t["welcome"], self._question(self.current_slot())])
        return self.response()

    def _set(self, name: str, value: Any) -> None:
        self.draft[name] = value
        if name in self.ai_fields:
            self.ai_fields.remove(name)
        if name in OPTIONAL and name not in self.answered:
            self.answered.append(name)

    def _apply(self, slot: str, text: str, today: date) -> str | None:
        """Parse an answer to `slot` and record it; the error key if it could not be read."""
        if slot == "policy_id":
            r = parse.parse_policy_id(text, self.policies, self.policy_numbers)
        elif slot == "incident_date":
            r = parse.parse_date(text, today)
            r = parse.Parsed(r.value.isoformat()) if r.ok else r
        elif slot == "description":
            if len(text) < MIN_DESCRIPTION:
                return "description_short"
            if len(text) > MAX_DESCRIPTION:
                return "description_long"
            r = parse.Parsed(text)  # verbatim: the client's own words go to the claim unchanged
        elif slot == "incident_type":
            r = parse.parse_incident_type(text)
        elif slot == "damaged_parts":
            r = parse.parse_parts(text)
            if not r.ok and parse.is_skip(text):
                r = parse.Parsed([])
        elif slot == "declared_amount":
            r = parse.parse_amount(text)
        else:
            raise ValueError(f"not a text field: {slot}")
        if r.ok:
            self._set(slot, r.value)
        return r.error

    def handle_message(
        self,
        text: str,
        lang: str,
        extractor: Extractor | None = None,
        today: date | None = None,
        dictated: bool = False,
    ) -> dict[str, Any]:
        """One client message: answer the open question, then ask the next one.

        `dictated` marks a message the client dictated (speech-to-text, then checked and sent by the
        client): it is parsed exactly like typed text and only flagged in the transcript.
        """
        self.lang = lang
        today = today or date.today()
        text = text.strip()[:MAX_TEXT]
        slot = self.current_slot()
        if not text:
            return self._reply([self.t["empty"].format(question=self._question(slot))])
        self._log("client", text, dictated=dictated)
        t = self.t
        parts: list[str] = []
        ai_used = False

        if slot == "incident_type" and self.pending_type:
            yes_no = parse.parse_yes_no(text)
            suggested, self.pending_type = self.pending_type, None
            if yes_no.ok:
                if yes_no.value:
                    self._set("incident_type", suggested)
            elif self._apply(slot, text, today) is not None:  # a type typed directly is fine too
                self.pending_type = suggested
                return self._reply([t["yes_no"]], error="yes_no")
        elif slot in ("photos", "quote"):
            if not parse.is_skip(text):
                return self._reply([t["use_photo_button" if slot == "photos" else "use_quote_button"]])
            self._set(slot, self.draft[slot])  # skipped: marked as answered
        elif slot == "confirm":
            return self._reply([t["confirm_hint"]])
        else:
            error = self._apply(slot, text, today)
            if error:
                return self._reply([t[error]], error=error)
            if slot == "policy_id" and self.draft["policy_id"] not in self.policies:
                # Not in the list, or not known: the claim can still be sent; a person checks the policy.
                unknown = self.draft["policy_id"] == parse.UNKNOWN_POLICY
                parts.append(t["policy_dont_know" if unknown else "policy_not_listed"])
            if slot == "description":
                ai_used = self._extract(text, extractor, today, parts)
                if self.draft["incident_type"] is None:
                    found = parse.incident_type_candidates(text)
                    self.pending_type = found[0] if len(found) == 1 else None

        parts.append(self._question(self.current_slot()))
        return self._reply(parts, ai_used=ai_used)

    def _extract(self, text: str, extractor: Extractor | None, today: date, parts: list[str]) -> bool:
        """Optional AI help on a long description: fill empty fields only, say which ones."""
        if extractor is None or len(text) < MIN_EXTRACT:
            return False
        found = extractor(text, today) or {}
        items = []
        for name in AI_FIELDS:
            value = found.get(name)
            if value in (None, []) or self._done(name):
                continue
            self._set(name, value)
            self.ai_fields.append(name)
            shown = display(name, value, self.lang, self.policy_labels.get(self.lang))
            items.append(f"{FIELD_LABELS[self.lang][name].lower()} {shown}")
        if not items:
            return False
        parts.append(self.t["ai_found"].format(items="; ".join(items)))
        return True

    def set_field(self, name: str, value: Any, lang: str, today: date | None = None) -> dict[str, Any]:
        """One field edited directly (POST /api/chat/field): same validators as the chat answers."""
        self.lang = lang
        today = today or date.today()
        if name in ("photos", "quote"):
            if value not in (None, "", []):
                raise ValueError("files are added through the upload endpoint")
            self.draft[name] = [] if name == "photos" else None
            if name in self.answered:
                self.answered.remove(name)
            self._log("client", self.t["removed"].format(field=FIELD_LABELS[lang][name]), kind="edit")
            return self._reply([self._question(self.current_slot())])
        if name == "damaged_parts" and isinstance(value, list):
            self._set(name, parse.check_parts(value))
            error = None
        else:
            text = "" if value is None else str(value).strip()
            if name in ("damaged_parts", "incident_type") and text in (
                parse.PART_TAGS + parse.INCIDENT_TYPES
            ):
                text = text.replace("_", " ")
            if name == "declared_amount":
                try:
                    number = float(text)
                except ValueError:
                    error = self._apply(name, text, today)
                else:
                    checked = parse.check_amount(number)
                    error = checked.error
                    if checked.ok:
                        self._set(name, checked.value)
            else:
                error = self._apply(name, text, today) if name in SLOTS else "unknown_field"
        if error:
            message = self.t.get(error, self.t["confirm_hint"])
            return self._reply([message], error=error)
        if name == "incident_type":
            self.pending_type = None
        shown = display(name, self.draft[name], lang, self.policy_labels.get(lang))
        self._log("client", self.t["edited"].format(field=FIELD_LABELS[lang][name], value=shown), kind="edit")
        return self._reply([self.t["noted"], self._question(self.current_slot())])

    def add_file(self, kind: str, name: str, lang: str) -> dict[str, Any]:
        """A photo or the repair quote, already checked by the API (type, size, content)."""
        self.lang = lang
        t = self.t
        if kind == "photo":
            if len(self.draft["photos"]) >= MAX_PHOTOS:
                return self._reply([t["max_photos"].format(max=MAX_PHOTOS)], error="max_photos")
            self.draft["photos"] = [*self.draft["photos"], name]
            self._log("client", t["uploaded"].format(name=name), kind="upload")
            n = len(self.draft["photos"])
            if n >= MAX_PHOTOS:
                return self._reply(
                    [t["max_photos"].format(max=MAX_PHOTOS), self._question(self.current_slot())]
                )
            if self.current_slot() == "photos":
                return self._reply([t["photo_added"].format(n=n, max=MAX_PHOTOS)])
            return self._reply(
                [t["photo_added"].format(n=n, max=MAX_PHOTOS), self._question(self.current_slot())]
            )
        self._set("quote", name)
        self._log("client", t["uploaded"].format(name=name), kind="upload")
        return self._reply([t["quote_added"].format(name=name), self._question(self.current_slot())])

    def merge_draft(
        self, draft: dict[str, Any], lang: str, today: date | None = None, live: bool = False
    ) -> None:
        """Take over what the client already typed in the form (valid values only, silently).

        `live`: the client is typing in the form while the assistant is open (POST /api/chat/sync).
        Nothing is said, except the next question when the form just answered the open one.
        """
        self.lang = lang
        today = today or date.today()
        before = self.current_slot()
        merged = False
        for name in ("policy_id", "incident_date", "description", "incident_type", "declared_amount"):
            value = draft.get(name)
            if value in (None, "") or value == self.draft[name]:
                continue
            text = str(value).strip().replace("_", " ") if name == "incident_type" else str(value).strip()
            if name == "declared_amount":
                checked = parse.check_amount(float(value)) if isinstance(value, int | float) else None
                if checked and checked.ok:
                    self._set(name, checked.value)
                    merged = True
                continue
            if self._apply(name, text, today) is None:
                merged = True
            elif name == "policy_id" and (typed := parse.check_policy_text(text)):
                self._set(name, typed)  # a number typed in the form that is not in the list
                merged = True
        photos = [str(p) for p in draft.get("photos") or []][:MAX_PHOTOS]
        if photos != self.draft["photos"]:
            self.draft["photos"] = photos
            merged = True
        quote = draft.get("quote") or None
        if quote != self.draft["quote"]:
            self.draft["quote"] = quote
            merged = True
        if live:
            if merged and self.transcript and self.current_slot() != before:
                self._log("assistant", self.t["noted_form"] + "\n" + self._question(self.current_slot()))
            return
        if merged and self.transcript:
            self._log("assistant", self.t["resumed"] + "\n" + self._question(self.current_slot()))
        elif merged:
            self._log(
                "assistant",
                "\n".join([self.t["welcome"], self.t["resumed"], self._question(self.current_slot())]),
            )
