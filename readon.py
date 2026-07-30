# readon.py
from dataclasses import dataclass, field
from rdkit import Chem
from rdkit.Chem import rdRGroupDecomposition as rgd
from chem import strip_maps

def _is_hydrogen_frag(frag) -> bool:
    """True if the fragment is just the attachment point (+H)."""
    return not any(a.GetAtomicNum() > 1 for a in frag.GetAtoms())

def fragment_satisfies(frag, option) -> bool:
    if option.type == "hydrogen":
        return _is_hydrogen_frag(frag)

    if option.type == "smiles":
        want = Chem.MolFromSmiles(option.value)
        if want is None:
            return False
        return Chem.MolToSmiles(strip_maps(frag)) == Chem.MolToSmiles(strip_maps(want))

    if option.type == "smarts":
        patt = Chem.MolFromSmarts(option.value)
        if patt is None:
            return False
        # FULL-COVERAGE match: the pattern must account for every atom in the
        # fragment. Plain HasSubstructMatch would let ethyl satisfy "methyl",
        # which silently broadens every claim you check.
        n = frag.GetNumAtoms()
        return any(len(set(m)) == n for m in frag.GetSubstructMatches(patt))

    return False

@dataclass
class ReadOnResult:
    hit: bool
    reason: str = ""
    assignment: dict = field(default_factory=dict)   # {"R1": ("chloro", "[*:1]Cl")}
    unenforced_provisos: list = field(default_factory=list)

def check_readon(mol, spec) -> ReadOnResult:
    core = Chem.MolFromSmiles(spec.core_smiles)
    if core is None:
        return ReadOnResult(False, "core SMILES failed to parse")

    params = rgd.RGroupDecompositionParameters()
    params.onlyMatchAtRGroups = True          # substituents only where claimed
    params.removeAllHydrogenRGroups = False   # keep H so we can test it

    decomp = rgd.RGroupDecomposition(core, params)
    if decomp.Add(mol) < 0:
        return ReadOnResult(False, "core scaffold not present in query compound")
    decomp.Process()

    unenforced = [p for p in spec.provisos if p.kind == "unmodeled"]

    # Symmetric cores can yield several valid decompositions. Any one that
    # satisfies every position is a hit.
    for row in decomp.GetRGroupsAsRows():
        assignment, ok = {}, True
        for label, options in spec.r_groups.items():
            frag = row.get(label)
            if frag is None:
                ok = False
                break
            match = next((o for o in options if fragment_satisfies(frag, o)), None)
            if match is None:
                ok = False
                break
            assignment[label] = (match.label, Chem.MolToSmiles(frag))
        if not ok:
            continue
        if not _provisos_pass(assignment, spec, row):
            continue
        return ReadOnResult(True, "reads on claim", assignment, unenforced)

    return ReadOnResult(False, "no substituent assignment satisfies all positions",
                        unenforced_provisos=unenforced)

def _provisos_pass(assignment, spec, row) -> bool:
    for p in spec.provisos:
        if p.kind == "not_all_hydrogen":
            if all(_is_hydrogen_frag(row[l]) for l in p.labels if l in row):
                return False
        elif p.kind == "not_both":
            # both listed positions carrying a non-hydrogen substituent
            if all(not _is_hydrogen_frag(row[l]) for l in p.labels if l in row):
                return False
        # kind == "unmodeled": not enforced, surfaced in the dossier instead
    return True

import itertools

class EnumerationTooLarge(Exception):
    def __init__(self, n): 
        self.n = n
        super().__init__(f"{n:,} species — refusing to enumerate")

def enumerate_species(spec, cap=100_000):
    """Only works when every option is a concrete `smiles`/`hydrogen`.
    Generic `smarts` classes are not enumerable — which is itself the point."""
    labels = sorted(spec.r_groups)
    lists = []
    for l in labels:
        opts = spec.r_groups[l]
        if any(o.type == "smarts" for o in opts):
            raise ValueError(f"{l} contains a generic class; use the RGD path")
        lists.append(opts)

    total = 1
    for o in lists:
        total *= len(o)
    if total > cap:
        raise EnumerationTooLarge(total)

    core = Chem.MolFromSmiles(spec.core_smiles)
    out = {}
    for combo in itertools.product(*lists):
        m = core
        for opt in combo:
            frag = Chem.MolFromSmiles(opt.value if opt.type == "smiles"
                                      else f"[H][*:{_n(opt)}]")
            m = Chem.CombineMols(m, frag)
        prod = Chem.molzip(m)          # joins dummies by matching atom map number
        Chem.SanitizeMol(prod)
        out[Chem.MolToInchiKey(prod).split("-")[0]] = combo
    return out