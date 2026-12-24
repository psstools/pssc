# Configuration file for the Sphinx documentation builder.

import os
import re
import sys

project = 'pssc'
copyright = '2026, Matthew Ballance'
author = 'Matthew Ballance'

project_dir = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)))

sys.path.insert(0, os.path.join(project_dir, "src"))

# myst_parser: the user guides are partly Markdown. pygments-pss needs no entry
# here: it registers the `pss` lexer through its Pygments entry point.
extensions = ['myst_parser']
myst_heading_anchors = 4

templates_path = ['_templates']
# design/, research/ and the release plan are working notes, not user docs.
# pss-feature-support.md is lrm_sweep.py's raw output for pssc's developers;
# pss-features is the page for users.
exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store',
                    'design', 'research', 'release-plan-*.md',
                    'pss-feature-support.md']

html_theme = 'furo'
html_baseurl = 'https://psstools.github.io/pssc/'
html_static_path = []

# docs/pss-features.md is generated from the survey's area files
# (docs/design/pss-features-work/) at every build, and is a page of its
# own. It is not tracked: edit the area files, never the page.


def _assemble_pss_features():
    import importlib.util
    path = os.path.join(project_dir, "docs", "design", "pss-features-work",
                        "assemble.py")
    spec = importlib.util.spec_from_file_location("pss_features_assemble", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    page = os.path.join(project_dir, "docs", "pss-features.md")
    mod.main(page)
    # The page marks its sections with <a id="...">; MyST resolves a link only
    # to a target it knows.
    with open(page, encoding="utf-8") as f:
        text = f.read()
    with open(page, "w", encoding="utf-8") as f:
        f.write(re.sub(r'<a id="([\w-]+)"></a>', r'(\1)=', text))


_assemble_pss_features()


def _copy_schemas(app, exc):
    """Publish docs/schemas: the pages link to schemas/<name>.json."""
    import shutil
    from pathlib import Path
    if exc is None and app.builder.format == 'html':
        shutil.copytree(Path(app.srcdir) / 'schemas',
                        Path(app.outdir) / 'schemas', dirs_exist_ok=True)


def setup(app):
    app.connect('build-finished', _copy_schemas)
