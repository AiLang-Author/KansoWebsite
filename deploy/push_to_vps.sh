#!/usr/bin/env bash
# Push local /home/bob/KansoOS_Wesbite to your Namecheap VPS.
# Usage:
#   bash deploy/push_to_vps.sh root@YOUR_VPS_IP
set -euo pipefail

TARGET="${1:-}"
if [ -z "$TARGET" ]; then
    echo "Usage: $0 <user@vps-ip>"
    exit 1
fi

SRC_DIR="$(cd "$(dirname "$0")/.." && pwd)"

rsync -avz --delete \
    --exclude='.git' \
    --exclude='.venv' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='.env' \
    --exclude='.kansovcs' \
    --exclude='objects' \
    --exclude='mirrors' \
    --exclude='gateways' \
    --exclude='static/depot' \
    "$SRC_DIR/" "$TARGET:/opt/kansovcs/"

echo "Synced to $TARGET:/opt/kansovcs/"
echo "If kansovcs is already installed, restart it with:"
echo "  ssh $TARGET 'systemctl restart kansovcs'"
