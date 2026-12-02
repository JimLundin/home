from home.core.issue.edit_id import EditId, edit_id

MAX = "7ZZZZZZZZZZZZZZZZZZZZZZZZZ"

NUMBER = 0x0123_4567_89AB_CDEF_0123_4567_89AB_CDEF


def test_an_edit_id_is_written_as_the_ulid_crate_writes_a_ulid() -> None:
    assert str(EditId(2**128 - 1)) == MAX
    assert str(EditId(0)) == "0" * 26


def test_an_edit_id_in_lower_case_reads_as_in_upper_case() -> None:
    assert edit_id(MAX.lower()) == EditId(2**128 - 1)


def test_only_26_crockford_digits_with_a_first_below_8_are_an_edit_id() -> None:
    for text in ("", "0" * 25, "8" + "0" * 25, "0" * 25 + "U", "é" + "0" * 25):
        assert edit_id(text) is None, text


def test_an_edit_id_survives_being_written_and_read() -> None:
    assert edit_id(str(EditId(NUMBER))) == EditId(NUMBER)
