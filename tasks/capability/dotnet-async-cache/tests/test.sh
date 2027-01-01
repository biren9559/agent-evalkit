#!/bin/bash
# Harbor copies tests/ to /tests and runs this script after the agent finishes.
# Writes 1 or 0 to /logs/verifier/reward.txt.
#
# The hidden tests are a console program with no NuGet packages, so they run offline.
# Results are printed in pytest's "FAILED file::test" form, which evalkit reads.

reward=0
out=/tmp/hidden-tests
log=/tmp/hidden-tests.log

if dotnet build /tests/HiddenTests/HiddenTests.csproj -c Release -o "$out" -v quiet; then
  timeout 120 dotnet "$out/HiddenTests.dll" | tee "$log"
  # Both are required: a clean exit, and the summary line printed after the last test.
  if [ "${PIPESTATUS[0]}" -eq 0 ] && tail -n 1 "$log" | grep -Eq '^SUMMARY [1-9][0-9]* passed, 0 failed$'; then
    reward=1
  fi
else
  echo "FAILED HiddenTests::project_builds"
fi

echo "$reward" > /logs/verifier/reward.txt
