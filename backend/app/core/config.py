"""Application settings (pydantic-settings).

All environment variables use the ORACULIS_ prefix; see .env.example.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="ORACULIS_", extra="ignore")

    # --- Core ---
    app_name: str = "ORACULIS"
    version: str = "0.1.0"
    environment: str = "development"
    secret_key: str = "dev-secret-change-me"

    # Auto-create tables on startup (dev convenience; use Alembic for real migrations)
    auto_create_tables: bool = True
    start_scheduler: bool = True

    # --- Database ---
    database_url: str = "sqlite+aiosqlite:///./data/oraculis.db"

    # --- Auth ---
    first_superuser_email: str = "admin@oraculis.app"
    first_superuser_password: str = "oraculis-admin"
    access_token_lifetime_minutes: int = 60 * 24

    # --- CORS ---
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://localhost:4173",
        "http://localhost:8080",
    ]

    # --- Feed poll intervals (seconds) ---
    feed_earthquake_interval: int = 60
    feed_weather_interval: int = 300
    feed_flight_interval: int = 900
    feed_cve_interval: int = 3600
    # OpenSky aggregate bbox: lamin,lomin,lamax,lomax (default: Europe)
    opensky_bbox: str = "35,-10,60,30"

    # --- Data management ---
    transient_event_ttl_minutes: int = 120
    retention_days: int = 30

    # --- Notifications + system health ---
    # System-health alert thresholds (percent). Set to 0 to disable a check.
    health_cpu_percent: int = 92
    health_memory_percent: int = 92
    health_disk_percent: int = 92
    health_check_interval: int = 120
    health_cooldown_minutes: int = 30

    # --- Public camera catalogs ---
    publiccams_enabled: bool = True
    publiccam_probe_interval: int = 300
    publiccam_probe_batch: int = 150
    # Keyed agency feeds (free keys) — sources stay disabled until set
    wsdot_access_code: str = ""
    tdx_client_id: str = ""
    tdx_client_secret: str = ""

    # --- MediaMTX ---
    # When set (e.g. http://localhost:9997), RTSP cameras are registered as
    # MediaMTX paths for restream/WebRTC/HLS (ADR-004/007). Empty = disabled.
    # World cams (public HLS) get on-demand pull paths too -> sub-second WebRTC.
    mediamtx_api_url: str = ""
    mediamtx_public_url: str = ""  # e.g. http://localhost:8889 — surfaced to the UI
    # HLS egress base (MediaMTX :8888). Defaults to mediamtx_public_url with
    # the WebRTC port swapped for 8888 when it points at 8889.
    mediamtx_hls_public_url: str = ""

    @property
    def opensky_bbox_tuple(self) -> tuple[float, float, float, float]:
        parts = [float(p) for p in self.opensky_bbox.split(",")]
        if len(parts) != 4:
            raise ValueError("ORACULIS_OPENSKY_BBOX must be 'lamin,lomin,lamax,lomax'")
        return parts[0], parts[1], parts[2], parts[3]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
