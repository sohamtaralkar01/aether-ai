from html.parser import HTMLParser
import ipaddress
import socket
from urllib.parse import urlparse
import httpx
from .extractor import ExtractedSegment, ExtractionError, _clean_text


class _VisibleTextParser(HTMLParser):
    _SKIP_TAGS = {"script", "style", "noscript", "svg", "head"}

    def __init__(self) -> None:
        super().__init__()
        self._skip_depth = 0
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in self._SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in self._SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            stripped = data.strip()
            if stripped:
                self.parts.append(stripped)


def validate_public_url(raw_url: str) -> str:
    url = raw_url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ExtractionError("URL must start with http:// or https://.")
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".local"):
        raise ExtractionError("Private or localhost URLs are blocked for security.")
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise ExtractionError("Could not resolve host for the provided URL.") from exc
    for info in infos:
        ip_str = info[4][0]
        try:
            ip = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ExtractionError("Private network addresses are blocked for security.")
    return url


async def fetch_webpage_segments(raw_url: str, *, timeout: float = 12.0) -> tuple[str, list[ExtractedSegment]]:
    safe_url = validate_public_url(raw_url)
    headers = {"User-Agent": "AetherAI-RAG/1.0"}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            res = await client.get(safe_url, headers=headers)
            res.raise_for_status()
            html = res.text[:2_000_000]
    except httpx.HTTPError as exc:
        raise ExtractionError(f"Failed to fetch webpage: {type(exc).__name__}.") from exc

    parser = _VisibleTextParser()
    parser.feed(html)
    text = _clean_text("\n".join(parser.parts))
    if not text:
        raise ExtractionError("No readable text found at that URL.")
    title = urlparse(safe_url).netloc or "webpage"
    return title, [ExtractedSegment(text=text, page_number=None)]
