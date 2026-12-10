#!/usr/bin/env bash
# Hardened Namecheap VPS setup for KansoOS + KansoVCS (Ubuntu 24.04 / Debian 12).
# Run on the VPS as root:
#   bash /opt/kansovcs/deploy/vps_setup.sh kansoos.org
set -euo pipefail

DOMAIN="${1:-}"
if [ -z "$DOMAIN" ]; then
    echo "Usage: $0 <your-domain.com>"
    exit 1
fi

if [ "$(id -u)" -ne 0 ]; then
    echo "Please run as root (or sudo)."
    exit 1
fi

INSTALL_DIR="/opt/kansovcs"
SERVICE_USER="kansovcs"
DB_NAME="kansovcs"
DB_USER="olympus"

echo "==> Waiting for any background apt/dpkg lock..."
while fuser /var/lib/dpkg/lock-frontend >/dev/null 2>&1; do sleep 3; done

echo "==> Installing system packages..."
apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
    postgresql postgresql-contrib python3-venv python3-pip git rsync ufw curl nginx certbot python3-certbot-nginx

echo "==> Creating non-root service user ($SERVICE_USER)..."
if ! id -u "$SERVICE_USER" >/dev/null 2>&1; then
    useradd --system --create-home --shell /bin/bash "$SERVICE_USER"
fi

echo "==> Preparing directories under $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"/{objects,mirrors,gateways,.kansovcs}
chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR"
chmod 0700 "$INSTALL_DIR/.kansovcs"

if [ ! -f "$INSTALL_DIR/.env" ]; then
    echo "==> Generating .env and PostgreSQL credentials..."
    DB_PASS=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
    CREDS_KEY=$(python3 -c "import secrets; print(secrets.token_hex(32))")
    printf '%s' "$CREDS_KEY" > "$INSTALL_DIR/.kansovcs/creds.key"
    chown "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR/.kansovcs/creds.key"
    chmod 0600 "$INSTALL_DIR/.kansovcs/creds.key"

    cat > "$INSTALL_DIR/.env" << EOF
KANSOVCS_DB_HOST=127.0.0.1
KANSOVCS_DB_PORT=5432
KANSOVCS_DB_NAME=$DB_NAME
KANSOVCS_DB_USER=$DB_USER
KANSOVCS_DB_PASS=$DB_PASS
KANSOVCS_COOKIE_SECURE=1
KANSOVCS_TRUST_FORWARDED_FOR=1
KANSOVCS_RELAY_ENABLED=0
KANSOVCS_OBJECTS_DIR=$INSTALL_DIR/objects
KANSOVCS_CREDS_KEY_FILE=$INSTALL_DIR/.kansovcs/creds.key
EOF
    chown "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR/.env"
    chmod 0600 "$INSTALL_DIR/.env"
else
    echo "==> Keeping existing $INSTALL_DIR/.env"
    # shellcheck disable=SC1090
    set -a; source "$INSTALL_DIR/.env"; set +a
    DB_PASS="${KANSOVCS_DB_PASS}"
fi

echo "==> Configuring PostgreSQL..."
systemctl enable --now postgresql
su - postgres -c "psql -tc \"SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'\" | grep -q 1 || psql -c \"CREATE ROLE $DB_USER LOGIN PASSWORD '$DB_PASS'\""
su - postgres -c "psql -tc \"SELECT 1 FROM pg_database WHERE datname='$DB_NAME'\" | grep -q 1 || psql -c \"CREATE DATABASE $DB_NAME OWNER $DB_USER\""
su - postgres -c "psql -d $DB_NAME -c 'CREATE EXTENSION IF NOT EXISTS pgcrypto'"

echo "==> Applying SQL migrations..."
for f in "$INSTALL_DIR"/sql/0*.sql; do
    PGPASSWORD="$DB_PASS" psql -h 127.0.0.1 -U "$DB_USER" -d "$DB_NAME" -q -f "$f"
done

echo "==> Setting up Python virtualenv..."
python3 -m venv "$INSTALL_DIR/.venv"
"$INSTALL_DIR/.venv/bin/pip" install --upgrade pip -q
"$INSTALL_DIR/.venv/bin/pip" install -q \
    fastapi "uvicorn[standard]" psycopg2-binary jinja2 python-multipart httpx cryptography pydantic websockets eval_type_backport
chown -R "$SERVICE_USER:$SERVICE_USER" "$INSTALL_DIR/.venv"

echo "==> Installing systemd service..."
sed -e "s|__USER__|$SERVICE_USER|g" \
    -e "s|__INSTALL_DIR__|$INSTALL_DIR|g" \
    -e "s|__BIND_HOST__|127.0.0.1|g" \
    -e "s|__APP_PORT__|8000|g" \
    "$INSTALL_DIR/systemd/kansovcs.service.template" > /etc/systemd/system/kansovcs.service
systemctl daemon-reload
systemctl enable --now kansovcs
systemctl restart kansovcs

echo "==> Configuring Nginx reverse proxy for $DOMAIN..."
cat > /etc/nginx/sites-available/kansovcs << EOF
server {
    listen 80;
    server_name $DOMAIN www.$DOMAIN;
    client_max_body_size 25M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
EOF
rm -f /etc/nginx/sites-enabled/default
ln -sf /etc/nginx/sites-available/kansovcs /etc/nginx/sites-enabled/kansovcs
nginx -t
systemctl enable --now nginx
systemctl reload nginx

echo "==> Requesting Let's Encrypt HTTPS certificate..."
certbot --nginx -d "$DOMAIN" -d "www.$DOMAIN" --non-interactive --agree-tos --register-unsafely-without-email --redirect || \
    echo "NOTE: Certbot could not issue TLS yet (DNS may still be propagating). Run: certbot --nginx -d $DOMAIN -d www.$DOMAIN"

echo "==> Configuring UFW firewall (22, 80, 443)..."
ufw allow 22/tcp >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null

echo ""
echo "Setup complete! Next steps:"
echo "  1. Create your Emperor (admin) account:"
echo "     sudo -u $SERVICE_USER bash -c 'cd $INSTALL_DIR && set -a && source .env && set +a && .venv/bin/python -c \"from kansovcs.core import db; c=db.connect(); db.create_user(c, \\\"zeus\\\", \\\"CHANGE_THIS_PASSWORD\\\", role=\\\"zeus\\\"); c.commit(); print(\\\"created\\\")\"'"
echo "  2. Back up $INSTALL_DIR/.kansovcs/creds.key off-server."
echo "  3. Visit https://$DOMAIN/"
