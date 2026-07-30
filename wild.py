# wild.py
import requests

PUBCHEM = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"

def compound_by_name(name: str):
    r = requests.get(f"{PUBCHEM}/compound/name/{name}/property/"
                     f"CanonicalSMILES,IUPACName,MolecularFormula/JSON", timeout=20)
    if r.status_code != 200:
        return None
    return r.json()["PropertyTable"]["Properties"][0]

def synonyms(cid: int, limit=50):
    """CAS numbers, INN names, trade names, internal codenames.
    In the full system this is the join key for web crawling — recall lives here."""
    r = requests.get(f"{PUBCHEM}/compound/cid/{cid}/synonyms/JSON", timeout=20)
    if r.status_code != 200:
        return []
    return r.json()["InformationList"]["Information"][0]["Synonym"][:limit]

def trials_for(name: str, page_size=10):
    """ClinicalTrials.gov v2 — 'this compound is in active development'."""
    r = requests.get("https://clinicaltrials.gov/api/v2/studies",
                     params={"query.intr": name, "pageSize": page_size},
                     timeout=20)
    if r.status_code != 200:
        return []
    return [{
        "nct_id": s["protocolSection"]["identificationModule"]["nctId"],
        "title":  s["protocolSection"]["identificationModule"].get("briefTitle"),
        "sponsor": s["protocolSection"].get("sponsorCollaboratorsModule", {})
                    .get("leadSponsor", {}).get("name"),
        "status": s["protocolSection"]["statusModule"].get("overallStatus"),
    } for s in r.json().get("studies", [])]