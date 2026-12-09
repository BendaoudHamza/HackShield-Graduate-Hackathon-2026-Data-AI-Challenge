"""VeriClaim review UI. Run from the repo root: streamlit run ui/app.py

Reads precomputed files only: run `python ui/precompute.py` (cases) and the eval scripts (dashboard) first.
"""

from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent

st.set_page_config(page_title="VeriClaim", page_icon=":material/fact_check:", layout="wide")
page = st.navigation([
    st.Page(HERE / "review.py", title="Claim review", icon=":material/fact_check:", default=True),
    st.Page(HERE / "dashboard.py", title="Evaluation", icon=":material/monitoring:"),
])
st.sidebar.caption("Synthetic data only. Decisions are deterministic; fraud scores are review signals, "
                   "never proof of fraud.")
page.run()
