import hashlib
import json
from difflib import SequenceMatcher

from app.schemas import DiffHunk, DiffLine


class UnknownHunkError(ValueError):
    pass


def build_diff_hunks(
    original_source: str,
    candidate_source: str,
    context_lines: int = 3,
) -> list[DiffHunk]:
    if context_lines < 0:
        raise ValueError("context_lines must be non-negative.")
    original_lines = original_source.splitlines(keepends=True)
    candidate_lines = candidate_source.splitlines(keepends=True)
    matcher = SequenceMatcher(
        a=original_lines,
        b=candidate_lines,
        autojunk=False,
    )
    hunks: list[DiffHunk] = []

    for group in matcher.get_grouped_opcodes(context_lines):
        first_opcode = group[0]
        last_opcode = group[-1]
        old_start_index = first_opcode[1]
        old_end_index = last_opcode[2]
        new_start_index = first_opcode[3]
        new_end_index = last_opcode[4]
        entries: list[DiffLine] = []

        for tag, old_start, old_end, new_start, new_end in group:
            if tag == "equal":
                entries.extend(
                    DiffLine(
                        kind="context",
                        old_line=old_index + 1,
                        new_line=new_index + 1,
                        text=original_lines[old_index],
                    )
                    for old_index, new_index in zip(
                        range(old_start, old_end),
                        range(new_start, new_end),
                    )
                )
            elif tag in {"delete", "replace"}:
                entries.extend(
                    DiffLine(
                        kind="remove",
                        old_line=old_index + 1,
                        new_line=None,
                        text=original_lines[old_index],
                    )
                    for old_index in range(old_start, old_end)
                )
                if tag == "replace":
                    entries.extend(
                        DiffLine(
                            kind="add",
                            old_line=None,
                            new_line=new_index + 1,
                            text=candidate_lines[new_index],
                        )
                        for new_index in range(new_start, new_end)
                    )
            elif tag == "insert":
                entries.extend(
                    DiffLine(
                        kind="add",
                        old_line=None,
                        new_line=new_index + 1,
                        text=candidate_lines[new_index],
                    )
                    for new_index in range(new_start, new_end)
                )

        old_count = old_end_index - old_start_index
        new_count = new_end_index - new_start_index
        old_start = old_start_index + 1 if old_count else old_start_index
        new_start = new_start_index + 1 if new_count else new_start_index
        identity = {
            "old_start": old_start,
            "old_count": old_count,
            "new_start": new_start,
            "new_count": new_count,
            "lines": [entry.model_dump() for entry in entries],
        }
        hunk_id = hashlib.sha256(
            json.dumps(identity, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:24]
        hunks.append(
            DiffHunk(
                hunk_id=hunk_id,
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                lines=entries,
            )
        )
    return hunks


def reconstruct_candidate(
    original_source: str,
    hunks: list[DiffHunk],
    accepted_hunk_ids: list[str] | set[str] | tuple[str, ...],
) -> str:
    accepted = set(accepted_hunk_ids)
    hunk_by_id = {hunk.hunk_id: hunk for hunk in hunks}
    unknown = accepted - hunk_by_id.keys()
    if unknown:
        raise UnknownHunkError(
            "Unknown diff hunk ID(s): " + ", ".join(sorted(unknown))
        )

    original_lines = original_source.splitlines(keepends=True)
    output: list[str] = []
    cursor = 0
    for hunk in sorted(hunks, key=lambda item: (item.old_start, item.new_start)):
        start_index = hunk.old_start - 1 if hunk.old_count else hunk.old_start
        end_index = start_index + hunk.old_count
        if start_index < cursor or end_index > len(original_lines):
            raise UnknownHunkError("Diff hunks overlap or exceed the baseline source.")

        output.extend(original_lines[cursor:start_index])
        old_segment = [
            line.text for line in hunk.lines if line.kind in {"context", "remove"}
        ]
        if original_lines[start_index:end_index] != old_segment:
            raise UnknownHunkError(
                "A diff hunk no longer matches the immutable baseline source."
            )
        if hunk.hunk_id in accepted:
            output.extend(
                line.text for line in hunk.lines if line.kind in {"context", "add"}
            )
        else:
            output.extend(old_segment)
        cursor = end_index

    output.extend(original_lines[cursor:])
    return "".join(output)
