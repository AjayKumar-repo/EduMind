"""Live web search: find pages, read them, and pick the passages that answer the question.

The provider is chosen in .env (EDUMIND_SEARCH_PROVIDER). To add one, write a function that returns
SearchResults and register it in PROVIDERS; nothing else needs to change.
"""
import ipaddress
import logging
import math
import os
import re
import socket
import threading
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import quote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import lxml.html
import requests
import trafilatura
from langchain_text_splitters import RecursiveCharacterTextSplitter

from scripts import llm_config  # noqa: F401  (loads .env before the settings below are read)
from scripts.ingest import get_embedder

logger = logging.getLogger(__name__)

USER_AGENT = "EduMind/1.0 (local study assistant)"
HEADERS = {"User-Agent": USER_AGENT, "Accept-Language": "en"}
SEARCH_TIMEOUT = 12  # seconds for all search calls together
FETCH_TIMEOUT = 10  # seconds for reading all pages together
MAX_PAGE_BYTES = 3_000_000
MAX_PAGES = 6  # pages read per question
MAX_SOURCES = 4  # sources passed to the model
PASSAGES_PER_SOURCE = 2
PASSAGE_CHARS = 700


class SearchError(RuntimeError):
    """Raised when live search isn't possible; the message is safe to show to users."""


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str = ""
    published: Optional[str] = None  # ISO date
    text: str = ""  # already-complete text (e.g. an abstract), so the page needn't be fetched
    facts: str = ""  # key facts from a page's information box
    official_site: Optional[str] = None


@dataclass
class WebSource:
    id: int
    title: str
    publisher: str
    url: str
    published: Optional[str]
    date_kind: str  # "published" or "updated"
    retrieved: str
    official: bool
    support: str  # the part of the page that bears on the answer, shown to the reader
    passages: List[str] = field(default_factory=list)

    def public(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if k != "passages"}


def _get_json(url: str, **kwargs) -> dict:
    response = requests.get(url, headers={**HEADERS, **kwargs.pop("headers", {})}, timeout=SEARCH_TIMEOUT, **kwargs)
    response.raise_for_status()
    return response.json()


def _iso(value: Optional[str]) -> Optional[str]:
    """Normalise the date formats providers use to YYYY-MM-DD; unknown formats become None."""
    if not value:
        return None
    match = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", value)
    if match:
        return "-".join(match.groups())
    for fmt in ("%a, %d %b %Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y"):
        try:
            return datetime.strptime(" ".join(value.split()[: len(fmt.split())]), fmt).date().isoformat()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------- providers

def _tavily(query: str, kind: str) -> List[SearchResult]:
    response = requests.post(
        "https://api.tavily.com/search",
        headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY'].strip()}"},
        json={"query": query, "max_results": 8, "topic": "news" if kind == "news" else "general"},
        timeout=SEARCH_TIMEOUT,
    )
    response.raise_for_status()
    return [SearchResult(r["title"], r["url"], r.get("content", ""), _iso(r.get("published_date"))) for r in response.json()["results"]]


def _brave(query: str, kind: str) -> List[SearchResult]:
    data = _get_json(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": 8, **({"freshness": "pm"} if kind == "news" else {})},
        headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"].strip()},
    )
    results = data.get("web", {}).get("results", [])
    return [SearchResult(r["title"], r["url"], re.sub(r"<[^>]+>", "", r.get("description", "")), _iso(r.get("page_age"))) for r in results]


def _serpapi(query: str, kind: str) -> List[SearchResult]:
    data = _get_json("https://serpapi.com/search.json", params={"q": query, "num": 8, "api_key": os.environ["SERPAPI_API_KEY"].strip()})
    return [SearchResult(r["title"], r["link"], r.get("snippet", ""), _iso(r.get("date"))) for r in data.get("organic_results", [])]


def _wikipedia(query: str) -> List[SearchResult]:
    data = _get_json(
        "https://en.wikipedia.org/w/api.php",
        params={"action": "query", "list": "search", "srsearch": query, "srlimit": 4, "format": "json"},
    )
    return [
        SearchResult(
            r["title"],
            "https://en.wikipedia.org/wiki/" + quote(r["title"].replace(" ", "_"), safe="()_,:'"),
            re.sub(r"<[^>]+>", "", r["snippet"]),
            _iso(r["timestamp"]),
        )
        for r in data["query"]["search"]
    ]


