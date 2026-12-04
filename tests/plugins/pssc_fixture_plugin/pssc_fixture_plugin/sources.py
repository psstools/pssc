"""`pssc.sources` contributors: a `.txt` file names a component, and pssc
parses the component in its place. `broken` raises on every `.txt` file, and
must cost only itself: it is asked first (entry-point name order) and `txt`
still claims the file."""
from pathlib import Path


def claim(path, opts):
    if not path.endswith(".txt"):
        return None
    name = Path(path).read_text().strip()
    return [(path, f"component {name} {{ }}\n")]


def broken(path, opts):
    if path.endswith(".txt"):
        raise RuntimeError("cannot read the vendor format (pssc-fixture-plugin)")
    return None
