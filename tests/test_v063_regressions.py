import pytest
import booth as bth


def strict_bool_compare(answer, evidence):
    return answer.lower() in " ".join(evidence).lower()


def test_bare_string_evidence_raise():
    with pytest.raises(TypeError, match="list"):
        bth.check_with_evidence(
            "Paris",
            "France's capital is Paris.",
            compare_fn=strict_bool_compare,
        )


def test_bare_bytes_evidence_raise():
    with pytest.raises(TypeError, match="list"):
        bth.check_with_evidence(
            "Paris",
            b"France's capital is Paris.",
            compare_fn=strict_bool_compare,
        )


def test_bare_empty_string_evidence_raise():
    with pytest.raises(TypeError, match="list"):
        bth.check_with_evidence(
            "Paris",
            "",
            compare_fn=strict_bool_compare,
        )


def test_bare_empty_bytes_evidence_raise():
    with pytest.raises(TypeError, match="list"):
        bth.check_with_evidence(
            "Paris",
            b"",
            compare_fn=strict_bool_compare,
        )


def test_bare_bytearray_evidence_raise():
    with pytest.raises(TypeError, match="list"):
        bth.check_with_evidence(
            "Paris",
            bytearray(b"hello"),
            compare_fn=strict_bool_compare,
        )


def test_single_string_list_evidence_accepted():
    r = bth.check_with_evidence(
        "Paris",
        ["France's capital is Paris."],
        compare_fn=strict_bool_compare,
    )

    assert r.status == bth.ACCEPTED
    assert r.ok is True