_STOPWORDS = set("a an the of in on for to and or is are was were be what which who whom when where why how do does did tell me about latest "
                 "current currently recent recently new newest today now this that with from by at as it its".split())


def _keywords(query: str, limit: int) -> List[str]:
    words = [w for w in re.findall(r"[\w-]{3,}", query.lower()) if w not in _STOPWORDS and not re.fullmatch(r"20\d\d", w)]
    return list(dict.fromkeys(words))[:limit]


def _arxiv(query: str) -> List[SearchResult]:
    words = [w for w in _keywords(query, 6) if w not in {"paper", "papers", "research", "study", "studies", "arxiv", "published"}]
    if not words:
        return []
    now = date.today()
    since = f"{now - timedelta(days=365):%Y%m%d}"
    response = requests.get(
        "https://export.arxiv.org/api/query",
        # Relevant papers from the past year; sorting by date alone returns whatever was posted this morning.
        params={"search_query": " AND ".join(f"all:{w}" for w in words[:4]) + f" AND submittedDate:[{since}0000 TO {now:%Y%m%d}2359]",
                "sortBy": "relevance", "max_results": 6},
        headers=HEADERS,
        timeout=SEARCH_TIMEOUT,
    )
    response.raise_for_status()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    results = []
    for entry in ET.fromstring(response.content).findall("a:entry", ns):
        get = lambda tag: " ".join((entry.findtext(f"a:{tag}", "", ns) or "").split())  # noqa: E731
        results.append(SearchResult(get("title"), get("id").replace("http://", "https://"), get("summary")[:300], _iso(get("published")), text=get("summary")))
    return results


_gdelt_lock = threading.Lock()
_gdelt_last = 0.0


def _gdelt(query: str) -> List[SearchResult]:
    """GDELT's free news index. It allows one request every five seconds."""
    global _gdelt_last
    words = [w for w in _keywords(query, 5) if w != "news"]
    if not words:
        return []
    with _gdelt_lock:
        time.sleep(max(0.0, 5.2 - (time.time() - _gdelt_last)))
        _gdelt_last = time.time()
    data = _get_json(
        "https://api.gdeltproject.org/api/v2/doc/doc",
        params={"query": " ".join(words) + " sourcelang:english", "mode": "artlist", "format": "json", "maxrecords": 8, "sort": "hybridrel", "timespan": "1m"},
    )
    return [SearchResult(r["title"], r["url"], "", _iso(r.get("seendate"))) for r in data.get("articles", [])]


def _open(query: str, kind: str) -> List[SearchResult]:
    """Key-free search over open services: Wikipedia always, plus arXiv for research and GDELT for news."""
    engines: List[Callable[[str], List[SearchResult]]] = [_wikipedia]
    if kind == "research":
        engines.insert(0, _arxiv)
    elif kind == "news":
        engines.insert(0, _gdelt)
    pool = ThreadPoolExecutor(len(engines))
    futures = [pool.submit(engine, query) for engine in engines]
    wait(futures, timeout=SEARCH_TIMEOUT)
    pool.shutdown(wait=False, cancel_futures=True)
    results, errors = [], []
    for engine, future in zip(engines, futures):
        try:
            results += future.result(timeout=0)
        except Exception as e:
            errors.append(e)
            logger.warning(f"{engine.__name__[1:]} search failed: {type(e).__name__}")
    if not results and errors:
        raise errors[0]
    return results


@dataclass
class Provider:
    label: str
    search: Callable[[str, str], List[SearchResult]]
    key: Optional[str] = None  # the environment variable holding its API key


PROVIDERS: Dict[str, Provider] = {
    "tavily": Provider("Tavily", _tavily, "TAVILY_API_KEY"),
    "brave": Provider("Brave Search", _brave, "BRAVE_API_KEY"),
    "serpapi": Provider("SerpAPI", _serpapi, "SERPAPI_API_KEY"),
    "open": Provider("Wikipedia, arXiv and GDELT news", _open),
}


def _has_key(provider: Provider) -> bool:
    return not provider.key or bool(os.getenv(provider.key, "").strip())


