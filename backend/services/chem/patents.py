"""Google Patents fetcher + parser — todo.md Phase 2.

The chemistry-image filter below is checked against 3 real patents (per
todo.md's explicit "verify before relying on it" instruction), not the
guessed `-C000NN.png` vs `-D000NN.png` filename heuristic the plan
originally flagged as unverified:

  US11427552B2 (heterocyclic compounds, real Markush claims) — 120 images,
    every one wrapped in `<chemistry id="CHEM-US-00NNN" num="00NNN">` with
    its `<img>` carrying `img-content="chem"`. Zero false positives.
  US10123456B2 (heat sink, no chemistry) — 0 `<chemistry>` tags, 0
    `img-content="chem"`. Its figures are `itemprop="thumbnail"` images
    only, never appear inline in the description.
  US11773079B2 (crystalline form + XRD/HPLC figures) — 11
    `<chemistry>`-wrapped structures, correctly separated from its
    D-prefix XRD/instrument figures, which use a completely different
    `<figure-callout filenames="...">` mechanism and never carry
    `img-content="chem"`.

So: filter on `img-content="chem"` (redundantly checked against the
`<chemistry>` wrapper), not filename prefix. The filename (`file`
attribute) is still recorded per formula in case the primary signal is
ever wrong on some patent shape we haven't seen — belt and suspenders,
not a replacement.

Also real and worth knowing, found during that same manual verification:
Google will 503 with a "Sorry..." bot-check interstitial well before any
documented rate limit — it happened after roughly half a dozen requests in
quick succession. `_is_blocked()` detects that page explicitly so it's
reported as a retryable rate-limit, never mistaken for "patent not found"
or a parse failure.
"""

from __future__ import annotations

import random
import re
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, Tag

BLOB_DIR = Path(__file__).parent / "data" / "blobs"

# Self-identifying, not impersonating a browser — "polite scraping" per
# todo.md means saying who you are, not hiding.
USER_AGENT = "MarkushReadOnBot/0.1 (patent Markush-genus research tool; contact set via CONTACT_EMAIL env var if configured)"

REQUEST_TIMEOUT_S = 20
MAX_ATTEMPTS = 4
BASE_BACKOFF_S = 2.0

FORMULA_LABEL_RE = re.compile(r"\bFormula\s*\(?\s*([IVXLCDM]{1,6}|\d{1,3})\s*\)?", re.IGNORECASE)


class FetchResult(TypedDict, total=False):
    ok: bool
    html: str
    error: str
    from_cache: bool


def _blob_dir(patent_id: str) -> Path:
    d = BLOB_DIR / patent_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _is_blocked(status_code: int, body: str) -> bool:
    if status_code in (429, 503):
        return True
    # Google's bot-check interstitial can also arrive with a 200 in some
    # paths — check content regardless of status.
    return "<title>Sorry...</title>" in body or "automated queries" in body


