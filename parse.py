# parse.py
import json, anthropic
from spec import MarkushSpec

SYSTEM = """You convert Markush patent claims into a machine-checkable spec.

Rules:
- The core scaffold is SMILES with numbered attachment points: [*:1], [*:2].
- Every R-group option is one of:
    "hydrogen"  -> value ""
    "smiles"    -> an EXACT fragment including its [*:n] attachment, e.g. "[*:1]Cl"
    "smarts"    -> a generic class matched with full-coverage semantics,
                   for claim language like "C1-C6 alkyl" or "halogen"
- Every option carries `label`: the verbatim claim wording for that option.
- PROVISOS: never drop one. If you cannot map a proviso to a supported `kind`,
  emit it with kind="unmodeled" and the verbatim text. Dropping a proviso makes
  a claim look BROADER than it is, which is the dangerous direction of error.
- `closed`: true for "consisting of", false for "comprising".
- If a definition is scattered or ambiguous, record it in parse_notes rather
  than guessing.

Do not attempt to decide infringement. You are only transcribing the claim."""

def parse_claim(claim_text: str, description_excerpts: str,
                patent_id: str, claim_number: int) -> MarkushSpec:
    client = anthropic.Anthropic()
    msg = client.messages.create(
        model="claude-sonnet-5",
        max_tokens=4000,
        system=SYSTEM,
        tools=[{
            "name": "emit_spec",
            "description": "Emit the structured Markush spec.",
            "input_schema": MarkushSpec.model_json_schema(),
        }],
        tool_choice={"type": "tool", "name": "emit_spec"},
        messages=[{"role": "user", "content":
            f"PATENT: {patent_id}\nCLAIM {claim_number}:\n{claim_text}\n\n"
            f"RELEVANT DESCRIPTION PASSAGES:\n{description_excerpts}"}],
    )
    payload = next(b.input for b in msg.content if b.type == "tool_use")
    payload["claim_text"] = claim_text
    return MarkushSpec.model_validate(payload)