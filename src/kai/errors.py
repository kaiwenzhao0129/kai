"""Exception hierarchy for Kai.

Every module raises from `KaiError` so callers can catch one base class instead
of learning each module's private exceptions. Modules add their own subclasses
here rather than inventing parallel hierarchies.
"""

from __future__ import annotations


class KaiError(Exception):
    """Base class for every error Kai raises deliberately."""


class ConfigError(KaiError):
    """Configuration is missing, malformed, or contradictory."""


class ModuleNotReadyError(KaiError):
    """A module was called before the thing it depends on was built.

    The foundation ships module packages as stubs. They raise this rather than
    returning fake data, so an unbuilt dependency fails loudly and early.
    """
