"""
Validation experiments for VARUNA. Run everything with the single entry point:

    python Backend/scripts/validate_scenarios.py

Validation-only code: it calls production functions, uses fixtures / monkeypatches that are
restored after each experiment, and never modifies production modules or data.
"""
