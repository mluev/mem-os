#!/usr/bin/env bash
# Puts the newest commit on master into service once its CI has passed.
#
# The VM asks GitHub; GitHub holds no key to the VM. Run it through systemd,
# which never starts a second copy while one is working:
#   sudo systemctl start memos-deploy
set -euo pipefail

ROOT=${MEMOS_ROOT:-/opt/mem-os}
STATE=${STATE_DIRECTORY:-/var/lib/memos-deploy}
WORKFLOWS=${MEMOS_REQUIRED_WORKFLOWS:-ci,memos-cli}
WAIT_SECONDS=${MEMOS_WAIT_SECONDS:-600}

say() { echo "memos-deploy: $*"; }
repo_git() { git -c safe.directory="$ROOT" -C "$ROOT" "$@"; }

# passed, waiting, or failed: the latest push run of every required workflow.
ci_result() {
  local slug answer
  slug=$(repo_git remote get-url origin | sed -E 's#^.*github\.com[:/]##; s#\.git$##')
  answer=$(curl --fail --silent --show-error --max-time 20 \
    "https://api.github.com/repos/$slug/actions/runs?head_sha=$1&event=push&branch=master") || return 1
  python3 -c '
import json, sys
latest = {}
for run in json.load(sys.stdin)["workflow_runs"]:
    if run["name"] not in latest or run["id"] > latest[run["name"]]["id"]:
        latest[run["name"]] = run
runs = [latest.get(name) for name in sys.argv[1].split(",")]
if any(run and run["status"] == "completed" and run["conclusion"] != "success" for run in runs):
    print("failed")
elif all(run and run["status"] == "completed" for run in runs):
    print("passed")
else:
    print("waiting")
' "$WORKFLOWS" <<<"$answer"
}

start_app() { docker compose up -d --no-build --wait --wait-timeout "$WAIT_SECONDS"; }

main() {
  cd "$ROOT"
  repo_git fetch --quiet origin master
  local target running result
  target=$(repo_git rev-parse FETCH_HEAD)
  running=$(repo_git rev-parse HEAD)

  if [[ $(cat "$STATE/deployed" 2>/dev/null) == "$target" ]]; then return 0; fi
  if [[ $(cat "$STATE/failed" 2>/dev/null) == "$target" ]]; then
    say "$target failed to deploy before; push a fix, or delete $STATE/failed to retry"
    return 1
  fi
  # A database that a newer version upgraded cannot be opened by an older one.
  if ! repo_git merge-base --is-ancestor "$running" "$target"; then
    say "master ($target) does not contain what is running ($running); not going back"
    return 1
  fi
  if ! result=$(ci_result "$target"); then
    say "could not read the CI result of $target from GitHub; trying again later"
    return 1
  fi
  case $result in
    passed) ;;
    waiting) say "waiting for CI on $target"; return 0 ;;
    *) say "CI did not pass on $target"; return 0 ;;
  esac

  local container image name
  container=$(docker compose ps -q app)
  image=$(docker inspect --format '{{.Image}}' "$container")
  name=$(docker inspect --format '{{.Config.Image}}' "$container")

  say "deploying $target over $running"
  repo_git checkout --quiet --detach "$target"
  # The running app is untouched until the new image exists and a backup is made.
  if docker compose build app &&
    docker compose exec -T app memkit backup create --kind auto &&
    start_app; then
    echo "$target" >"$STATE/deployed"
    rm -f "$STATE/failed"
    say "$target is live"
    docker image prune --force >/dev/null
    docker builder prune --force --filter until=168h >/dev/null
    return 0
  fi

  docker compose logs --tail 50 app || true
  say "$target did not come up; returning to $running"
  echo "$target" >"$STATE/failed"
  repo_git checkout --quiet --detach "$running"
  docker tag "$image" "$name"
  if start_app; then
    say "$running is serving again"
  else
    say "$running did not start either; if the schema was upgraded, fix forward or restore a backup"
  fi
  return 1
}

# One line, so replacing this file during the checkout cannot change what runs.
main "$@"; exit
