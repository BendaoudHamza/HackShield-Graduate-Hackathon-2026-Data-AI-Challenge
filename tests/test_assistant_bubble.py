"""The client assistant is a floating chat bubble on the client pages (read-only checks of web/src).

The repo has no browser test runner, so these tests read the sources: where the launcher appears,
that the panel is a labelled non-modal dialog closed by Esc, that the old form/assistant switch and
the side card are gone, and that the form makes room for the launcher. The open / close / keep-state
behaviour was checked in a browser (Playwright, desktop and phone widths).
"""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "web" / "src"
BUBBLE = (SRC / "components" / "ChatBubble.tsx").read_text(encoding="utf-8")
HOME = (SRC / "pages" / "ClientHome.tsx").read_text(encoding="utf-8")
CLAIM = (SRC / "pages" / "ClientClaim.tsx").read_text(encoding="utf-8")
I18N = (SRC / "i18n.ts").read_text(encoding="utf-8")
STYLES = (SRC / "styles.scss").read_text(encoding="utf-8")


def test_form_is_the_only_main_path() -> None:
    assert "ContentSwitcher" not in HOME and "DraftCard" not in HOME
    assert "DraftCard" not in (SRC / "pages" / "ChatAssistant.tsx").read_text(encoding="utf-8")


def test_launcher_only_on_client_pages() -> None:
    assert "<ChatLauncher" in HOME and "<ChatLauncher" in CLAIM
    for page in ("HandlerQueue", "HandlerClaim", "AuditClaim", "Evaluation", "HowItWorks"):
        assert "ChatLauncher" not in (SRC / "pages" / f"{page}.tsx").read_text(encoding="utf-8"), page
    assert "ChatLauncher" not in (SRC / "App.tsx").read_text(encoding="utf-8")


def test_launcher_and_panel_labels() -> None:
    assert 'launcherLabel: "Déclarer avec l\'assistant"' in I18N
    assert "launcherLabel: 'File with the assistant'" in I18N
    assert 'launcherTip: "Besoin d\'aide ? Déclarez en discutant."' in I18N
    assert "chatTitle: 'Assistant de déclaration'" in I18N
    assert "showSummary: 'Voir ma déclaration'" in I18N
    assert "vericlaim-mark-white.png" in BUBBLE  # the white V mark on the AXA-blue button
    assert re.search(r"aria-label=\{label\}", BUBBLE)


def test_panel_is_a_labelled_non_modal_dialog_closed_by_escape() -> None:
    assert 'role="dialog"' in BUBBLE and 'aria-modal="false"' in BUBBLE
    assert 'aria-labelledby="assistant-title"' in BUBBLE and 'id="assistant-title"' in BUBBLE
    assert "e.key === 'Escape'" in BUBBLE
    assert "launcherRef.current?.focus()" in HOME  # focus back to the launcher on close
    assert "#chat-input" in BUBBLE  # focus into the panel on open


def test_review_minimises_and_opens_the_summary_step_without_sending() -> None:
    review = HOME[HOME.index("const review = () => {") :]
    review = review[: review.index("};")]
    assert "setPanel('minimised')" in review and "setStep(t.steps.length - 1)" in review
    assert "submit" not in review


def test_form_leaves_room_for_the_launcher_and_full_screen_on_small_screens() -> None:
    assert 'className="vc-client-page"' in HOME
    assert re.search(r"\.vc-client-page \{\s*padding-bottom: 6rem;", STYLES)
    assert "@media (max-width: 44.99rem)" in STYLES  # below 720 px: full-screen sheet
    assert ".vc-filled" in STYLES and "1.5s" in STYLES  # field filled by the assistant, highlighted


def test_long_answer_lists_are_one_picker_with_a_confirm_button() -> None:
    chat = (SRC / "pages" / "ChatAssistant.tsx").read_text(encoding="utf-8")
    assert "MAX_REPLY_BUTTONS = 4" in chat  # Oui/Non, the 4 incident types, "Pas de photo" stay buttons
    assert "replies.length > MAX_REPLY_BUTTONS" in chat and "<ComboBox<string>" in chat
    assert "allowCustomValue" in chat  # a typed number is sent as typed and checked by the chat
    assert "initial={slot === 'policy_id' ? policyName(defaultPolicy) : null}" in chat
    assert "defaultPolicy: form.policyId || DEMO.policyId" in HOME  # the form's policy, else the demo one
    for text in (
        "pickPolicy: 'Votre contrat'",
        "pickPolicy: 'Your policy'",
        "pickPolicyPlaceholder: 'Choisir ou taper un numéro…'",
        "confirm: 'Confirmer'",
    ):
        assert text in I18N, text
