# Ensures pytest's rootdir (this directory) is on sys.path so that
# `tests/test_app.py` can `import app` regardless of the working directory
# pytest is invoked from (local dev vs. the CI job's `cd inventory-service`).
