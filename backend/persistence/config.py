from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class MongoSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mongodb_uri: SecretStr = Field(default=SecretStr("mongodb://localhost:27017"), alias="MONGODB_URI")
    mongodb_db: str = Field(default="deepvision", alias="MONGODB_DB", pattern=r"^[A-Za-z0-9_-]+$")
    server_selection_timeout_ms: int = 5000

    def uri(self) -> str:
        return self.mongodb_uri.get_secret_value()