def status() -> dict:
    """Which provider is in use, and a warning when search is off, misconfigured or limited."""
    choice = os.getenv("EDUMIND_SEARCH_PROVIDER", "auto").strip().lower() or "auto"
    if choice == "off":
        return {"available": False, "provider": None, "label": None, "warning": "Web search is turned off (EDUMIND_SEARCH_PROVIDER=off in .env)."}
    if choice == "auto":
        choice = next(name for name, p in PROVIDERS.items() if _has_key(p))
    provider = PROVIDERS.get(choice)
    if not provider:
        return {"available": False, "provider": None, "label": None,
                "warning": f"Web search isn't configured: unknown EDUMIND_SEARCH_PROVIDER '{choice}'. Use auto, {', '.join(PROVIDERS)} or off."}
    if not _has_key(provider):
        return {"available": False, "provider": choice, "label": provider.label,
                "warning": f"Web search isn't configured: {provider.label} needs {provider.key} in the .env file."}
    warning = ("Searching Wikipedia, arXiv and GDELT news. For the whole web, add a TAVILY_API_KEY to .env." if choice == "open" else None)
    return {"available": True, "provider": choice, "label": provider.label, "warning": warning}


# ---------------------------------------------------------------- reading pages

def _is_public(url: str) -> bool:
    """Refuse anything but ordinary public websites, so a search result can't point EduMind at this computer or network."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.port not in (None, 80, 443):
        return False
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, None)}
    except OSError:
        return False
    return bool(addresses) and all(ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses)


def _download(url: str, limit: int = MAX_PAGE_BYTES) -> Tuple[str, bytes]:
    """Return (final url, body), checking every redirect and stopping at the size limit."""
    for _ in range(5):
        if not _is_public(url):
            raise ValueError("not a public web address")
        with requests.get(url, headers=HEADERS, timeout=(4, 7), stream=True, allow_redirects=False) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            if not re.match(r"text/|application/(xhtml|xml)", response.headers.get("Content-Type", "text/html")):
                raise ValueError("not a text page")
            body, started = b"", time.time()
            for piece in response.iter_content(65536):
                body += piece
                if len(body) > limit or time.time() - started > FETCH_TIMEOUT:
                    break
            return url, body
    raise ValueError("too many redirects")


@lru_cache(maxsize=256)
def _robots(origin: str) -> RobotFileParser:
    parser = RobotFileParser()
    try:
        parser.parse(_download(f"{origin}/robots.txt", 500_000)[1].decode("utf-8", "replace").splitlines())
    except requests.HTTPError as e:
        # No robots.txt means no restrictions; a server error means we can't tell, so stay away.
        parser.allow_all = e.response.status_code < 500
        parser.disallow_all = not parser.allow_all
    except Exception:
        parser.disallow_all = True
    return parser


def _text(node) -> str:
    for junk in node.xpath(".//style|.//script|.//sup"):
        junk.drop_tree()
    return " ".join(" ".join(node.itertext()).split())


def _read_infobox(html: bytes, page: SearchResult) -> None:
    """Wikipedia's summary table holds the current office holder, latest release and so on, which article text often omits."""
    boxes = lxml.html.fromstring(html).xpath('//table[contains(@class,"infobox")]')
    if not boxes:
        return
    facts = []
    for row in boxes[0].xpath(".//tr"):
        for link in row.xpath('.//a[contains(@class,"external")]/@href'):
            if re.search(r"website", row.text_content(), re.I) and not page.official_site:
                page.official_site = link if link.startswith("http") else "https:" + link
        line = _text(row)
        if 3 < len(line) < 220:
            facts.append(line)
    page.facts = f"Key facts about {page.title}: " + "; ".join(facts)[:900]


_DATE_FIELDS = r"article:published_time|datePublished|citation_(?:online|publication)_date|dc\.date(?:\.issued)?|publish-?date|pubdate"


def _declared_date(html: bytes) -> Optional[str]:
    """The publication date a page states in its metadata. Dates guessed from page text are often wrong, so they aren't used."""
    head = html[:300_000].decode("utf-8", "replace")
    for pattern in (rf"""<meta[^>]+(?:property|name|itemprop)=["'](?:{_DATE_FIELDS})["'][^>]+content=["']([^"']+)""",
                    rf"""<meta[^>]+content=["']([^"']+)["'][^>]+(?:property|name|itemprop)=["'](?:{_DATE_FIELDS})["']""",
                    r'''"datePublished"\s*:\s*"([^"]+)"'''):
        match = re.search(pattern, head, re.IGNORECASE)
        if match and _iso(match[1]):
            return _iso(match[1])
    return None


