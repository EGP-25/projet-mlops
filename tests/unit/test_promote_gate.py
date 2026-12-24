"""Un mauvais modèle est refusé, le retour arrière reste possible."""

from aml.models.gates import candidate_accepted


def test_bad_model_is_rejected() -> None:
    assert candidate_accepted(0.2, 0.4, None, 0.0) is False
    assert candidate_accepted(0.5, 0.4, 0.45, 0.0) is True
    assert candidate_accepted(0.44, 0.4, 0.45, 0.0) is False
