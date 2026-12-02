# Configuration file for the Sphinx documentation builder.

import os
import sys

project = 'pssc'
copyright = '2026, Matthew Ballance'
author = 'Matthew Ballance'

project_dir = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)))

sys.path.insert(0, os.path.join(project_dir, "src"))

extensions = []

templates_path = ['_templates']
exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']

html_theme = 'alabaster'
html_static_path = []

# docs/pss-features.md is generated from the survey's area files
# (docs/design/pss-features-work/) at every build, and published beside the
# HTML. It is not tracked: edit the area files, never the page.
html_extra_path = ['pss-features.md']


def _assemble_pss_features():
    import importlib.util
    path = os.path.join(project_dir, "docs", "design", "pss-features-work",
                        "assemble.py")
    spec = importlib.util.spec_from_file_location("pss_features_assemble", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main(os.path.join(project_dir, "docs", "pss-features.md"))


_assemble_pss_features()
