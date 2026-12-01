#!/bin/zsh
# ai-hq job platform-launch-0022: the one way to start a patient walkthrough run, so the doctor tasks get their
# stand-ins every time. The 2026-11-30 run started the dev server without --walkthrough-code and gave run.py the
# committed panel (no invite_starts.py), so the stand-in code 246810 was refused and no stand-in doctor existed.
# This script builds, serves with --accounts --walkthrough-code=246810, writes the run's panel with invite_starts.py
# (fails closed if any signed-in start cannot be made), runs the hash-checked run.py on that panel, and stops the server.
#   tools/walkthrough/walk.sh <run folder> [run.py flags: --personas a --tasks x,y --budget-usd 4 ...]
# Local stand-in accounts only; nothing leaves the machine except what run.py already sends to the patient model.
set -u
OUT=${1:?usage: walk.sh <run folder> [run.py flags]}; shift
PORT=8799
CODE=246810
HERE=${0:A:h}
SITE=${HERE:h:h}
cd $SITE || exit 2
mkdir -p $OUT
git rev-parse HEAD > $OUT/commit
shasum -a 256 tools/walkthrough/run.py tools/walkthrough/driver-as-hqbrowser.sh > $OUT/runner.sha
python3 tools/build.py > $OUT/build.log 2>&1 || { echo "build failed (see $OUT/build.log)"; exit 9; }
if curl -s -o /dev/null --max-time 2 http://localhost:$PORT/; then echo "port $PORT is busy: stop the other server first"; exit 7; fi
node tools/dev-server.mjs $PORT --accounts --walkthrough-code=$CODE > $OUT/dev-server.log 2>&1 &
SRV=$!
trap 'kill $SRV 2>/dev/null' EXIT
for i in {1..20}; do curl -s -o /dev/null --max-time 1 http://localhost:$PORT/ && break; sleep 0.5; done
# Fail closed: the stand-in switch must be on, or every doctor task fails at the code step.
[[ $(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$PORT/__signed-in?t=bad") == 400 ]] \
  || { echo "dev server has no walkthrough stand-ins (--walkthrough-code is off)"; exit 8; }
python3 -I tools/walkthrough/invite_starts.py --origin http://localhost:$PORT --out $OUT/panel-run.json || { echo "signed-in starts failed"; exit 8; }
PLAYWRIGHT_BROWSERS_PATH="/Library/Application Support/ai-hq/browser/ms-playwright" \
  "/Library/Application Support/ai-hq/browser/venv/bin/python" -I tools/walkthrough/run.py \
  --panel $OUT/panel-run.json --origin http://localhost:$PORT --out $OUT/ \
  --patient-prompt ~/ai-hq/.claude/skills/patient-walkthrough/patient-prompt.md \
  --engines chromium --workers 3 --model claude-sonnet-5-5 "$@"
RC=$?
curl -s http://localhost:$PORT/__accounts > $OUT/accounts-after.json
echo "exit $RC"
exit $RC
