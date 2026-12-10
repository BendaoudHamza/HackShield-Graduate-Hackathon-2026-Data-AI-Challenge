"""Client-facing pages use plain language only: no technical or internal vocabulary, in FR or EN.

Scans every client-page string: the API's client texts (api/i18n.py and the document lists in
api/views.py), every sentence of the chat assistant (vericlaim/chat/texts.py, plus replies rendered
through the API) and the string literals and JSX text of the client pages of the web app. Read-only.
"""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest

from api import i18n, views
from vericlaim import APP_NAME
from vericlaim.chat import texts as chat_texts

REPO = Path(__file__).resolve().parents[1]
WEB_SRC = REPO / "web" / "src"
CLIENT_FILES = [
    WEB_SRC / "i18n.ts",
    WEB_SRC / "pages" / "ClientHome.tsx",
    WEB_SRC / "pages" / "ClientClaim.tsx",
    WEB_SRC / "pages" / "ChatAssistant.tsx",
    WEB_SRC / "pages" / "claimDraft.ts",
    WEB_SRC / "components" / "common.tsx",
    WEB_SRC / "components" / "Shell.tsx",
    WEB_SRC / "components" / "voice.tsx",
    WEB_SRC / "components" / "ChatBubble.tsx",
]
FORBIDDEN = {
    "evidence ID": r"\bev-",
    "clause code": r"\bC-\d{2}\b",
    "score": r"\bscores?\b",
    "probability": r"probabilit",
    "confidence": r"\bconfiden|\bconfiance",
    "agent": r"\bagents?\b",
    "model": r"\bmod(?:el|èle|ele)s?\b",
    "YOLO": r"yolo",
    "Qwen": r"qwen",
    "LLM": r"\bllms?\b",
    "arbiter": r"\barbit(?:er|re|rator|rage)",
    "pipeline": r"pipeline",
    "citation": r"citation",
    "JSON": r"\bjson\b",
    "fraud": r"fraud",
    "risk": r"\brisks?\b|\brisque",
    "suspicion": r"suspic|soup[cç]on",
    "human review": r"human review|revue humaine|examen humain|human-in-the-loop",
    "dataset name": r"vehide",
}
# "Tous risques" is the French name of comprehensive car cover (a contract label), not a risk score.
ALLOWED = {APP_NAME, "Tous risques"}


