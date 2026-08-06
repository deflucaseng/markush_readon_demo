"""OPSIN (systematic IUPAC name → structure) integration — todo.md Phase 4.

Preferred over any name-resolution API per the plan's own stated
reasoning: OPSIN is offline and deterministic, no network dependency, no
rate limit, no ambiguity from an LLM guessing at a name.

Shelled out via `java -jar`, not a Python binding — OPSIN is a Java CLI
tool (`vendor/opsin-cli.jar`, fetched by `vendor/fetch_opsin.sh`, not
committed — see that script and the root `.gitignore` for why) and this
keeps the same "subprocess, explicit contract" shape as `services/mg2`'s
approach to a foreign-language dependency, just far cheaper: no model to
load, JVM cold-start is a few hundred ms, not minutes.

## Real, verified output shape — not assumed from docs

`echo "<name>" | java -jar opsin-cli.jar` with no flags:
  - **Success**: stdout is exactly one line, the SMILES. stderr carries
    only OPSIN's interactive banner.
  - **Failure**: stdout is EMPTY. stderr carries the banner plus an
    "is unparsable due to..." message.
  - **Exit code is always 0 either way** — checked directly; cannot be
    used to distinguish success from failure. stdout emptiness is the
    only reliable signal, and that's what this module keys off.

Verified against three real cases: a genuine systematic name (this same
session's own test patent's title compound — resolved to the identical
structure MarkushGrapher-2 independently recognized from the image, a
nice cross-validation of both pipelines), a trivial name ("aspirin" —
correctly rejected, not systematic, that's PubChem's job), and outright
gibberish (also correctly rejected).
"""

from __future__ import annotations

import subprocess
from pathlib import Path

OPSIN_JAR = Path(__file__).parent / "vendor" / "opsin-cli.jar"
TIMEOUT_S = 20


def is_available() -> bool:
    return OPSIN_JAR.exists()


def resolve_name(name: str) -> str | None:
    """Returns SMILES, or None if OPSIN couldn't parse it (not
    systematic, or genuinely not a chemical name) or isn't installed."""
    if not is_available():
        return None
    try:
        proc = subprocess.run(
            ["java", "-jar", str(OPSIN_JAR)],
            input=name,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_S,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    smiles = proc.stdout.strip()
    return smiles or None
