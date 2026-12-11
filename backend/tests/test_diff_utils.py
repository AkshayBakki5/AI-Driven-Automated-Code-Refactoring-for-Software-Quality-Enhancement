import pytest

from app.diff_utils import (
    UnknownHunkError,
    build_diff_hunks,
    reconstruct_candidate,
)


def test_hunks_are_stable_and_reconstruct_only_selected_changes() -> None:
    original = "".join(f"line {number}\n" for number in range(1, 31))
    candidate = original.replace("line 2\n", "line two\n").replace(
        "line 20\n",
        "line twenty\n",
    )

    hunks = build_diff_hunks(original, candidate)
    repeated = build_diff_hunks(original, candidate)

    assert len(hunks) == 2
    assert [hunk.hunk_id for hunk in hunks] == [
        hunk.hunk_id for hunk in repeated
    ]
    assert reconstruct_candidate(
        original,
        hunks,
        [hunk.hunk_id for hunk in hunks],
    ) == candidate
    first_only = reconstruct_candidate(original, hunks, [hunks[0].hunk_id])
    assert "line two\n" in first_only
    assert "line 20\n" in first_only
    assert "line twenty\n" not in first_only


def test_unknown_hunk_ids_are_rejected() -> None:
    hunks = build_diff_hunks("value = 1\n", "value = 2\n")

    with pytest.raises(UnknownHunkError, match="Unknown diff hunk ID"):
        reconstruct_candidate("value = 1\n", hunks, ["unknown"])