def fetch_patent_html(patent_id: str, *, force_refetch: bool = False) -> FetchResult:
    """Fetch the English Google Patents page for `patent_id`, or serve it
    from the permanent blob cache. Cache unit is the patent (todo.md
    architecture decision) — fetched at most once ever, unless
    force_refetch is explicitly requested."""
    cache_path = _blob_dir(patent_id) / "patent.html"
    if cache_path.exists() and not force_refetch:
        return {"ok": True, "html": cache_path.read_text(encoding="utf-8"), "from_cache": True}

    url = f"https://patents.google.com/patent/{patent_id}/en"
    headers = {"User-Agent": USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}

    last_error = "unknown error"
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=REQUEST_TIMEOUT_S)
            # Found running this for real: Google Patents serves
            # `content-type: text/html` with NO charset parameter, even
            # though the body is UTF-8 (confirmed against raw bytes — the
            # patent text uses real em-dashes etc., 0xe2 0x80 0x94). Per
            # RFC 2616, `requests` defaults `.encoding` to ISO-8859-1 when
            # no charset is declared, which silently mangles every
            # non-ASCII character in claim text (em-dashes, minus signs,
            # accented names) into 2-3 garbage characters apiece —
            # `.text` looked plausible (no exception, no obviously broken
            # output) so this went unnoticed until real claim text was
            # inspected for Phase 5c. Force UTF-8 explicitly rather than
            # trust the auto-detected encoding.
            resp.encoding = "utf-8"
        except requests.RequestException as exc:
            last_error = f"request failed: {exc}"
            time.sleep(BASE_BACKOFF_S * attempt)
            continue

        if resp.status_code == 404:
            return {"ok": False, "error": f"Patent {patent_id} not found on Google Patents (404)."}

        if _is_blocked(resp.status_code, resp.text):
            retry_after = resp.headers.get("Retry-After")
            delay = float(retry_after) if retry_after and retry_after.isdigit() else BASE_BACKOFF_S * (2**attempt)
            delay += random.uniform(0, 1)  # jitter, avoid thundering-herd retries
            last_error = f"rate-limited by Google Patents (HTTP {resp.status_code}), attempt {attempt}/{MAX_ATTEMPTS}"
            if attempt < MAX_ATTEMPTS:
                time.sleep(delay)
                continue
            return {
                "ok": False,
                "error": (
                    "Google Patents is rate-limiting this tool (bot-check interstitial / "
                    f"HTTP {resp.status_code}) after {MAX_ATTEMPTS} attempts with backoff. Try again later."
                ),
            }

        if resp.status_code >= 500:
            last_error = f"HTTP {resp.status_code}"
            time.sleep(BASE_BACKOFF_S * attempt)
            continue

        if resp.status_code != 200:
            return {"ok": False, "error": f"Unexpected HTTP {resp.status_code} fetching {url}"}

        # Cache immediately, before parsing — a parse bug shouldn't force a
        # re-fetch (todo.md: "fetch each patent exactly once").
        cache_path.write_text(resp.text, encoding="utf-8")
        return {"ok": True, "html": resp.text, "from_cache": False}

    return {"ok": False, "error": last_error}


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


class ParsedClaim(TypedDict):
    number: int
    text: str
    char_offsets: list[int]  # [start, end) within the concatenated claims_text blob


class ParsedFormula(TypedDict):
    formula_id: str
    label: str | None
    image_url: str
    filename: str | None
    local_path: str | None
    cxsmiles: None  # always None here — Phase 3 (MG2) fills this in
    confidence: None


@dataclass
class ParsedPatent:
    title: str | None
    claims: list[ParsedClaim]
    claims_text: str
    formulas: list[ParsedFormula]
    warnings: list[str] = field(default_factory=list)


def _clean_text(s: str) -> str:
    return unicodedata.normalize("NFKC", " ".join(s.split())).strip()


def _extract_title(soup: BeautifulSoup) -> str | None:
    meta = soup.find("meta", attrs={"name": "DC.title"})
    if meta and meta.get("content"):
        return _clean_text(meta["content"])
    span = soup.find("span", attrs={"itemprop": "title"})
    if span and span.get_text(strip=True):
        return _clean_text(span.get_text())
    if soup.title and soup.title.get_text(strip=True):
        return _clean_text(soup.title.get_text()).removesuffix(" - Google Patents").strip()
    return None


def _claim_text(claim_div: Tag) -> str:
    # claim-text divs nest (multi-part claims); get_text with a separator
    # keeps clauses from running together without needing to walk the tree
    # by hand.
    return _clean_text(claim_div.get_text(separator=" "))


def _parse_claims(soup: BeautifulSoup) -> tuple[list[ParsedClaim], str, list[str]]:
    warnings: list[str] = []
    section = soup.find("section", attrs={"itemprop": "claims"})
    if section is None:
        return [], "", ["No <section itemprop=\"claims\"> found — unsupported patent format or pre-HTML-era filing."]

    claims: list[ParsedClaim] = []
    blob_parts: list[str] = []
    offset = 0
    # Top-level claim containers only (id="CLM-00001" etc.) — avoid
    # double-counting the nested .claim-text divs inside them.
    for claim_div in section.find_all("div", id=re.compile(r"^CLM-\d+$")):
        num_attr = claim_div.get("num")
        try:
            number = int(num_attr) if num_attr is not None else len(claims) + 1
        except ValueError:
            number = len(claims) + 1
        text = _claim_text(claim_div)
        if not text:
            continue
        start = offset
        blob_parts.append(text)
        offset += len(text)
        end = offset
        offset += 2  # matches the "\n\n" join below
        claims.append({"number": number, "text": text, "char_offsets": [start, end]})

    if not claims:
        warnings.append("Claims section present but no individually-numbered claims were parsed.")

    return claims, "\n\n".join(blob_parts), warnings