def _read(page: SearchResult) -> SearchResult:
    if page.text:
        return page
    parts = urlparse(page.url)
    if not _robots(f"{parts.scheme}://{parts.netloc}").can_fetch(USER_AGENT, page.url):
        logger.info(f"robots.txt doesn't allow reading {parts.netloc}")
        return page
    page.url, html = _download(page.url)
    if urlparse(page.url).hostname == "en.wikipedia.org":
        _read_infobox(html, page)
    page.published = page.published or _declared_date(html)
    extracted = trafilatura.bare_extraction(html, url=page.url, with_metadata=True, include_comments=False, include_tables=True)
    if extracted:
        page.text = _tidy(extracted.text or "")
        page.title = page.title or extracted.title or parts.netloc
    return page


def _tidy(text: str) -> str:
    """Drop footnote marks, which would be mistaken for our own source numbers, and turn tables into plain lines."""
    text = re.sub(r"\[(?:\d{1,3}|[a-z]|note \d+|update|citation needed)\]", "", text)
    text = re.sub(r"^[|\s:-]+$", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\|\s*|\s*\|\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"(?:\s*\|\s*-?)+\s*", ": ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _read_all(pages: List[SearchResult]) -> List[SearchResult]:
    if not pages:
        return []
    pool = ThreadPoolExecutor(len(pages))
    futures = [pool.submit(_read, p) for p in pages]
    wait(futures, timeout=FETCH_TIMEOUT)
    pool.shutdown(wait=False, cancel_futures=True)
    for page, future in zip(pages, futures):
        if not future.done():
            logger.info(f"Gave up waiting for {urlparse(page.url).netloc}")
        elif future.exception():
            logger.info(f"Could not read {urlparse(page.url).netloc}: {future.exception()}")
    # Only keep pages whose content was really read; a title or search snippet alone isn't evidence.
    return [p for p, f in zip(pages, futures) if f.done() and not f.exception() and (p.text or p.facts)]


# ---------------------------------------------------------------- ranking

_PUBLISHERS = {
    "en.wikipedia.org": "Wikipedia", "arxiv.org": "arXiv", "pib.gov.in": "Press Information Bureau, Government of India",
    "tn.gov.in": "Government of Tamil Nadu", "india.gov.in": "Government of India", "who.int": "World Health Organization",
    "bbc.com": "BBC", "bbc.co.uk": "BBC", "reuters.com": "Reuters", "apnews.com": "AP News", "thehindu.com": "The Hindu",
    "indianexpress.com": "The Indian Express", "theguardian.com": "The Guardian", "nature.com": "Nature", "science.org": "Science",
}
_OFFICIAL = re.compile(r"(^|\.)(gov|mil|edu|int)(\.[a-z]{2})?$|\.(gob|gouv|nic|ac)\.[a-z]{2}$|^(docs|developer|developers|learn)\.")
_REPUTABLE = {"arxiv.org", "nature.com", "science.org", "ieee.org", "acm.org", "bbc.com", "bbc.co.uk", "reuters.com", "apnews.com", "thehindu.com",
              "indianexpress.com", "theguardian.com", "britannica.com", "python.org", "nasa.gov"}
_WEAK = {"reddit.com", "quora.com", "pinterest.com", "facebook.com", "x.com", "twitter.com", "medium.com", "youtube.com"}


def _domain(url: str) -> str:
    return re.sub(r"^(www\d?|m|amp)\.", "", (urlparse(url).hostname or "").lower())


def _in(domain: str, names) -> bool:
    return any(domain == n or domain.endswith("." + n) for n in names)


def authority(url: str) -> float:
    domain = _domain(url)
    if _OFFICIAL.search(domain):
        return 1.0
    if _in(domain, _REPUTABLE):
        return 0.85
    if domain.endswith("wikipedia.org"):
        return 0.7
    return 0.15 if _in(domain, _WEAK) else 0.45


def freshness(published: Optional[str], kind: str, today: date) -> float:
    """1 for something from today, halving every two weeks for news and every year otherwise."""
    try:
        age = max(0, (today - date.fromisoformat(published or "")).days)
    except ValueError:
        return 0.3
    return math.exp(-math.log(2) * age / (14 if kind == "news" else 365))


def _cosine(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) or 1.0)


