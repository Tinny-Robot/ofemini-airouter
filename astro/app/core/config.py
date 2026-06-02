from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Optional
from typing import Literal

class Settings(BaseSettings):
    # --- Provider selection (defaults to free/open providers) ---
    ASTRO_DIRECTIONS_PROVIDER: Literal["osrm", "google"] = "osrm"
    ASTRO_GEOCODING_PROVIDER: Literal["nominatim", "google", "none"] = "nominatim"
    ASTRO_LLM_PROVIDER: Literal["openai", "gemini", "none"] = "openai"

    # --- Free/open provider config ---
    OSRM_BASE_URL: str = "https://router.project-osrm.org"
    NOMINATIM_BASE_URL: str = "https://nominatim.openstreetmap.org"
    NOMINATIM_USER_AGENT: str = "astro/1.0 (contact: dev@example.com)"

    # --- OpenAI (GPT) ---
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4.1-mini"

    # --- Google (legacy/optional) ---
    GOOGLE_DIRECTIONS_API_KEY: str = ""
    GOOGLE_GEOCODING_API_KEY: str = ""
    GOOGLE_WEATHER_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    ASTRO_ENV: str = "development"
    ASTRO_MAX_ROUTES: int = 3
    ASTRO_DEPARTURE_WINDOWS: int = 4
    ASTRO_DEPARTURE_INTERVAL_H: int = 6
    ASTRO_MAX_CHECKPOINTS: int = 15
    ASTRO_WEATHER_CACHE_TTL: int = 3600
    ASTRO_JOB_TTL_HOURS: int = 24
    ASTRO_HTTP_TIMEOUT_S: float = 10.0
    REDIS_URL: Optional[str] = None
    LOG_LEVEL: str = "INFO"
    ASTRO_DEPARTURE_WINDOW_HOURS_BACK: int = 12
    ASTRO_DEPARTURE_WINDOW_HOURS_FWD: int = 12

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
