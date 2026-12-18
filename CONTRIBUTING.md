# Contributing

Use synthetic data and a disposable local workspace. Keep all keys, exports, databases and local configuration outside version control. Run npm ci --ignore-scripts, npm run build and npm test. Install requirements-test.lock with pip --require-hashes in a private Python 3.13 environment. Recovery tests require matching age and age-keygen on PATH. Run python -m pytest tests/foundation/test_recovery.py with fictional fixtures. Browser tests require independent trusted HTTPS profiles. Never point tests at a live installation. Report defects with a minimal sanitised reproduction.
