"""Patent-number shape validation — mirrors backend/src/lib/patentNumber.ts.

Kept as a second, independent check (defense in depth) rather than trusting
Node to have validated already: this service may get other callers besides
the Node backend eventually, and "never pass unvalidated" (todo.md Phase 0)
applies at every boundary a string crosses, not just the first one.
"""

from __future__ import annotations

import re

_SHAPE_RE = re.compile(r"^[A-Z]{2}\d{4,13}[A-Z]{0,2}\d{0,2}$")
_STRIP_RE = re.compile(r"[\s,./_-]")
MAX_LENGTH = 32


def normalize_patent_number(raw: str) -> str:
    return _STRIP_RE.sub("", raw.strip().upper())[:MAX_LENGTH]


def is_valid_patent_number_shape(normalized: str) -> bool:
    return bool(normalized) and len(normalized) <= MAX_LENGTH and bool(_SHAPE_RE.match(normalized))
