#!/usr/bin/env bash
set -euo pipefail
chown -R kansovcs:kansovcs /tmp/imp-kanso /tmp/imp-ports
sudo -u kansovcs bash -c 'cd /opt/kansovcs && set -a && source .env && set +a && PYTHONPATH=. .venv/bin/python deploy/import_vps_repos.py'
rm -rf /tmp/kanso.bundle /tmp/kansoports.bundle /tmp/imp-kanso /tmp/imp-ports
