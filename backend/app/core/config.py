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
    cyber_monitor_interval: int = 60
    # OpenSky aggregate bbox: lamin,lomin,lamax,lomax (default: Europe)
    opensky_bbox: str = "35,-10,60,30"

    # --- Data management ---
    transient_event_ttl_minutes: int = 120
    retention_days: int = 30

    # --- Notifications + system health (Phase 6) ---
    # System-health alert thresholds (percent). Set to 0 to disable a check.
    health_cpu_percent: int = 92
    health_memory_percent: int = 92
    health_disk_percent: int = 92
    health_check_interval: int = 120
    health_cooldown_minutes: int = 30

    # --- Backups + security (Phase 6) ---
    backup_interval: int = 86400
    backup_retention: int = 7
    backup_dir: str = "data/backups"
    # Enforce role checks on admin endpoints (requires authenticated users).
    rbac_enabled: bool = False
    # Optional Fernet key for evidence encryption at rest (#138); empty = off.
    evidence_encryption_key: str = ""

    # --- Public camera catalogs (Phase 7) ---
    publiccams_enabled: bool = True
    publiccam_probe_interval: int = 300
    publiccam_probe_batch: int = 150
    # Keyed agency feeds (free keys) — sources stay disabled until set
    tfl_app_key: str = ""
    wsdot_access_code: str = ""
    tdx_client_id: str = ""
    tdx_client_secret: str = ""

    # --- AI engine (Phase 3) ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_chat_model: str = "llama3.2:1b"
    ollama_embed_model: str = "nomic-embed-text"
    # Background AI job intervals (seconds)
    anomaly_interval: int = 3600
    correlation_interval: int = 21600
    reliability_interval: int = 600
    embed_backfill_interval: int = 60
    # Correlation window: events within this distance (km) and time delta (min)
    correlation_distance_km: float = 200.0
    correlation_time_minutes: int = 360

    # --- MediaMTX (Phase 2 completion) ---
    # When set (e.g. http://localhost:9997), RTSP cameras are registered as
    # MediaMTX paths for restream/WebRTC/HLS (ADR-004/007). Empty = disabled.
    mediamtx_api_url: str = ""
    mediamtx_public_url: str = ""  # e.g. http://localhost:8889 — surfaced to the UI

    # --- World camera catalog (Windy Webcams API) ---
    # Key from https://api.windy.com/ (Webcams API). Empty = catalog disabled.
    windy_api_key: str = ""
    # Catalog sweep cadence (seconds) and per-cycle HTTP request budget. The
    # API caps offset (~1000 rows/query) and nearby radius (<=250 km), so full
    # coverage converges across budgeted cycles over a lat/lon quadtree.
    windy_sync_interval: int = 86400
    windy_sync_budget: int = 1200
    windy_sync_enabled: bool = True
    # World camera image sources are stills refreshed upstream every few
    # minutes; the vision pipeline re-reads them at this cadence (seconds).
    worldcam_poll_seconds: int = 60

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
