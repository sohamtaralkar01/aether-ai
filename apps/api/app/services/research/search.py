from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
from urllib.parse import parse_qs, unquote, urlparse
import httpx
from ...config import settings


@dataclass(slots=True)
class SearchHit:
    title: str
    url: str
    snippet: str
    provider: str


class _DuckDuckGoHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.hits: list[SearchHit] = []
        self._in_title = False
        self._in_snippet = False
        self._cur_title: list[str] = []
        self._cur_snippet: list[str] = []
        self._cur_url: str = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k: (v or "") for k, v in attrs}
        cls = attr_map.get("class", "")
        if tag == "a" and "result__a" in cls:
            self._in_title = True
            self._cur_title = []
            self._cur_url = _normalize_ddg_url(attr_map.get("href", ""))
        elif tag in {"a", "div"} and "result__snippet" in cls:
            self._in_snippet = True
            self._cur_snippet = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._in_title:
            self._in_title = False
        elif tag in {"a", "div"} and self._in_snippet:
            self._in_snippet = False
            title = unescape("".join(self._cur_title)).strip()
            snippet = unescape("".join(self._cur_snippet)).strip()
            if title and self._cur_url and self._cur_url.startswith(("http://", "https://")):
                self.hits.append(SearchHit(title=title[:280], url=self._cur_url, snippet=snippet[:600], provider="duckduckgo"))
            self._cur_url = ""
            self._cur_title = []
            self._cur_snippet = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._cur_title.append(data)
        elif self._in_snippet:
            self._cur_snippet.append(data)


def _normalize_ddg_url(href: str) -> str:
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        target = qs.get("uddg", [""])[0]
        return unquote(target) if target else ""
    return href


async def _search_tavily(query: str, max_results: int) -> list[SearchHit]:
    async with httpx.AsyncClient(timeout=settings.research_search_timeout_seconds) as client:
        response = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": settings.tavily_api_key,
                "query": query,
                "max_results": max_results,
                "search_depth": "basic",
            },
        )
        response.raise_for_status()
        data = response.json()
    hits: list[SearchHit] = []
    for item in data.get("results", []):
        url = (item.get("url") or "").strip()
        title = (item.get("title") or url).strip()
        snippet = (item.get("content") or "").strip()
        if url.startswith(("http://", "https://")):
            hits.append(SearchHit(title=title[:280], url=url, snippet=snippet[:600], provider="tavily"))
    return hits


async def _search_duckduckgo(query: str, max_results: int) -> list[SearchHit]:
    headers = {"User-Agent": "AETHER-Research-Client/0.4 (+https://localhost)"}
    async with httpx.AsyncClient(timeout=settings.research_search_timeout_seconds, follow_redirects=False) as client:
        response = await client.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers=headers,
        )
        response.raise_for_status()
        html = response.text

    # Do not attempt to bypass anti-bot/CAPTCHA gates; report unavailable honestly.
    lower = html.lower()
    if "captcha" in lower or "anomaly-modal" in lower:
        raise RuntimeError("Web search provider presented an anti-bot challenge.")

    parser = _DuckDuckGoHTMLParser()
    parser.feed(html)
    return parser.hits[:max_results]


async def run_web_search(query: str, *, max_results: int = 4) -> tuple[list[SearchHit], bool, str | None]:
    if settings.tavily_api_key.strip():
        try:
            hits = await _search_tavily(query, max_results)
            return hits, True, "tavily"
        except (httpx.HTTPError, ValueError):
            return [], False, "tavily_unavailable"

    try:
        hits = await _search_duckduckgo(query, max_results)
        return hits, True, "duckduckgo"
    except (httpx.HTTPError, RuntimeError, ValueError):
        return [], False, "unavailable"
