#!/usr/bin/env bash
set -euo pipefail
sudo -u kansovcs bash -c 'cd /opt/kansovcs && set -a && source .env && set +a && export PYTHONIOENCODING=utf-8 && PYTHONPATH=. .venv/bin/python deploy/sync_github_repos.py && PYTHONPATH=. .venv/bin/python deploy/generate_devlog.py'
