"""Chat assistant endpoints: the conversation fills a draft, the client submits it via /api/submit.

Sessions live in memory (the most recent MAX_SESSIONS) and in `runtime/chat/<id>.json`
(gitignored), so a server restart does not lose a conversation. Uploaded files are checked with
the same allow-list and size limit as the form, then dropped: the browser keeps the files and sends
them with the submission, where they are checked again. Nothing here logs what the client writes.
"""

import json
import re
import secrets
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from vericlaim.chat import extract, voice
from vericlaim.chat.flow import MAX_TEXT, ChatSession

SESSION_ID = re.compile(r"[0-9a-f]{32}")
MAX_SESSIONS = 200
MAX_FILE_BYTES = 10 * 1024 * 1024
Lang = Literal["fr", "en"]
EditableField = Literal[
    "policy_id",
    "incident_date",
    "description",
    "incident_type",
    "damaged_parts",
    "declared_amount",
    "photos",
    "quote",
]


class StartRequest(BaseModel):
    """POST /api/chat/start: a new session, or a resumed one with the form's current draft."""

    lang: Lang = "fr"
    session_id: str | None = None
    draft: dict[str, Any] | None = None


class SyncRequest(BaseModel):
    """POST /api/chat/sync: what the client typed in the form while the assistant is open."""

    session_id: str
    lang: Lang = "fr"
    draft: dict[str, Any]


class MessageRequest(BaseModel):
    """POST /api/chat/message."""

    session_id: str
    text: str = Field(max_length=MAX_TEXT)
    lang: Lang = "fr"
    dictated: bool = False  # the text came from the microphone and the client checked it before sending


class FieldRequest(BaseModel):
    """POST /api/chat/field: one field edited directly (validated like a chat answer)."""

    session_id: str
    field: EditableField
    value: Any = None
    lang: Lang = "fr"


# The client's names of the policies: labels by language and display numbers (api/i18n.py).
PolicyNames = tuple[dict[str, dict[str, str]], dict[str, int]]


class ChatStore:
    """Chat sessions of one server: memory first, runtime/chat/ as the backing copy."""

    def __init__(self, root: Path) -> None:
        self.dir = Path(root) / "chat"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.sessions: OrderedDict[str, ChatSession] = OrderedDict()
        self.lock = threading.Lock()

    def new(self, policies: list[str], names: PolicyNames | None = None) -> ChatSession:
        session = ChatSession(session_id=secrets.token_hex(16), policies=policies)
        session.policy_labels, session.policy_numbers = names or ({}, {})
        return session

    def get(self, session_id: str, policies: list[str], names: PolicyNames | None = None) -> ChatSession:
        """The session, from memory or disk; 404 for an unknown or malformed id."""
        if not SESSION_ID.fullmatch(session_id or ""):
            raise HTTPException(404, "Unknown chat session.")
        session = self.sessions.get(session_id)
        if session is None:
            path = self.dir / f"{session_id}.json"
            if not path.is_file():
                raise HTTPException(404, "Unknown chat session.")
            session = ChatSession.from_dict(json.loads(path.read_text(encoding="utf-8")))
        session.policies = policies
        session.policy_labels, session.policy_numbers = names or ({}, {})
        return session

    def save(self, session: ChatSession) -> None:
        with self.lock:
            self.sessions[session.session_id] = session
            self.sessions.move_to_end(session.session_id)
            while len(self.sessions) > MAX_SESSIONS:
                self.sessions.popitem(last=False)
            path = self.dir / f"{session.session_id}.json"
            path.write_text(json.dumps(session.to_dict(), ensure_ascii=False, indent=1), encoding="utf-8")

    def close(self, session: ChatSession) -> None:
        """After submission: the transcript now lives in the claim folder."""
        with self.lock:
            self.sessions.pop(session.session_id, None)
            (self.dir / f"{session.session_id}.json").unlink(missing_ok=True)


