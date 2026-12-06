import os


def _csv_values(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


class Settings:
    database_url = os.getenv("DATABASE_URL", "sqlite:///./lowestprice.db")
    cors_origins = _csv_values(
        os.getenv(
            "CORS_ORIGINS",
            "http://127.0.0.1:5500,http://localhost:5500,"
            "https://bhagyalakshmi9581.github.io",
        )
    )
    offer_max_age_hours = int(os.getenv("OFFER_MAX_AGE_HOURS", "168"))
    max_feed_file_bytes = int(os.getenv("MAX_FEED_FILE_BYTES", str(10 * 1024 * 1024)))


settings = Settings()
