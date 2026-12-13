from ama import transform


def test_null_values_turn_placeholders_into_null():
    spec = {"from": "N", "null_values": ["Unnamed"]}
    assert transform._apply(spec, {"N": "Unnamed"}, {}) is None
    assert transform._apply(spec, {"N": "Hope"}, {}) == "Hope"
