import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from config import HttpClientConfig


def create_session(config: HttpClientConfig) -> requests.Session:
    """Create and configure a requests Session with retry policy."""
    session = requests.Session()
    session.headers.update({"User-Agent": config.user_agent})
    retry_policy = Retry(
        total=config.max_retries,
        backoff_factor=config.backoff_factor,
        status_forcelist=config.status_forcelist,
        allowed_methods=frozenset({"GET", "HEAD"}),
    )
    adapter = HTTPAdapter(max_retries=retry_policy)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session