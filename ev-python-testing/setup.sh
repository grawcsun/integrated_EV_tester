#!/usr/bin/env bash
# creates a virtual environment, installs the requirements and runs all tests
# to use: bash setup.sh
# safe to run again, e.g. after changing requirements.txt
# to activate, source ev-python-testing/.venv/bin/activate in main directory

set -e # stop if any step fails

cd "$(dirname "$0")" # work from this folder, wherever the script is run from

python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pytest -v

echo
echo "Setup done. To use the environment in this terminal, run:"
echo "source \"$PWD/.venv/bin/activate\""
