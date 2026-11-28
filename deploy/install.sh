#!/usr/bin/env bash
# Instalacja / aktualizacja na Debianie 13 (LXC). Uruchamiać jako root z katalogu /opt/invoice.
set -euo pipefail
cd /opt/invoice

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  python3-venv libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core >/dev/null

id invoice >/dev/null 2>&1 || useradd --system --home /opt/invoice --shell /usr/sbin/nologin invoice
mkdir -p data
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s|^INVOICE_SECRET_KEY=.*|INVOICE_SECRET_KEY=$(.venv/bin/python -m app.cli gen-secret)|" .env
  echo ">> Utworzono .env — ustaw INVOICE_ADMIN_PASSWORD_HASH (python -m app.cli hash-password)"
fi
chmod 600 .env
chown -R invoice:invoice data .env

install -m 644 deploy/invoice.service /etc/systemd/system/invoice.service
systemctl daemon-reload
systemctl enable --now invoice
systemctl restart invoice
sleep 2
systemctl --no-pager --lines=5 status invoice || true