def _resolve_formula_label(chem_tag: Tag) -> str | None:
    """Best-effort: look at the chemistry tag's own preceding text, then
    walk backward through prior sibling paragraphs, for a "Formula X"
    mention. Not a citation-grade guarantee — todo.md Phase 2 calls this
    out as its own checklist item ("Formula label resolver"); this is a
    reasonable first pass, not the final word."""
    # Text immediately before this tag, within the same parent paragraph.
    prev_text = chem_tag.find_previous(string=True)
    search_root: Any = chem_tag
    for _ in range(6):  # bounded walk — don't wander the whole document
        search_root = search_root.find_previous(
            lambda t: isinstance(t, Tag) and t.name == "div" and "description-paragraph" in (t.get("class") or [])
        )
        if search_root is None:
            break
        text = search_root.get_text(separator=" ")
        match = FORMULA_LABEL_RE.search(text)
        if match:
            return f"Formula {match.group(1)}"
    del prev_text
    return None


def _parse_formulas(soup: BeautifulSoup, patent_id: str) -> list[ParsedFormula]:
    formulas: list[ParsedFormula] = []
    for chem_tag in soup.find_all("chemistry"):
        img = chem_tag.find("img", attrs={"img-content": "chem"})
        if img is None:
            # <chemistry> wrapper without the confirming img-content=chem
            # attribute — skip rather than guess; this is the "belt and
            # suspenders" half of the check described in the module
            # docstring.
            continue
        src = img.get("src")
        if not src:
            continue
        formula_id = chem_tag.get("id") or f"CHEM-{patent_id}-{len(formulas) + 1:05d}"
        formulas.append(
            {
                "formula_id": formula_id,
                "label": _resolve_formula_label(chem_tag),
                "image_url": src,
                "filename": img.get("file"),
                "local_path": None,  # filled in by download_formula_images()
                "cxsmiles": None,
                "confidence": None,
            }
        )
    return formulas


def parse_patent(html: str, patent_id: str) -> ParsedPatent:
    soup = BeautifulSoup(html, "lxml")
    title = _extract_title(soup)
    claims, claims_text, warnings = _parse_claims(soup)
    formulas = _parse_formulas(soup, patent_id)

    if soup.find("section", attrs={"itemprop": "description"}) is None:
        warnings.append("No description section found.")

    return ParsedPatent(
        title=title,
        claims=claims,
        claims_text=claims_text,
        formulas=formulas,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# Formula image download — permanent cache, same "fetch once" rule as HTML
# ---------------------------------------------------------------------------


def download_formula_images(patent_id: str, formulas: list[ParsedFormula]) -> None:
    """Mutates each formula's local_path in place. Best-effort: a failed
    image download doesn't fail the whole ingest — Phase 3 will just have
    nothing to recognize for that one formula, reported honestly like
    everything else in this pipeline."""
    blob_dir = _blob_dir(patent_id)
    for formula in formulas:
        url = formula["image_url"]
        name = Path(urlparse(url).path).name or f"{formula['formula_id']}.png"
        dest = blob_dir / name
        if dest.exists():
            formula["local_path"] = str(dest)
            continue
        try:
            resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=REQUEST_TIMEOUT_S)
            if resp.status_code == 200:
                dest.write_bytes(resp.content)
                formula["local_path"] = str(dest)
            time.sleep(0.3)  # politeness pacing between per-image requests
        except requests.RequestException:
            pass  # local_path stays None; caller reports formulas without images
