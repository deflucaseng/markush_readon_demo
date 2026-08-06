"""CXSMILES -> PNG sanity render (todo.md Phase 3: "for side-by-side human
verification in UI"). RDKit's MolFromSmiles/MolToSmiles already understand
the CXSMILES `|...|` extension block, so no separate CXSMILES parser is
needed here — this is the same RDKit already used everywhere else in this
service (resolve.py), just pointed at Draw instead of canonicalization.

Note: MG2's output on ordinary example compounds (not the genus formula
itself) tends to be a fully-specified molecule with an empty extension
block (`... ||`) — real R-group variable tables only show up on the
genus-defining formula. Both render the same way; this module doesn't care
which kind it got.
"""

from __future__ import annotations

from rdkit import Chem, RDLogger
from rdkit.Chem import Draw

RDLogger.DisableLog("rdApp.*")

RENDER_SIZE = (400, 400)


def render_cxsmiles_png(cxsmiles: str) -> bytes | None:
    """Returns PNG bytes, or None if the CXSMILES doesn't parse. Never
    raises — a bad render is a reportable "unavailable", not a crash."""
    try:
        mol = Chem.MolFromSmiles(cxsmiles)
        if mol is None:
            return None
        img = Draw.MolToImage(mol, size=RENDER_SIZE)
        import io

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        # Sanity-render is a nice-to-have for human verification, not
        # load-bearing — never let a Draw/rdkit internal error break the
        # caller (e.g. the /patents/{id}/formulas/{id}/render endpoint).
        return None