def transcript_record(session: ChatSession, submitted_at: str) -> dict[str, Any]:
    """What is saved as chat_transcript.json next to the submitted claim."""
    return {
        "channel": "assistant",
        "session_id": session.session_id,
        "lang": session.lang,
        "started_at": session.created_at,
        "submitted_at": submitted_at,
        "ai_assisted": session.ai_assisted,
        "ai_fields_not_edited": list(session.ai_fields),
        "damaged_parts": list(session.draft.get("damaged_parts") or []),
        "transcript": session.transcript,
    }


def register_chat(
    app: FastAPI,
    store: ChatStore,
    policies: Callable[[], list[str]],
    check_file: Callable[[UploadFile, bytes, str], str],
    policy_names: Callable[[], PolicyNames] = lambda: ({}, {}),
) -> None:
    """Add the /api/chat/* routes. `app.state.chat_extractor` is the optional AI helper and
    `app.state.transcriber` the speech-to-text function (tests swap both)."""
    app.state.chat_extractor = extract.extract_fields
    app.state.transcriber = voice.transcribe

    @app.post("/api/chat/start")
    def chat_start(req: StartRequest) -> dict[str, Any]:
        known, names = policies(), policy_names()
        session = store.get(req.session_id, known, names) if req.session_id else store.new(known, names)
        if req.draft:
            session.merge_draft(req.draft, req.lang)
        out = session.start(req.lang)
        store.save(session)
        return out

    @app.post("/api/chat/sync")
    def chat_sync(req: SyncRequest) -> dict[str, Any]:
        """The form and the chat edit one draft: the form's values are merged without a message,
        except the next question when the form just answered the open one."""
        session = store.get(req.session_id, policies(), policy_names())
        session.merge_draft(req.draft, req.lang, live=True)
        store.save(session)
        return session.response()

    @app.post("/api/chat/message")
    def chat_message(req: MessageRequest) -> dict[str, Any]:
        session = store.get(req.session_id, policies(), policy_names())
        out = session.handle_message(
            req.text, req.lang, extractor=app.state.chat_extractor, dictated=req.dictated
        )
        store.save(session)
        return out

    @app.post("/api/chat/field")
    def chat_field(req: FieldRequest) -> dict[str, Any]:
        session = store.get(req.session_id, policies(), policy_names())
        try:
            out = session.set_field(req.field, req.value, req.lang)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        store.save(session)
        return out

    @app.post("/api/chat/upload")
    async def chat_upload(
        session_id: Annotated[str, Form()],
        kind: Annotated[Literal["photo", "quote"], Form()],
        file: Annotated[UploadFile, File()],
        lang: Annotated[Lang, Form()] = "fr",
    ) -> dict[str, Any]:
        session = store.get(session_id, policies(), policy_names())
        data = await file.read(MAX_FILE_BYTES + 1)
        check_file(file, data, kind)  # same allow-list, magic bytes and size limit as the form
        name = Path(file.filename or kind).name[:120]
        out = session.add_file(kind, name, lang)
        store.save(session)
        return out

    @app.post("/api/chat/voice")
    async def chat_voice(
        session_id: Annotated[str, Form()],
        file: Annotated[UploadFile, File()],
        lang: Annotated[Lang, Form()] = "fr",
    ) -> dict[str, Any]:
        """Speech to text for the message box. The text goes back to the browser, which puts it in the
        input for the client to check: nothing is sent or added to the transcript here, and the
        recording is deleted as soon as it is transcribed."""
        store.get(session_id, policies(), policy_names())
        if not voice.available():
            raise HTTPException(503, "Voice input is not available on this server.")
        data = await file.read(voice.MAX_BYTES + 1)
        name = file.filename or ""
        if problem := voice.audio_type_error(name, data):
            raise HTTPException(415, problem)
        with tempfile.TemporaryDirectory(prefix="vericlaim-voice-") as tmp:
            path = Path(tmp) / f"message{Path(name).suffix.lower()}"
            path.write_bytes(data)
            try:
                out = app.state.transcriber(path, lang, use_cache=False)
            except voice.AudioRejected as exc:
                raise HTTPException(413, str(exc)) from exc
            except voice.VoiceUnavailable as exc:
                raise HTTPException(503, "Voice input is not available on this server.") from exc
        return {"text": out["text"], "language": out["language"], "duration_s": out["duration_s"]}
