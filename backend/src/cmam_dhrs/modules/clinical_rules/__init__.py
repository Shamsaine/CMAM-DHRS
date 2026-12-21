"""Versioned clinical rule sets: governed reference data, not executable rules.

No service outside this module may import or read rule values in Stage 14. Admission, visit,
treatment and exit workflows apply no rule from here; rules are only stored, reviewed and approved.
"""
