"""Utility scripts for WorkFlowGuard setup and synthetic employee seeding.

Import ``seed_employees`` directly from ``scripts.seed_employees`` so
``python -m scripts.seed_employees`` executes cleanly without a ``runpy``
RuntimeWarning.
"""

SCRIPTS_PACKAGE = "scripts"
__all__ = ["SCRIPTS_PACKAGE"]
