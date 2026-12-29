"""Checks that something is listening before the app needs it."""

from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request, urlopen

TIMEOUT_SECONDS = 5


def is_answering(url: str, api_key: str | None) -> bool:
    """Whether a web server answers at this address, even if the answer is an error."""
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    # The settings only allow http and https addresses, so this can't open a local file.
    request = Request(url, headers=headers)  # noqa: S310
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS):  # noqa: S310
            return True
    except HTTPError:
        return True
    except (OSError, HTTPException):
        return False
