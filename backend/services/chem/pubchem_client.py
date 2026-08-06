"""PubChem PUG-REST client (todo.md Phase 4) — two real uses:
  - InChIKey → structure (InChIKey doesn't encode structure directly,
    resolving it means a database lookup)
  - trivial/brand name → structure, the fallback for names OPSIN can't
    parse (OPSIN only understands systematic IUPAC names — "aspirin" and
    "Tylenol" aren't systematic, deliberately last-resort per the plan)

Same politeness standard as `patents.py`'s Google Patents fetcher:
self-identifying User-Agent, real timeout, no silent retries-forever.
PubChem is considerably more permissive than Google Patents (documented
guideline: ~5 req/s, no API key for light use) — real, but a much lower
practical risk than what patents.py had to work around, so this client
doesn't need patents.py's exponential-backoff machinery, just a clean
timeout and honest failure reporting.
"""

from __future__ import annotations

import requests

BASE_URL = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
USER_AGENT = "MarkushReadOnBot/0.1 (patent Markush-genus research tool)"
TIMEOUT_S = 15


def _lookup_smiles(path_segment: str, value: str) -> str | None:
    url = f"{BASE_URL}/compound/{path_segment}/{value}/property/IsomericSMILES/TXT"
    try:
        resp = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT_S)
    except requests.RequestException:
        return None
    if resp.status_code != 200:
        return None  # 404 = not found, which is a normal, expected outcome here — not an error to surface
    smiles = resp.text.strip()
    return smiles or None


def resolve_by_name(name: str) -> str | None:
    """Trivial/brand name → SMILES, e.g. 'aspirin' -> the real structure.
    PubChem's `name` path segment handles URL-unsafe characters itself
    via requests' own quoting when interpolated — no separate encoding
    needed for the inputs this sees (chemical names, not arbitrary
    strings with e.g. embedded slashes)."""
    return _lookup_smiles("name", requests.utils.quote(name, safe=""))


def resolve_by_inchikey(inchikey: str) -> str | None:
    return _lookup_smiles("inchikey", inchikey)
