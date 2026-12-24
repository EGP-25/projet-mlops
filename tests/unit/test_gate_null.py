"""Les seuils null sont refusés tant qu'ils ne sont pas fixés."""

import pytest

from aml.models.gates import require_threshold


def test_null_gate_is_refused_without_bootstrap() -> None:
    with pytest.raises(RuntimeError, match="seuil non fixé au J1"):
        require_threshold(None)
    assert require_threshold(None, bootstrap=True) is None
    assert require_threshold(0.01) == 0.01
