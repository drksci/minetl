from ama import publish_slice


def test_gate_needs_confirmed_and_redistributable():
    ok = {"redistribute": True, "licence_evidence": "confirmed"}
    assert publish_slice.publishable(ok)
    assert not publish_slice.publishable({**ok, "licence_evidence": "inferred"})
    assert not publish_slice.publishable({**ok, "redistribute": False})
    assert not publish_slice.publishable({})


def test_fixture_is_deterministic_and_gated(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    rows = publish_slice.build(a)
    assert publish_slice.build(b) == rows and rows["sites/sites.parquet"] > 0
    for rel in rows:
        assert publish_slice.sha256(a / rel) == publish_slice.sha256(b / rel)
    from ama import config

    for rel in rows:
        if rel.startswith("silver/"):
            assert publish_slice.publishable(config.sources()[rel.split("/")[1]])