def similarity(sentence: str, passages: List[str]) -> float:
    """How close in meaning a sentence is to the nearest of some passages (about 0 to 1)."""
    target, *others = get_embedder().embed_documents([sentence, *passages])
    return max((_cosine(target, o) for o in others), default=0.0)


_splitter = RecursiveCharacterTextSplitter(chunk_size=PASSAGE_CHARS, chunk_overlap=80)


def _candidates(text: str, words: List[str]) -> List[str]:
    """The passages that mention the most search words (or open the page), so only a few need embedding."""
    chunks = _splitter.split_text(text[:120_000])
    hits = [sum(w in c.lower() for w in words) for c in chunks]
    order = sorted(range(len(chunks)), key=lambda i: (-hits[i], i))
    return [chunks[i] for i in sorted({0, *order[:8]} if chunks else [])]


def _rank(pages: List[SearchResult], question: str, query: str, kind: str, today: date) -> List[WebSource]:
    embedder = get_embedder()
    target = embedder.embed_query(f"{question} {query}")

    words = _keywords(f"{question} {query}", 12)
    chunks = [(i, c) for i, p in enumerate(pages) for c in ([p.facts] if p.facts else []) + _candidates(p.text, words)]
    vectors = embedder.embed_documents([c for _, c in chunks])
    scored: Dict[int, List[Tuple[float, str]]] = {}
    for (i, chunk), v in zip(chunks, vectors):
        scored.setdefault(i, []).append((_cosine(v, target), chunk))

    ranked = []
    for i, parts in scored.items():
        page, parts = pages[i], sorted(parts, reverse=True)
        score = 0.6 * parts[0][0] + 0.2 * authority(page.url) + 0.2 * freshness(page.published, kind, today)
        best = [c for _, c in parts[:PASSAGES_PER_SOURCE]]
        if page.facts and page.facts not in best:
            best = [page.facts] + best[: PASSAGES_PER_SOURCE - 1] if kind != "research" else best
        if parts[0][0] > 0.2:  # unrelated pages are worse than no page
            ranked.append((score, page, best))
    ranked.sort(key=lambda r: r[0], reverse=True)
    top = ranked[:MAX_SOURCES]
    # Always include a relevant official page when there is one, first, so the model sees it as the main evidence.
    official = next((r for r in ranked if authority(r[1].url) == 1.0), None)
    if official:
        top = [official] + [r for r in top if r is not official][: MAX_SOURCES - 1]

    sources = []
    for _, page, best in top:
        domain = _domain(page.url)
        publisher = next((n for d, n in _PUBLISHERS.items() if _in(domain, [d])), domain)
        sources.append(WebSource(
            id=len(sources) + 1, title=page.title, publisher=publisher, url=page.url, published=page.published,
            date_kind="updated" if domain.endswith("wikipedia.org") else "published",
            retrieved=today.isoformat(), official=authority(page.url) == 1.0, support=best[0][:300], passages=best,
        ))
    return sources


def search(question: str, query: str, kind: str = "facts") -> List[WebSource]:
    """Search the web and return the best sources with the passages that bear on the question.

    kind is "facts", "news" or "research". Raises SearchError when nothing could be retrieved.
    """
    state = status()
    if not state["available"]:
        raise SearchError(state["warning"])
    try:
        results = PROVIDERS[state["provider"]].search(query, kind)
    except requests.HTTPError as e:
        code = e.response.status_code
        reason = "the API key was rejected" if code in (401, 403) else "the search limit was reached" if code in (402, 429, 432) else f"error {code}"
        raise SearchError(f"Web search failed ({state['label']}: {reason}).") from e
    except (requests.RequestException, KeyError, ValueError, ET.ParseError) as e:
        raise SearchError("Web search failed. Check the internet connection.") from e

    unique = list({r.url: r for r in results if r.url.startswith("http")}.values())[:MAX_PAGES]
    pages = _read_all(unique)
    # Wikipedia links to each subject's own website; reading it adds a first-hand source.
    known = {_domain(p.url) for p in pages}
    official = list({_domain(p.official_site): SearchResult(f"{p.title}: official website", p.official_site)
                     for p in pages[:2] if p.official_site and _domain(p.official_site) not in known}.values())
    pages += _read_all(official)
    sources = _rank(pages, question, query, kind, datetime.now(timezone.utc).astimezone().date()) if pages else []
    if not sources:
        raise SearchError("The web search found nothing relevant that could be read.")
    return sources
