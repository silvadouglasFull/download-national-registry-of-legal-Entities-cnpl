from pydantic import BaseModel, Field, HttpUrl


class HttpClientConfig(BaseModel):
    """Configuration parameters for HTTP session creation and retries."""

    user_agent: str = Field(
        default="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        min_length=1,
    )
    connect_timeout: float = Field(default=15.0, gt=0)
    read_timeout: float = Field(default=120.0, gt=0)
    max_retries: int = Field(default=5, ge=0)
    backoff_factor: float = Field(default=2.0, ge=0)
    status_forcelist: list[int] = Field(
        default_factory=lambda: [429, 500, 502, 503, 504]
    )


class DownloadRequest(BaseModel):
    """Validated input contract for a resumable file download operation."""

    url: HttpUrl
    destination: str = Field(..., min_length=1)
    attempts: int = Field(default=5, ge=1)
    chunk_size: int = Field(default=1024 * 1024, gt=0)
    retry_base_delay: float = Field(default=5.0, ge=0)
    resume_enabled: bool = Field(default=True)