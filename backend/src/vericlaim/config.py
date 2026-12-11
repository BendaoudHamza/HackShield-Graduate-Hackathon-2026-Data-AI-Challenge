"""Runtime settings, read from the environment (prefix VERICLAIM_) or backend/.env."""

from __future__ import annotations

from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """All the settings of the backend. Each one can be changed with an environment variable named
    VERICLAIM_<NAME>, for example VERICLAIM_DATABASE_URL.
    """
    model_config = SettingsConfigDict(env_prefix="VERICLAIM_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://vericlaim:vericlaim@localhost:5432/vericlaim"
    repo_root: Path = _REPO_ROOT
    today: date | None = None  # fixes "today" for the future-date check in tests
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # sign-in for the insurer workspace (see auth.py)
    # Off for now: the workspace asks only for a role (sent as the X-Role header), with no password. Set
    # VERICLAIM_REQUIRE_LOGIN=true to ask for a username and password again (auth.py).
    require_login: bool = False
    demo_password: str = "vericlaim-demo"  # of the 3 demo accounts, set when they are first created
    session_hours: int = 8
    secure_cookies: bool = False  # true behind HTTPS
    # emails (see notify.py): without an SMTP host they are only written to the email_outbox table
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    mail_from: str = "VeriClaim <no-reply@vericlaim.local>"
    portal_url: str = "http://localhost:3000"
    # the letter to the customer (letter.py): who signs it, and where a customer who disagrees turns
    insurer_name: str = "VeriClaim Insurance (demo)"
    complaints_contact: str = "complaints@vericlaim.local"
    mediator: str = "La Médiation de l'Assurance, TSA 50110, 75441 Paris Cedex 09, www.mediation-assurance.org"
    max_file_bytes: int = 25 * 1024 * 1024
    check_photo_content: bool = True  # look for a car, damage, a plate in each photo (photo_content.py)

    # Step 2, image agent. The values are explained in backend/README.md ("Step 2: image agent").
    damage_model_path: Path = _REPO_ROOT / "models" / "damage_best.pt"
    panel_model_path: Path = _REPO_ROOT / "models" / "parts_segmentation.pt"
    panel_min_share: float = 0.5  # a damage box is "on" a panel when the panel covers at least this share of it
    damage_conf_possible: float = 0.25  # a box under this score is ignored
    damage_conf_confirmed: float = 0.5  # from this score a box counts as damage, below it as "possible damage"
    clear_confidence: float = 0.5  # how much a "no damage visible" record is trusted
    svg_confidence: float = 0.5  # how much a record read from an SVG drawing's text is trusted
    phash_reused_max: int = 5  # pHash distance (bits out of 64) up to which a photo counts as reused
    phash_similar_max: int = 10  # up to this distance it is only "similar" (a note for the reviewer)

    # Voice statement (audio agent): Qwen3-ASR through transformers (agents/audio_agent.py).
    transcribe_voice: bool = True  # transcribe the voice statement in the pipeline
    audio_model: str = "Qwen/Qwen3-ASR-0.6B-hf"
    audio_device: str | None = None  # "cuda" or "cpu"; by default the graphics card when there is one
    audio_max_seconds: float = 180  # longer statements are refused (the portal stops recording at 3 minutes)
    audio_max_new_tokens: int = 512  # about 3 minutes of speech
    read_statement: bool = True  # read the facts of the transcript with the document model (statement_reader.py)

    # Document reading (step 2) with NuExtract3, served by Ollama.
    ollama_url: str = "http://localhost:11434"
    document_model: str = "numind/nuextract3:q4_k_m"
    document_dpi: int = 110  # PDF pages are turned into images at this resolution
    document_max_pages: int = 6  # longer documents: only the first pages are read
    document_timeout_s: float = 300
    document_context: int = 16384  # tokens; one page image is about 1,200 tokens at 110 dpi
    document_keep_alive: str = "5m"  # how long Ollama keeps the model in the graphics card after a call
    extract_on_submit: bool = True  # read the documents of a claim right after it is sent from the portal
    analyse_on_submit: bool = True  # also run the image agent then; the decision follows when either one ran
    warm_up_model: bool = True  # load the model when the API starts, so the first customer does not wait
    # The damaged side in the customer's description, read by a small language model in Ollama (agents/side_reader).
    # "" switches it off: the regex reads it. On a laptop with little memory, qwen3.5:4b (4 GB) is the next best.
    side_model: str = "qwen3-vl:8b-instruct"
    side_timeout_s: float = 120
    side_keep_alive: str = "5m"

    # Policy RAG (spec 005): the condition check of the clauses found, by a local LLM served by Ollama. Off by
    # default: on a 6 GB card it has to swap with NuExtract3, and its answer can only send a claim to a person.
    check_conditions: bool = False
    llm_model: str = "qwen3.5:4b"
    llm_context: int = 8192
    llm_timeout_s: float = 120
    # Which readers search the clauses; empty: what policy_rag.yaml says (`retrieval`, `rerank`).
    rag_retrieval: Literal["keywords", "hybrid"] | None = None
    rag_rerank: bool | None = None
    rerank_device: str = "auto"  # auto: the graphics card when there is one

    # Langfuse traces of every step (extra `tracing`): off unless the two keys and the host are all set, so no claim
    # leaves the machine by default. One trace per claim (its id is made from the claim id).
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_host: str | None = None

    @property
    def dataset_dir(self) -> Path:
        """Folder of the synthetic dataset (policies.json and claims.json)."""
        return self.repo_root / "data" / "synthetic-dataset"

    @property
    def contract_path(self) -> Path:
        """The general conditions loaded as contract version 1."""
        return self.dataset_dir / "contracts" / "auto-policy-synthetic.md"

    @property
    def uploads_dir(self) -> Path:
        """Folder where the files sent from the customer portal are saved (data/uploads)."""
        return self.repo_root / "data" / "uploads"

    def effective_today(self) -> date:
        """Today's date. The tests fix it with VERICLAIM_TODAY, so 'a date in the future' always means the same
        thing.
        """
        return self.today or date.today()


@lru_cache
def get_settings() -> Settings:
    """Return the settings. They are read once, then the same object is reused (lru_cache)."""
    return Settings()
