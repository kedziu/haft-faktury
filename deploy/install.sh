#!/usr/bin/env bash
# Instalacja / aktualizacja na Debianie 13 (LXC). Uruchamiać jako root z katalogu /opt/invoice.
set -euo pipefail
cd /opt/invoice

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  python3-venv libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fontconfig fonts-dejavu-core >/dev/null

id invoice >/dev/null 2>&1 || useradd --system --home /opt/invoice --shell /usr/sbin/nologin invoice
mkdir -p data
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

if [ ! -f .env ]; then
  cp .env.example .env
  .venv/bin/python -c "from app.cli import set_env_var; from secrets import token_urlsafe; set_env_var('INVOICE_SECRET_KEY', token_urlsafe(48))"
  echo ">> Utworzono .env — ustaw hasło: .venv/bin/python -m app.cli init-admin --out /root/invoice-admin.pw"
fi
chmod 600 .env
chown -R invoice:invoice data .env

install -m 644 deploy/invoice.service /etc/systemd/system/invoice.service
ln -sf /opt/invoice/deploy/update-all.sh /usr/local/bin/vault-update   # jedna komenda dla wszystkich trzech aplikacji
systemctl daemon-reload
systemctl enable --now invoice
systemctl restart invoice
sleep 2
systemctl --no-pager --lines=5 status invoice || true
