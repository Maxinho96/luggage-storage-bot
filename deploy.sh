#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -ne 0 ]; then
    printf 'Usage: %s\n' "$0" >&2
    exit 2
fi

target=dietpi@DietPi.local
repo_dir=/home/dietpi/luggage-storage-bot

if [ ! -f .env ]; then
    printf 'Error: .env was not found in the current directory.\n' >&2
    exit 1
fi

ssh "$target" 'bash -s' <<'REMOTE'
set -euo pipefail

repo_dir=/home/dietpi/luggage-storage-bot
repo_url=https://github.com/Maxinho96/luggage-storage-bot.git

if [ -d "$repo_dir" ]; then
    if [ ! -d "$repo_dir/.git" ]; then
        printf 'Error: %s exists but is not a Git repository.\n' "$repo_dir" >&2
        exit 1
    fi

    cd "$repo_dir"
    remote=origin
else
    remote=$repo_url
fi

if ! branch=$(git ls-remote --symref "$remote" HEAD |
    sed -n 's|^ref: refs/heads/\([^[:space:]]*\).*|\1|p'); then
    printf 'Error: unable to query the default branch for %s.\n' "$remote" >&2
    exit 1
fi
if [ -z "$branch" ]; then
    printf 'Error: unable to determine the default branch for %s.\n' "$remote" >&2
    exit 1
fi
printf 'Deploying remote default branch: %s\n' "$branch"

if [ -d "$repo_dir" ]; then
    git fetch "$remote" "$branch"
    if git show-ref --verify --quiet "refs/heads/$branch"; then
        git checkout "$branch"
    else
        git checkout --track -b "$branch" "$remote/$branch"
    fi
    git pull --ff-only "$remote" "$branch"
else
    git clone --branch "$branch" "$repo_url" "$repo_dir"
    cd "$repo_dir"
fi

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
if command -v uv >/dev/null 2>&1; then
    uv self update
else
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH"
fi

make install
REMOTE

ssh "$target" "umask 077 && cat > '$repo_dir/.env'" < .env

ssh -t "$target" \
    "chmod 600 '$repo_dir/.env' &&
     sudo -v &&
     sudo install -D -m 755 '$repo_dir/dietpi-autostart.sh' \
         /var/lib/dietpi/dietpi-autostart/custom.sh &&
     sudo reboot"
