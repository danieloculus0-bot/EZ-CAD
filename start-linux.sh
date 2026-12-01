#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/python -c "import cadquery; assert cadquery.__version__ == '2.8.0'" || .venv/bin/python -m pip install -r requirements.txt
exec .venv/bin/python -m ezcad
