"""The canonical model (docs/SPEC-MODEL.md): statements, entities and relations built from staged tables through
format-2 mappings, and the views compiled from them. Nothing here is read by the format-1 pipeline."""

from __future__ import annotations

MODEL_VERSION = 2  # part of every memo key; bump when engine behaviour changes without a rule or mapping version change
