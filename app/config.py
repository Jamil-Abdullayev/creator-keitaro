from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    keitaro_url: str = "https://keitaro-for-tests.etolegko.com"
    keitaro_api_key: str = ""
    keitaro_timeout: float = 15.0

    # Every created campaign is attached to these Keitaro entities (resolved by name).
    keitaro_group_name: str = "FORTESTS"
    keitaro_traffic_source_name: str = "FORTESTS"
    keitaro_domain_name: str | None = None  # None -> first active domain

    geo_redirect_url: str = "https://google.com"
    offers_cache_ttl: float = 60.0

    database_url: str = "sqlite+aiosqlite:///./keitaro_wrapper.db"

    @field_validator("keitaro_url")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("keitaro_domain_name")
    @classmethod
    def _blank_is_none(cls, value: str | None) -> str | None:
        return value or None

    @property
    def keitaro_api_url(self) -> str:
        return f"{self.keitaro_url}/admin_api/v1"

    def campaign_admin_url(self, campaign_id: int) -> str:
        return f"{self.keitaro_url}/admin/#!/campaign.editor/{campaign_id}"
