#!/bin/sh
# Installs Letterborn's control app on Fly.io, or updates it. https://github.com/turnercore/letterborn
#
#   curl -fsSL https://raw.githubusercontent.com/turnercore/letterborn/main/install.sh | sh
#
# To run it unattended, set FLY_API_TOKEN, PENPAL_APP and, for a new app, PENPAL_ADMIN_PASSWORD
# and PENPAL_SPRITES_TOKEN. Optional: PENPAL_ORG (default: personal), and PENPAL_SOURCE, a local
# copy of the repo to install from instead of downloading it.

set -eu

REPO=turnercore/letterborn

say() { printf '\n%s\n' "$*"; }
die() { printf '\n%s\n' "$*" >&2; exit 1; }

# The script itself may be arriving on standard input, so questions go to the terminal.
ask() { # ask QUESTION [hidden]
  (: </dev/tty) 2>/dev/null || die "There is no terminal to ask: $1. See the top of this script for the settings to give."
  printf '%s: ' "$1" >/dev/tty
  if [ "${2:-}" ]; then
    trap 'stty echo </dev/tty; exit 130' INT TERM
    stty -echo </dev/tty
    IFS= read -r answer </dev/tty || answer=
    stty echo </dev/tty
    trap - INT TERM
    printf '\n' >/dev/tty
  else
    IFS= read -r answer </dev/tty || answer=
  fi
  [ "$answer" ] || die "That needs an answer. Run the command again."
}

find_fly() {
  for fly in flyctl fly "${FLYCTL_INSTALL:-$HOME/.fly}/bin/flyctl"; do
    command -v "$fly" >/dev/null 2>&1 && return
  done
  return 1
}

machine_id() { # machine_id NAME, or nothing
  "$fly" machine list -a "$app" --json | tr -d ' \n' | tr '{' '\n' |
    sed -n "s/^\"id\":\"\([0-9a-f]*\)\",\"name\":\"$1\".*/\1/p"
}

set_secret() { # set_secret NAME VALUE, through a pipe so that it is never on a command line
  printf %s "$2" | "$fly" secrets set "$1=-" -a "$app" --stage >/dev/null
}

on_web() { # runs a command on the web Machine, which the visit wakes up
  for _ in 1 2 3 4 5 6 7 8; do
    ! curl -fsS -m 20 -o /dev/null "https://$app.fly.dev/login" 2>/dev/null || break
    sleep 5
  done
  "$fly" machine exec "$web" "python -m control $1" -a "$app" --timeout 60
}

