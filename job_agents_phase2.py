#!/usr/bin/env python3
"""Compatibility shim for the job-search agent.

The real code now lives in the ``jobnews`` package under ``src/jobnews/``.
The main entry point is ``python -m jobnews ...``. This file is a shim:
``python job_agents_phase2.py ...`` forwards the same arguments
(``sys.argv``) to ``jobnews.cli.main``, so existing commands such as
``python job_agents_phase2.py --mode once`` keep working.

The original single-file implementation is preserved in
``job_agents_phase2.py.bak``.

Where to run it
---------------
Recommended: run from the repository root with the virtualenv active::

    cd /path/to/jobnews
    source .venv/bin/activate
    python -m jobnews --mode once
    python job_agents_phase2.py --mode once    # shim, same arguments

``python -m jobnews`` works from any directory once the package is installed
in the active environment (``pip install -e .``). Without installing, it only
works with ``PYTHONPATH=src`` (a path relative to the repo root, or absolute).
The shim does not need the install: if ``jobnews`` is not importable it adds
``src/`` next to this file to ``sys.path``, so it also works from any
directory when called by path (the dependencies must still be installed in
the interpreter that runs it, e.g. the ``.venv`` one).

What depends on the current directory
-------------------------------------
Resolved from the package location (``BASE_DIR`` is the repo root, also with
``pip install -e .`` because the code stays in ``src/``), so they do not
change with the cwd: ``tracker.db``, ``config.yaml`` (default of
``--config``), ``cv_master.json``, ``credentials.json``, ``token.json``,
``playwright_profile/``, ``output_applications/`` (CVs, reports, backtest
report) and ``fonts/``.

Relative to the current directory:

* ``daemon.log`` is created in the cwd (not in the repo) in every mode
  except ``--dry-run``. Running from elsewhere leaves it in that directory
  and starts a new log there.
* A relative ``--config`` value is resolved against the cwd. If the file does
  not exist at that path, a default config is written there.
"""

import sys

try:
    import jobnews  # noqa: F401
except ImportError:
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from jobnews.cli import main

if __name__ == "__main__":
    sys.exit(main())
