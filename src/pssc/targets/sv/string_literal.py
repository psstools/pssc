"""A PSS string value as a SystemVerilog string literal."""

_ESC = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\t": "\\t"}


def sv_string(v: str) -> str:
    """``v`` quoted for SystemVerilog (IEEE 1800 5.9.1): a newline or quote
    from a triple-quoted PSS literal must not end the SV literal, and other
    control characters go as octal escapes."""
    return '"' + "".join(
        _ESC.get(c) or (f"\\{ord(c):03o}" if ord(c) < 0x20 else c)
        for c in v) + '"'
