## Summary

<!-- What does this change and why? Link related issues (e.g. "Closes #12"). -->

## Type of change

- [ ] Bug fix
- [ ] New feature
- [ ] Model / algorithm change (routing, voyage model, safety, CII)
- [ ] Data source or dataset change
- [ ] Documentation
- [ ] Tests / validation
- [ ] Refactoring or tooling (no behaviour change)

## Validation

<!-- List the suites you ran (from Backend/) and their result. See docs/TESTING.md. -->

- [ ] `python tests/test_regressions.py`
- [ ] `python tests/test_cii_proper.py`
- [ ] `python tests/test_voyage_model.py`
- [ ] `python tests/test_data_resilience.py`
- [ ] `python tests/test_integrations.py`
- [ ] `python tests/test_rerouting.py`
- [ ] `python tests/test_graph_and_api.py`
- [ ] `python tests/test_api_security.py`
- [ ] `python tests/test_routes.py` (live data)
- [ ] `node Frontend/tools/check_dom_ids.js` (frontend changes)
- [ ] Validation suite re-run, if model behaviour changed (`python Backend/scripts/validate_scenarios.py`)

## Checklist

- [ ] No API keys, tokens or `.env` files are included
- [ ] Existing API response fields are unchanged (new fields only added)
- [ ] Documentation (README / `docs/`) and `CHANGELOG.md` updated where behaviour changed
- [ ] New assumptions are documented and exposed as settings, not hard-coded silently
