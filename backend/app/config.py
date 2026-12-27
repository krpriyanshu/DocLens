"""Settings loaded from environment variables and backend/.env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _split(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class ModelRef(tuple):
    """A (provider, model) pair parsed from 'provider:model'."""

    __slots__ = ()

    def __new__(cls, spec: str) -> ModelRef:
        if ":" not in spec:
            raise ValueError(f"Model '{spec}' must be written as provider:model")
        provider, model = spec.split(":", 1)
        return super().__new__(cls, (provider.strip().lower(), model.strip()))

    @property
    def provider(self) -> str:
        return self[0]

    @property
    def model(self) -> str:
        return self[1]

    @property
    def key(self) -> str:
        return f"{self[0]}:{self[1]}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Providers (secrets: never logged, never sent to the frontend)
    # SecretStr prints as '**********' in reprs, logs and tracebacks.
    gemini_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    groq_base_url: str = "https://api.groq.com/openai/v1"

    # Models and quota
    answer_models: str = ""
    # The benchmark pins one answer model so A and B differ only in their evidence.
    eval_answer_models: str = "groq:openai/gpt-oss-120b"
    # Pause after each live benchmark answer: Groq free gpt-oss allows 8K tokens/minute and an
    # answer prompt is ~4K, so back-to-back calls get 429s whose retries spend daily quota.
    eval_call_interval_s: float = 30.0
    vision_models: str = ""
    daily_call_limits: str = ""
    default_daily_limit: int = 15
    quota_timezone: str = "America/Los_Angeles"
    llm_offline: bool = False
    llm_max_output_tokens: int = 4096
    llm_temperature: float = 0.0
    llm_timeout_s: float = 90.0
    llm_max_retries: int = 3
    llm_backoff_s: float = 2.0
    llm_max_rate_wait_s: float = 65.0  # wait out per-minute limits up to this long

    # Embeddings and retrieval
    embed_model: str = "BAAI/bge-small-en-v1.5"
    embed_query_prefix: str = "Represent this sentence for searching relevant passages: "
    embed_low_memory: bool = False  # one thread and no memory arena, for small servers
    static_vectors: bool = False  # read DATA_DIR/vectors.npz instead of Chroma (public demo)
    retrieve_k: int = 20
    final_k: int = 8
    rrf_k: int = 60

    # Agent
    agent_max_steps: int = 6  # LLM calls per question, plus two if the verifier asks for a retry
    agent_search_k: int = 4  # new blocks added per extra search
    # Evidence shown per call: Groq free allows 8K tokens/minute, so a prompt must stay well under it.
    agent_evidence_chars: int = 14000

    # Ingestion
    max_upload_mb: int = 40
    max_pages: int = 300
    min_text_chars_per_page: int = 30
    min_text_page_ratio: float = 0.2
    chunk_min_tokens: int = 250
    chunk_max_tokens: int = 400

    # Multimodal ingestion (pipeline B)
    vision_dpi: int = 150
    vision_max_calls_per_run: int = 20  # live vision calls per ingestion / describe run
    vision_regions_per_call: int = 3  # crops per call; Groq's Qwen accepts at most 3 images
    chart_max_colors: int = 2000
    chart_max_text_coverage: float = 0.35
    chart_max_image_coverage: float = 0.5

    # Public deployment
    public_mode: bool = False
    public_live_questions_per_day: int = 30
    public_live_questions_per_ip: int = 10
    client_ip_header: str = ""  # header the host's proxy puts the visitor's address in
    public_uploads: bool = False
    allowed_origins: str = "http://localhost:5173"

    data_dir: Path = Path("./data")

    # ---- derived values ----
    @property
    def data_path(self) -> Path:
        path = self.data_dir if self.data_dir.is_absolute() else BACKEND_DIR / self.data_dir
        return path.resolve()

    @property
    def pdf_dir(self) -> Path:
        return self.data_path / "pdfs"

    @property
    def chroma_dir(self) -> Path:
        return self.data_path / "chroma"

    @property
    def crop_dir(self) -> Path:
        return self.data_path / "crops"

    @property
    def model_dir(self) -> Path:
        return self.data_path / "models"

    @property
    def cache_dir(self) -> Path:
        return self.data_path / "llm_cache"

    @property
    def db_path(self) -> Path:
        return self.data_path / "doclens.db"

    @property
    def pricing_path(self) -> Path:
        return Path(__file__).resolve().parent / "llm" / "pricing.yaml"

    @property
    def answer_model_list(self) -> list[ModelRef]:
        return [ModelRef(s) for s in _split(self.answer_models)]

    @property
    def vision_model_list(self) -> list[ModelRef]:
        return [ModelRef(s) for s in _split(self.vision_models)]

    @property
    def daily_limits(self) -> dict[str, int]:
        limits: dict[str, int] = {}
        for item in _split(self.daily_call_limits):
            spec, _, limit = item.rpartition("=")
            limits[ModelRef(spec).key] = int(limit)
        return limits

    def limit_for(self, ref: ModelRef) -> int:
        return self.daily_limits.get(ref.key, self.default_daily_limit)

    @property
    def origins(self) -> list[str]:
        return _split(self.allowed_origins)

    def ensure_dirs(self) -> None:
        for path in (self.data_path, self.pdf_dir, self.chroma_dir, self.cache_dir, self.crop_dir):
            path.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
