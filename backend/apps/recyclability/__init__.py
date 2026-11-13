"""Recyclability/suitability assessment app (Phase 6, MASTER 5.7).

Stateless by design: it holds NO models and NO database tables. It
serves the Random Forest status and one-shot assessments through
``ai.RandomForestAdapter`` (rule-derived until a real trained artifact
exists). Ground truth collection lives in the ML pipeline
(``ml/scripts``) and the annotation guide, not here.
"""
