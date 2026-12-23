"""Read the pinned desktop dependencies from a local cache or over HTTPS."""

import hashlib
from http.client import HTTPException
from pathlib import Path
import time
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


def https(url):
    if urlsplit(url).scheme != "https":
        raise URLError(f"Refusing a non-HTTPS source for {Path(url).name}")
    return url


class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, https(newurl))


def read_verified(url, digest, cache, mirrors=()):
    if cache is not None:
        data = (cache / Path(url).name).read_bytes()
    else:
        sources = (url, *mirrors)
        opener = build_opener(SecureRedirect)
        for attempt in range(3):
            try:
                with opener.open(https(sources[attempt % len(sources)]), timeout=120) as stream:
                    data = stream.read()
                break
            except (OSError, HTTPException):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {url}")
    return data
