import textwrap

_MAX_BLANK_LINES = 2


def normalize_sheet_text(text: str) -> str:
    """Uniform newlines, no trailing spaces, capped blank runs, common indent removed."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    lines = [line.rstrip() for line in textwrap.dedent(text).split("\n")]
    out: list[str] = []
    blanks = 0
    for line in lines:
        blanks = blanks + 1 if not line else 0
        if blanks <= _MAX_BLANK_LINES:
            out.append(line)
    return "\n".join(out).strip("\n")
