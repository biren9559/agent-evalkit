#!/bin/bash
# Harbor copies tests/ to /tests and runs this script after the agent finishes.
# Writes 1 or 0 to /logs/verifier/reward.txt.

python3 -m pytest --version >/dev/null 2>&1 || pip install -q pytest==8.4.1

python3 -m pytest /tests/test_outputs.py -rA -p no:cacheprovider

if [ $? -eq 0 ]; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
