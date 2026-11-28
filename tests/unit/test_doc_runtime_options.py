"""docs/runtime-options.rst lists every plusarg pssc's simulation side reads
(docs/design/plusargs-plan.md), and nothing reads one in a form the page
rules out."""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs" / "runtime-options.rst"
SRC = ROOT / "src" / "pssc"

#: a literal plusarg read, in SV or in the Python that emits SV
READ = re.compile(r'\$value\$plusargs\(\s*"([A-Za-z_][\w.]*)=%')
TEST = re.compile(r"\$test\$plusargs")


def _readers():
    from zuspec.be.bc.share import sv_dir
    from zuspec.rt import eng
    files = sorted(SRC.rglob("*.sv")) + sorted(SRC.rglob("*.svh")) + \
        sorted(SRC.rglob("*.py"))
    for d in (sv_dir(), pathlib.Path(eng.SHARE_DIR)):
        files += sorted(d.rglob("*.sv*"))
    return files


@pytest.fixture(scope="module")
def page():
    return PAGE.read_text()


@pytest.fixture(scope="module")
def reads():
    out = {}
    for f in _readers():
        for n, line in enumerate(f.read_text().splitlines(), 1):
            for m in READ.finditer(line):
                out.setdefault(m.group(1), f"{f.relative_to(f.anchor)}:{n}")
    return out


def _documented(page: str, key: str) -> bool:
    if f"``+{key}=" in page or f"+{key}=" in page:
        return True
    pre, _, k = key.rpartition(".")
    # an engine option: `+pssvm[.<name>].<key>=` (or `[.<root>]`)
    return pre == "pssvm" and re.search(
        r"\+pssvm\[\.<\w+>\]\." + re.escape(k) + "=", page) is not None


def test_every_plusarg_read_is_documented(page, reads):
    assert reads, "found no plusarg reads: this test has stopped checking"
    missing = {k: at for k, at in reads.items() if not _documented(page, k)}
    assert not missing, f"read but not on {PAGE.name}: {missing}"


def test_every_engine_key_is_documented(page):
    """The engine options are read by name (`pssvm_plusargs::get`), so the
    literal scan cannot see them: the face's own list is checked."""
    sv = (SRC / "share" / "sv" / "pssvm_pkg.sv").read_text()
    m = re.search(r"engine_keys\(output string keys\[\$\]\);\s*keys = '\{(.*?)\};",
                  sv, re.S)
    assert m, "pssvm_plusargs::engine_keys not found"
    keys = re.findall(r'"(\w+)"', m.group(1))
    assert "seed" in keys and "img" in keys
    missing = [k for k in keys if not _documented(page, f"pssvm.{k}")]
    assert not missing, missing


def test_the_page_names_no_plusarg_nothing_reads(page, reads):
    """The other direction, for the bench's scope: a `+pssvm.tb.<key>` the
    page lists is one the bench reads."""
    listed = set(re.findall(r"\+(pssvm\.tb\.\w+)=", page))
    assert listed
    assert listed <= set(reads), sorted(listed - set(reads))


def test_no_flag_without_a_value():
    """R2: every option has a value; `$test$plusargs` also matches any
    longer plusarg that starts the same way."""
    bad = [f"{f}:{n}" for f in _readers()
           for n, line in enumerate(f.read_text().splitlines(), 1)
           if TEST.search(line.split("//", 1)[0])]
    assert not bad, bad


def test_every_read_uses_a_known_prefix(reads):
    bad = {k: at for k, at in reads.items()
           if k.split(".", 1)[0] not in ("pssvm", "pssunit")}
    assert not bad, bad
