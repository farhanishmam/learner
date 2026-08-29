"""Learner harness: deterministic plumbing around Claude agents.

Pipeline: ingest (PDF -> markdown + figures) -> [agents write page.json]
          -> diagrams (execute plots, lint) -> render (page.json -> HTML) -> check.
"""
__version__ = "0.1.0"
