# app.py
import streamlit as st
from rdkit import Chem
from rdkit.Chem import Draw
from chem import normalize
from readon import check_readon
import dossier, wild, storage

st.set_page_config(page_title="Markush Read-On Screen", layout="wide")
st.title("Markush Read-On Screen")

spec = storage.load(st.selectbox("Claim", storage.list_specs()))
smiles = st.text_input("Query compound (SMILES)", "CC(=O)Nc1ccc(O)cc1")

col1, col2 = st.columns(2)
with col1:
    st.caption("Claimed scaffold")
    st.image(Draw.MolToImage(Chem.MolFromSmiles(spec.core_smiles), size=(350, 250)))
with col2:
    st.caption("Query compound")
    mol = normalize(smiles)
    if mol:
        st.image(Draw.MolToImage(mol, size=(350, 250)))

if st.button("Run screen", type="primary") and mol:
    result = check_readon(mol, spec)
    w = {"trials": wild.trials_for(st.session_state.get("common_name", smiles))}
    st.markdown(dossier.render(spec, smiles, result, w))