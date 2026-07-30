# chem.py
from rdkit import Chem
from rdkit.Chem.MolStandardize import rdMolStandardize

_lfc = rdMolStandardize.LargestFragmentChooser()
_unchg = rdMolStandardize.Uncharger()

def normalize(smiles: str):
    """Canonicalize on the way in. Everything else assumes this ran."""
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        return None
    mol = rdMolStandardize.Cleanup(mol)   # sanitize, normalize functional groups
    mol = _lfc.choose(mol)                # strip salts / counterions
    mol = _unchg.uncharge(mol)            # neutralize
    Chem.SanitizeMol(mol)
    return mol

def skeleton_key(mol) -> str:
    """First InChIKey block: constitution only. Ignores stereo and protonation.

    This is our declared stereochemistry policy for the demo: we ignore it.
    Say so on the slide rather than pretending otherwise.
    """
    return Chem.MolToInchiKey(mol).split("-")[0]

def strip_maps(mol):
    m = Chem.Mol(mol)
    for a in m.GetAtoms():
        a.SetAtomMapNum(0)
    return m