# Check that your data/raw/quant/ is exactly the data everyone else loaded.
# Compares every file the loader reads with db/data_manifest.csv (path, size, SHA-256) and lists
# MISSING, EXTRA (a file the loader would read but the manifest does not know) or CHANGED files.
# Run from the project root:   .\scripts\check_raw_data.ps1        Exit code 0 = OK, 1 = problems.
.\.venv\Scripts\python.exe -m egx_mi.ingestion.quant.raw_inputs --check @args
exit $LASTEXITCODE
