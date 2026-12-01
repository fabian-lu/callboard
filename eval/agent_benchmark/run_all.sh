#!/bin/sh
# E3: run the whole benchmark on isolated stacks 1..N (default 3), in parallel, then score.
# Each repetition starts from the same blinded catalogue (seed -> delete upcoming editions -> roll-forward).
set -u
here="$(cd "$(dirname "$0")" && pwd)"; py="$here/../.venv/bin/python"
reps="${1:-3}"
one() {
  n="$1"
  "$here/stack.sh" "$n" down >/dev/null 2>&1
  "$here/stack.sh" "$n" up >/dev/null 2>&1 || { echo "stack $n: up failed"; return 1; }
  for i in $(seq 1 30); do curl -sf "http://127.0.0.1:$((8130 + n))/api/venues" >/dev/null && break; sleep 2; done
  "$py" "$here/benchmark.py" blind "$n"
  "$here/stack.sh" "$n" agent >/dev/null 2>&1
  for i in $(seq 1 60); do "$py" -c "import sys; sys.path.insert(0, '$here'); import benchmark; benchmark.job_id($n)" 2>/dev/null && break; sleep 3; done
  "$py" "$here/benchmark.py" run "$n"
  "$py" "$here/benchmark.py" collect "$n"
}
for n in $(seq 1 "$reps"); do one "$n" > "$here/../cache/agent_benchmark/stack$n.out" 2>&1 & sleep 20; done
wait
"$py" "$here/benchmark.py" score
