from html.parser import HTMLParser
from urllib.parse import urlparse
import httpx
from ..providers import (
    build_pinned_request,
    resolve_and_validate_public_host,
    resolve_and_validate_public_host_async,
)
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
    if parsed.username is not None or parsed.password is not None:
        raise ExtractionError("URL must not include embedded credentials.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        resolve_and_validate_public_host(parsed.hostname, port)
    except ValueError as exc:
        raise ExtractionError(str(exc)) from exc
    return url


async def fetch_webpage_segments(raw_url: str, *, timeout: float = 12.0) -> tuple[str, list[ExtractedSegment]]:
    safe_url = raw_url.strip()
    parsed = urlparse(safe_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ExtractionError("URL must start with http:// or https://.")
    if parsed.username is not None or parsed.password is not None:
        raise ExtractionError("URL must not include embedded credentials.")
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        validated_ips = await resolve_and_validate_public_host_async(parsed.hostname, port)
    except ValueError as exc:
        raise ExtractionError(str(exc)) from exc

    pinned_url, pin_headers, extensions = build_pinned_request(safe_url, validated_ips)
    headers = {"User-Agent": "AetherAI-RAG/1.0", **pin_headers}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
            res = await client.get(pinned_url, headers=headers, extensions=extensions or None)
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
