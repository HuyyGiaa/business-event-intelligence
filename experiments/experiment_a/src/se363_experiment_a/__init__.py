"""Experiment A: Business NER (COMPANY, PERSON, LOCATION, MONEY) on Vietnamese business news.

Every model's output is converted back to canonical character spans (field, start, end, label, text) and
scored by the unchanged eval-v3 evaluator of the Initial Baseline (``se363_baseline.evaluation``).
Only Train and Dev are ever loaded; the Test split is locked.
"""

from se363_nlp_core.contracts import ENTITY_LABELS, FIELDS

__all__ = ["ENTITY_LABELS", "FIELDS"]
