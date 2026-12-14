"""Extraction rules and derivations of catalog/model/rules.yaml, one module per family. Each rule is a pure function
with a version; a change in behaviour bumps the version in rules.yaml and the function's VERSION together (a test
compares them)."""
