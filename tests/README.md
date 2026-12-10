# Tracker + security tests

Destructive: they truncate users and repositories. Run only against a throwaway DB.

```bash
# throwaway cluster
initdb -D /tmp/olytest -U postgres -A trust && pg_ctl -D /tmp/olytest -o "-p 5499 -k /tmp" start
psql -h /tmp -p 5499 -U postgres -c "CREATE ROLE olympus LOGIN PASSWORD 'testpw'" -c "CREATE DATABASE kansovcs OWNER olympus"
psql -h /tmp -p 5499 -U postgres -d kansovcs -c "CREATE EXTENSION pgcrypto"
for f in sql/0*.sql; do psql -h /tmp -p 5499 -U olympus -d kansovcs -q -f $f; done

export KANSOVCS_DESTRUCTIVE_TESTS=1 KANSOVCS_DB_HOST=/tmp KANSOVCS_DB_PORT=5499 \
       KANSOVCS_DB_PASS=testpw KANSOVCS_RELAY_ENABLED=0 KANSOVCS_OBJECTS_DIR=/tmp/olytest-objects
PYTHONPATH=. python tests/test_tracker.py
psql -h /tmp -p 5499 -U olympus -d kansovcs -c "SELECT repo_create_user('zeus','changeme','zeus',NULL,NULL)" -f sql/021_security.sql
PYTHONPATH=. python tests/test_security.py
PYTHONPATH=. python tests/test_credbox.py     # needs pg_dump on PATH
```
