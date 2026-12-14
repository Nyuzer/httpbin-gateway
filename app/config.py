from pydantic import HttpUrl, PositiveFloat
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Service configuration, overridable through environment variables."""

    upstream_url: HttpUrl = HttpUrl("http://httpbin")
    connect_timeout: PositiveFloat = 2.0
    # Max silence between two chunks, not a limit on the whole response.
    read_timeout: PositiveFloat = 10.0