main() {
  for tool in curl tar; do
    command -v $tool >/dev/null 2>&1 || die "Please install $tool first."
  done

  if ! find_fly; then
    say "Installing the Fly command line tool in ~/.fly"
    curl -fsSL https://fly.io/install.sh | sh >/dev/null
    find_fly || die "The Fly command line tool did not install. See https://fly.io/docs/flyctl/install"
  fi
  if ! "$fly" auth whoami >/dev/null 2>&1; then
    [ -z "${FLY_API_TOKEN:-}" ] || die "Fly refused FLY_API_TOKEN."
    say "Sign in to Fly.io in the browser window that opens."
    "$fly" auth login </dev/tty
  fi

  app=${PENPAL_APP:-}
  if [ -z "$app" ]; then
    ask "Name for your Letterborn app (lower case letters, numbers and dashes; the same name again updates it)"
    app=$answer
  fi
  printf %s "$app" | grep -Eqx '[a-z][a-z0-9-]{1,28}[a-z0-9]' ||
    die "\"$app\" will not do: 3 to 30 lower case letters, numbers and dashes, starting with a letter."

  if secrets=$("$fly" secrets list -a "$app" --json 2>/dev/null); then
    # The image label below marks a Letterborn app. An app without Machines is one whose install stopped halfway.
    machines=$("$fly" machine list -a "$app" --json) || die "Could not look at $app. Try again in a minute."
    if printf %s "$machines" | grep -q '"id"' && ! printf %s "$machines" | grep -q ":penpal-[0-9]"; then
      die "You already have a Fly app called $app, and it is not a Letterborn app. Choose another name."
    fi
    say "Updating $app"
  else
    say "Creating $app"
    "$fly" apps create "$app" --org "${PENPAL_ORG:-personal}" ||
      die "Could not create $app. Names are shared by all of Fly: try another."
    secrets=
  fi

  password=${PENPAL_ADMIN_PASSWORD:-}
  token=${PENPAL_SPRITES_TOKEN:-}
  if [ -z "$password" ] && ! printf %s "$secrets" | grep -q '"ADMIN_PASSWORD"'; then
    ask "Choose an admin password, at least 10 characters" hidden
    password=$answer
  fi
  [ -z "$password" ] || [ ${#password} -ge 10 ] || die "The admin password needs at least 10 characters."
  if [ -z "$token" ] && ! printf %s "$secrets" | grep -q '"SPRITES_TOKEN"'; then
    ask "A Sprites token, from https://sprites.dev/account" hidden
    token=$answer
  fi
  if [ "$token" ]; then
    printf 'header = "Authorization: Bearer %s"' "$token" |
      curl -fsS -o /dev/null -K - https://api.sprites.dev/v1/sprites || die "Sprites refused that token."
  fi
  [ -z "$password" ] || set_secret ADMIN_PASSWORD "$password"
  [ -z "$token" ] || set_secret SPRITES_TOKEN "$token"

  source=${PENPAL_SOURCE:-}
  if [ -z "$source" ]; then
    source=$(mktemp -d)
    trap 'rm -rf "$source"' EXIT
    curl -fsSL "https://codeload.github.com/$REPO/tar.gz/refs/heads/main" | tar -xz --strip-components=1 -C "$source"
  fi

  say "Deploying the control app"
  label=penpal-$(date +%s)
  image=registry.fly.io/$app:$label
  (cd "$source" && "$fly" deploy -a "$app" --config fly.toml --remote-only --ha=false --yes --image-label "$label")

  # `fly deploy` does not touch the ping Machine: it is not in fly.toml, which cannot hold a schedule.
  ping=$(machine_id ping)
  if [ "$ping" ]; then
    say "Updating the daily ping"
    # Until it has been started once, an updated Machine does not follow its schedule.
    # The run itself skips if another finished less than 12 hours ago.
    if ! { "$fly" machine update "$ping" -a "$app" --image "$image" --yes --skip-start &&
      "$fly" machine start "$ping" -a "$app"; }; then
      # Its host may be full. A Machine cannot move, so it is made again on another one.
      say "That did not work. Making the daily ping again"
      "$fly" machine destroy "$ping" -a "$app" --force
      ping=
    fi
  fi
  if [ -z "$ping" ]; then
    say "Creating the daily ping"
    "$fly" machine run -a "$app" --name ping --schedule daily --restart no \
      --vm-size shared-cpu-1x --vm-memory 256 "$image" -- python -m control ping ||
      die "The daily ping could not be made, so there is none now. Run the same command again."
  fi

  ping=$(machine_id ping)
  web=$("$fly" machine list -a "$app" -q | tr -d ' ' | grep -v -e "^$ping$" -e '^$' | head -n 1)
  say "Updating the pen pals' home, if there is one"
  state=$(on_web update)
  while printf %s "$state" | grep -q '"installing"'; do
    sleep 10
    state=$(on_web state)
  done
  printf '%s\n' "$state"
  # The exit code of `fly machine exec` says nothing about the command it ran.
  if ! printf %s "$state" | grep -Eq '"home": "(none|ready)"'; then
    die "The control app is updated, but the pen pals' home is not. Open https://$app.fly.dev/home to see why."
  fi

  say "Done. Open https://$app.fly.dev and sign in with your admin password."
}

main