def _walk(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _walk(k)
            yield from _walk(v)
    elif isinstance(value, list | tuple | set | frozenset):
        for v in value:
            yield from _walk(v)


def _api_strings() -> list[str]:
    title_rows = [(fr, en) for _type, _pattern, fr, en in i18n.INCIDENT_TITLES]
    sources: list[object] = [
        i18n.TEXTS,
        i18n.INCIDENT_LABELS,
        i18n.DOCUMENTS_FR,
        list(i18n.CLAUSE_TITLES_FR.values()),  # keys are codes, never shown
        title_rows,
        i18n.INCIDENT_TYPE_TITLES,
        i18n.DAMAGE_WORDS,
        i18n.WITH_PHOTO,
        i18n.DEFAULT_TITLE,
        views.MISSING_TO_DOCUMENT,
        views.EXTRA_CHECK_DOCUMENTS,
        chat_texts.CHAT_TEXTS,
        chat_texts.FIELD_LABELS,
        chat_texts.TYPE_LABELS,
        chat_texts.PART_LABELS,
    ]
    return [s for src in sources for s in _walk(src)]


_COMMENT_BLOCK = re.compile(r"/\*.*?\*/", re.DOTALL)
_COMMENT_LINE = re.compile(r"(^|\s)//[^\n]*")
_STRING = re.compile(r"'(?:[^'\\\n]|\\.)*'|\"(?:[^\"\\\n]|\\.)*\"|`(?:[^`\\]|\\.)*`")
_JSX_TEXT = re.compile(r">\s*([^<>{}=;()]+?)\s*<")


def _web_strings(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8")
    code = _COMMENT_LINE.sub(r"\1", _COMMENT_BLOCK.sub("", source))
    code = "\n".join(line for line in code.splitlines() if not line.lstrip().startswith("import "))
    literals = [m.group(0)[1:-1] for m in _STRING.finditer(code)]
    return literals + [m.group(1) for m in _JSX_TEXT.finditer(code)]


def _violations(strings: list[str]) -> list[tuple[str, str]]:
    found = []
    for text in strings:
        cleaned = text
        for allowed in ALLOWED:
            cleaned = cleaned.replace(allowed, "")
        for name, pattern in FORBIDDEN.items():
            if re.search(pattern, cleaned, re.IGNORECASE):
                found.append((name, text))
    return found


def test_api_client_texts_use_plain_language() -> None:
    strings = _api_strings()
    assert len(strings) > 100
    assert _violations(strings) == []


@pytest.mark.parametrize("path", CLIENT_FILES, ids=lambda p: p.name)
def test_client_page_strings_use_plain_language(path: Path) -> None:
    strings = _web_strings(path)
    assert strings, f"no strings found in {path}"
    assert _violations(strings) == []


def test_the_scan_catches_forbidden_words() -> None:
    """The checker itself works (a scan that never fails proves nothing)."""
    bad = ["Fraud score 0.42", "Analyse du modèle YOLO", "voir ev-form-date", "clause C-05", "risque élevé"]
    assert {name for name, _ in _violations(bad)} >= {
        "fraud",
        "score",
        "model",
        "YOLO",
        "evidence ID",
        "risk",
    }
    assert _violations([f"{APP_NAME} prototype"]) == []


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_every_client_view_uses_plain_language(tmp_path: Path, lang: str) -> None:
    """The rendered client views (every demo claim) pass the same scan, in both languages."""
    from fastapi.testclient import TestClient

    from api.main import create_app

    client = TestClient(create_app(runtime_dir=tmp_path / "runtime", web_dist=None))
    for item in client.get("/api/claims").json():
        assert _violations(list(item["title"].values())) == [], item["claim_ref"]
        view = client.get(f"/api/claims/{item['claim_ref']}/client-view?lang={lang}").json()
        strings = [s for key, value in view.items() if key != "claim_id" for s in _walk(value)]
        assert _violations(strings) == [], item["claim_ref"]


def test_chat_texts_never_promise_payment_and_name_the_handler() -> None:
    """The assistant never says a claim will be paid or covered, and says a person checks the file."""
    promises = (
        r"sera (?:payé|couvert|remboursé|accepté|approuvé)|will be (?:paid|covered|approved|accepted)|garanti"
    )
    for lang, table in chat_texts.CHAT_TEXTS.items():
        for key, text in table.items():
            assert not re.search(promises, text, re.IGNORECASE), (lang, key)
    assert "gestionnaire vérifie toujours votre dossier" in chat_texts.CHAT_TEXTS["fr"]["ready"]
    assert "claims handler always checks your file" in chat_texts.CHAT_TEXTS["en"]["ready"]
    assert chat_texts.CHAT_TEXTS["fr"]["ai_label"] == "Réponse aidée par IA — vérifiez les informations"


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_chat_replies_through_the_api_use_plain_language(tmp_path: Path, lang: str) -> None:
    """A whole conversation, including re-asks and an edit, passes the same scan."""
    from fastapi.testclient import TestClient

    from api.main import create_app

    client = TestClient(create_app(runtime_dir=tmp_path / "runtime", web_dist=None))
    state = client.post("/api/chat/start", json={"lang": lang}).json()
    sid = state["session_id"]
    answers = [
        "???",
        "POL-SYN-AUTO-001",
        "demain",
        "hier",
        "ok",
        "Lateral impact while parking.",
        "peut-être",
    ]
    answers += [
        "Collision",
        "un peu partout",
        "door",
        "beaucoup",
        "0",
        "850",
        "texte",
        "no photo",
        "no quote",
    ]
    replies = [state["reply"], *state["quick_replies"]]
    for text in answers:
        state = client.post("/api/chat/message", json={"session_id": sid, "text": text, "lang": lang}).json()
        replies += [state["reply"], *state["quick_replies"]]
    state = client.post(
        "/api/chat/field", json={"session_id": sid, "field": "declared_amount", "value": "-3", "lang": lang}
    ).json()
    replies.append(state["reply"])
    assert state["slot"] == "confirm"
    assert _violations(replies) == []


def test_the_unknown_policy_strings_are_scanned_and_plain() -> None:
    """The 'I don't know my number / other policy' option and what follows it are in the scan."""
    api = _api_strings()
    web = [s for path in CLIENT_FILES for s in _web_strings(path)]
    new = [
        i18n.TEXTS["fr"]["policy_not_found_message"],
        i18n.TEXTS["en"]["policy_not_found_message"],
        *(
            chat_texts.CHAT_TEXTS[lang][k]
            for lang in ("fr", "en")
            for k in ("qr_policy_unknown", "policy_not_listed", "policy_dont_know")
        ),
    ]
    assert all(s in api for s in new)
    for text in (
        "Je ne connais pas mon numéro / autre contrat",
        "Dans la version réelle, votre contrat est rempli automatiquement depuis votre espace client.",
        "In the real version, your policy is filled in automatically from your customer account.",
    ):
        assert text in web
    assert _violations(new) == []
    assert not any("démo)" in s or "(demo data)" in s for s in web)  # no "(données de démo)" suffix
