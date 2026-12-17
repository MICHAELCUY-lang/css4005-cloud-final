"""Controlled failure on an isolated branch to prove deployment gates."""


def test_controlled_gate_rejects_release():
    raise AssertionError("Deliberate gate proof: this branch must never deploy")
