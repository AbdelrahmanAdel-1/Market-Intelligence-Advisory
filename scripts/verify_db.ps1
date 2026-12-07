# Check that your database holds exactly the agreed data: row counts, expected numbers,
# a fingerprint per table (compared with db/expected_state.json) and a spot-check of
# 5 random stocks x 3 dates against the original CSVs.
# Run from the project root:   .\scripts\verify_db.ps1        It must end with: ALL MATCH
# Options: -- --seed 42 (repeat a spot-check)   --no-spot-check
.\.venv\Scripts\python.exe -m egx_mi.ingestion.quant.verify_db @args
exit $LASTEXITCODE
