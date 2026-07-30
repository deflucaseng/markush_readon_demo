# dossier.py
def render(spec, query_smiles, result, wild) -> str:
    lines = [
        f"# Read-On Screening Result",
        f"**Status:** {'CANDIDATE READ-ON' if result.hit else 'NO READ-ON FOUND'}",
        f"**Query compound:** `{query_smiles}`",
        f"**Patent:** {spec.patent_id}, claim {spec.claim_number}",
        f"**Spec verified by:** {spec.verified_by or '*** UNVERIFIED ***'}",
        "", "## Claim as construed", "> " + spec.claim_text.replace("\n", "\n> "), "",
    ]
    if result.hit:
        lines += ["## Satisfying substituent assignment", "",
                  "| Position | Claim language | Fragment in query compound |",
                  "|---|---|---|"]
        lines += [f"| {k} | {lbl} | `{frag}` |"
                  for k, (lbl, frag) in sorted(result.assignment.items())]
    else:
        lines += [f"## Basis for exclusion", "", result.reason]

    if result.unenforced_provisos:
        lines += ["", "## ⚠ Provisos NOT enforced by this checker", ""]
        lines += [f"- {p.description}" for p in result.unenforced_provisos]
        lines += ["", "These restrictions appear in the claim but were not "
                  "machine-checkable. They must be evaluated manually."]

    if wild.get("trials"):
        lines += ["", "## Commercial / development signal", "",
                  "| NCT | Sponsor | Status |", "|---|---|---|"]
        lines += [f"| {t['nct_id']} | {t['sponsor']} | {t['status']} |"
                  for t in wild["trials"]]

    lines += ["", "---", "",
              "**FLAGGED FOR ATTORNEY REVIEW. NO INFRINGEMENT CONCLUSION IS DRAWN.**",
              "", "This tool performs a scope-overlap screen only. It does not "
              "address claim construction disputes, prosecution history estoppel, "
              "doctrine of equivalents, validity, or whether any infringing act "
              "(35 U.S.C. §271) has occurred in a relevant jurisdiction."]
    return "\n".join(lines)