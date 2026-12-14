"""The registry of the canonical model: kinds, attributes, rules, vocabularies, crosswalks (SPEC-MODEL 4 to 6).

    reg = registry.load()
    reg.attribute("site", "depth_m")   # -> dict
    reg.rule("depth_consistency_v1")   # -> dict (rules and checks)
    reg.fingerprint()                  # -> hash of every file read, part of every memo key
"""
from __future__ import annotations

import functools
import hashlib
import pathlib

import yaml

from .. import config

MODEL_DIR = config.CATALOG / "model"
CROSSWALK_DIR = config.CATALOG / "crosswalks"
ONTOLOGY_DIR = config.CATALOG / "ontology"
VALUE_TYPES = {"quantity", "count", "time", "name", "geometry", "place_path", "term", "text", "flag", "ref"}
STORAGES = {"core", "statement", "relation", "view", "record"}
CARDINALITIES = {"one", "many"}


class Registry:
    def __init__(self, root: pathlib.Path | None = None):
        self.root = pathlib.Path(root) if root else config.CATALOG
        self._files: dict[str, bytes] = {}
        self.kinds = self._yaml("model/kinds.yaml")
        attrs = self._yaml("model/attributes.yaml")["attributes"]
        self.attributes: dict[tuple[str, str], dict] = {}
        for a in attrs:
            key = (a["entity"], a["id"])
            if key in self.attributes:
                raise ValueError(f"attribute {key} is listed twice")
            self.attributes[key] = a
        rules = self._yaml("model/rules.yaml")
        self.rules: dict[str, dict] = {}
        for r in list(rules["rules"]) + list(rules.get("checks") or []):
            if r["id"] in self.rules:
                raise ValueError(f"rule {r['id']} is listed twice")
            self.rules[r["id"]] = r
        self._vocab: dict[str, dict] = {}
        for p in sorted((self.root / "ontology").glob("*.yaml")):
            if p.stem not in config.NOT_VOCABULARIES:
                self._vocab[p.stem] = self._yaml(f"ontology/{p.name}")
        for p in sorted((self.root / "crosswalks").glob("*.sssom.tsv")):
            self._files[f"crosswalks/{p.name}"] = p.read_bytes()
        derivations = self.root / "ontology" / "derivations.yaml"
        if derivations.exists():
            self._files["ontology/derivations.yaml"] = derivations.read_bytes()

    def _yaml(self, rel: str):
        data = (self.root / rel).read_bytes()
        self._files[rel] = data
        return yaml.safe_load(data)

    # ---- lookups
    def attribute(self, entity: str, id_: str) -> dict:
        try:
            return self.attributes[(entity, id_)]
        except KeyError:
            raise KeyError(f"no attribute {id_!r} for entity {entity!r}") from None

    def has_attribute(self, entity: str, id_: str) -> bool:
        return (entity, id_) in self.attributes

    def rule(self, id_: str) -> dict:
        try:
            return self.rules[id_]
        except KeyError:
            raise KeyError(f"no rule or check {id_!r}") from None

    def vocabulary(self, name: str) -> dict:
        try:
            return self._vocab[name]
        except KeyError:
            raise KeyError(f"no vocabulary {name!r}") from None

    def has_vocabulary(self, name: str) -> bool:
        return name in self._vocab

    def term(self, vocab: str, code: str) -> dict | None:
        return (self.vocabulary(vocab).get("terms") or {}).get(code)

    def crosswalk_files(self) -> list[str]:
        return sorted(p[len("crosswalks/"):-len(".sssom.tsv")] for p in self._files if p.startswith("crosswalks/"))

    def fingerprint(self) -> str:
        h = hashlib.sha256()
        for name in sorted(self._files):
            h.update(name.encode() + b"\0" + hashlib.sha256(self._files[name]).digest())
        return h.hexdigest()[:16]

    # ---- validation (the registry test)
    def problems(self) -> list[str]:
        out = []
        for (ent, aid), a in sorted(self.attributes.items()):
            st = a.get("storage")
            if st not in STORAGES:
                out.append(f"{ent}.{aid}: storage {st!r}")
                continue
            if a.get("role") in ("key", "raw", "meta"):
                continue
            if st == "relation" and a.get("relation"):
                continue  # a relation attribute names its relation kind instead of a value type
            if st in ("statement", "core", "relation") and a.get("value_type") not in VALUE_TYPES:
                out.append(f"{ent}.{aid}: value_type {a.get('value_type')!r}")
            if st == "statement" and a.get("cardinality") not in CARDINALITIES:
                out.append(f"{ent}.{aid}: statement with cardinality {a.get('cardinality')!r}")
            v = a.get("vocabulary")
            if v and isinstance(v, str) and v.replace("_", "").isalnum() and v.islower() and not self.has_vocabulary(v):
                out.append(f"{ent}.{aid}: vocabulary {v!r} does not exist")
        return out


@functools.lru_cache(maxsize=1)
def load() -> Registry:
    return Registry()


def attribute(entity: str, id_: str) -> dict:
    return load().attribute(entity, id_)


def rule(id_: str) -> dict:
    return load().rule(id_)


def fingerprint() -> str:
    return load().fingerprint()
