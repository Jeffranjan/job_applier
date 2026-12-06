"""
company_intel/safety.py
Company Intel uses the project-wide guardrails (ai/guardrails.py); kept as an import shim.
"""

from ai.guardrails import INJECTION_RE, UNTRUSTED_NOTE, neutralize  # noqa: F401
