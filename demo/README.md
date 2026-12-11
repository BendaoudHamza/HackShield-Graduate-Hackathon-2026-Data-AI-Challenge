# CW9 same-claim demo

1. Start the stack using `make up VERICLAIM_PORT=8081`.
2. Open http://localhost:8081 and select CLM-SYN-001. Click **Load sample
   claim**, then **Check coverage**. The standard estimate should yield
   **Covered** and **€1,550** eligible after deductible.
3. Click **Use windshield estimate**, then **Check coverage** again. The
   form and policy are the same. The result should be **Needs review** and
   show the previous result as **Covered**.
4. Expand **Review details**. Find `repair_area_mismatch`, C-01 and the
   exact line in `windshield-estimate.txt` that describes the repair.
5. Try the other samples for missing documents, amount/date contradictions
   and the mechanical exclusion.
