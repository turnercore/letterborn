"""Real paper: Dropscan for letters in, Pingen for letters out. Nothing here knows about the rest of the pen pal."""

import http.client
import urllib.request


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):  # urllib would carry the token along to wherever the redirect points
        return None


_open = urllib.request.build_opener(_NoRedirects).open


def call(url, method="GET", data=None, headers={}, timeout=120):
    """The response body. Raises urllib.error.HTTPError for anything but a 2xx, another OSError if nothing came back."""
    try:
        with _open(urllib.request.Request(url, data, headers, method=method), timeout=timeout) as response:
            return response.read()
    except http.client.HTTPException as e:  # a reply that broke off
        raise OSError(f"{type(e).__name__} from {urllib.request.Request(url).host}") from e
