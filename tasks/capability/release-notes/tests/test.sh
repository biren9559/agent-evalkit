#!/bin/bash
# Rubric-graded verifier. judge.py writes /logs/verifier/reward.json itself.
# If the judge model is unreachable it exits non-zero without a reward file, and
# Harbor records an infrastructure error rather than a failed trial.
set -e
python3 /tests/judge.py /tests/rubric.json
