"""Producers - the things that walk through the door Module 18 opened.

A producer is **not** a skill. A skill is imported into Kai's process and
trusted, which is why enabling one requires a human naming it. A producer is an
ordinary HTTP client that Kai does not trust at all: it holds a token, it posts
to `/events`, and everything it says is labelled `external`. The boundary is the
endpoint, not the import.

They live in the repository because they are Kai's, but they run as separate
processes - see `deploy/kai-notifications.service`.

Specification: `specs/18-events.md`
"""

from __future__ import annotations

NAME = "producers"
SPEC = "specs/18-events.md"

__all__ = ["NAME", "SPEC"]
