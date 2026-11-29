#!/bin/bash
# Runs on the Sprite, detached. Installs the uploaded code beside the current version and
# switches to it only once its setup step has worked, so a failed update changes nothing.
set -euo pipefail

base=/home/sprite/penpal
cd "$base"
trap 'exit 143' TERM
exec 9>>lock
flock -w 5 9 || exit 0 # another install is running
exec >install.log 2>&1
rm -f result

awake() {
  curl -sS -m 5 --unix-socket /.sprite/api.sock -H 'Content-Type: application/json' \
    -X "$1" http://sprite/v1/tasks/penpal-install "${@:2}" >/dev/null
}
# Holds the Sprite awake for as long as this script lives.
(while kill -0 $$; do awake PUT -d '{"expire":"5m"}' || true; sleep 20; done) 9>&- >/dev/null 2>&1 &
holder=$!
trap 'echo $? >result; kill $holder; awake DELETE || true' EXIT

new=$base/v-$(date +%s)
mkdir "$new"
tar -xzf upload.tar.gz -C "$new"
echo "Installing version $(cat "$new/VERSION")"
python3 -m venv "$new/venv"
"$new/venv/bin/pip" install -q --disable-pip-version-check -e "$new/sprite"
echo "Fetching what the pen pals need"
"$new/venv/bin/python" -m penpal setup

# The old version may still be in the middle of a run, so it is kept for a day from here.
[ ! -e current ] || touch "$(readlink -f current)"
ln -sfn "$new" current.new
mv -T current.new current
find . -maxdepth 1 -name 'v-*' -mtime +0 -exec rm -rf {} +
echo "Done"
