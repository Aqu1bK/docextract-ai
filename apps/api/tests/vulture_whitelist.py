# Vulture whitelist (Phase 12.7 dead-code program).
#
# Vulture reads the import graph; pytest injects fixtures by parameter
# NAME, so fixtures used only in test signatures are reported as unused
# variables (100% confidence false positives). One entry per fixture —
# delete the entry if the fixture itself is ever removed.
#
# Run: vulture app tests vulture_whitelist.py --min-confidence 80
_.fake_jwks_client  # tests/test_auth.py — ES256/JWKS fixture (by-name injection)
_.migrated_db  # tests/test_schema.py — migration round-trip fixture (by-name injection)
