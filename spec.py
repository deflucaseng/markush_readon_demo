# spec.py
from typing import Literal, Optional
from pydantic import BaseModel, Field

class Option(BaseModel):
    """One allowed value for an R-group position."""
    type: Literal["hydrogen", "smiles", "smarts"]
    value: str = ""            # "smiles": exact fragment w/ [*:n]
                               # "smarts": generic class, full-coverage match
    label: str                 # verbatim claim language, e.g. "C1-C6 alkyl"

class Proviso(BaseModel):
    description: str                       # verbatim claim text, always shown
    kind: Literal["not_all_hydrogen", "not_both", "unmodeled"] = "unmodeled"
    labels: list[str] = Field(default_factory=list)

class MarkushSpec(BaseModel):
    patent_id: str
    claim_number: int
    claim_text: str                        # verbatim, for the dossier
    core_smiles: str                       # scaffold with [*:1], [*:2], ...
    r_groups: dict[str, list[Option]]      # {"R1": [...], "R2": [...]}
    provisos: list[Proviso] = Field(default_factory=list)
    closed: bool = True                    # "consisting of" vs "comprising"
    parse_notes: list[str] = Field(default_factory=list)
    verified_by: Optional[str] = None      # set by the human step