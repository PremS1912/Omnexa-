"""Fine-tuning domain (Phase 27): dataset/eval/adapter/training interfaces.

Actual training is hardware-blocked; see ADR-0023. Imports are kept out of
this package init to avoid import cycles via the admin audit models.
"""
