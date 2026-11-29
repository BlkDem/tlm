#!/usr/bin/env bash
# Выкладка TLM API на сервер FastPanel. Запускается из WSL (нужен ssh-доступ user1 с sudo).
#   bash deploy/deploy.sh   — код + зависимости + nginx + перезапуск
# Модели — отдельно: bash deploy/models.sh (сервер качает их сам).
set -euo pipefail
HOST=${HOST:-user1@fp.cloud28.umolab.ru}
APP=/var/www/fastuser/data/tlm-api
SITE=/var/www/fastuser/data/www/api.tlm.umolab.ru
SRC=$(cd "$(dirname "$0")/.." && pwd)
STAGE=/tmp/tlm-api-stage

ssh "$HOST" "mkdir -p $STAGE"
rsync -az --delete --exclude models --exclude .git --exclude tests --exclude tools --exclude '__pycache__' \
  --exclude config/keys.toml --exclude .watchdog.log --exclude '*.tar' "$SRC/" "$HOST:$STAGE/src/"

ssh "$HOST" "sudo bash -s" <<REMOTE
set -euo pipefail
free=\$(df -Pm / | awk 'NR==2{print \$4}')
echo "[server] free \${free} MB"
[ "\$free" -gt 1200 ] || { echo "STOP: мало места"; exit 3; }

mkdir -p $APP/config $APP/models
rsync -a --delete --exclude venv --exclude models --exclude config/keys.toml $STAGE/src/ $APP/
[ -s $APP/models/nllb-200-distilled-600M/model.bin ] || echo "warning: моделей нет — запустите deploy/models.sh"
[ -f $APP/config/keys.toml ] || printf '# ключи API: python -m app.keys new <имя> [rpm]\n[keys]\n' > $APP/config/keys.toml
chmod 640 $APP/config/keys.toml

if [ ! -x $APP/venv/bin/uvicorn ] || ! cmp -s $APP/requirements.txt $APP/venv/.requirements; then
  python3 -m venv $APP/venv
  PIP_NO_CACHE_DIR=1 $APP/venv/bin/pip install -q --upgrade pip
  PIP_NO_CACHE_DIR=1 $APP/venv/bin/pip install -q -r $APP/requirements.txt
  cp $APP/requirements.txt $APP/venv/.requirements
fi
chown -R fastuser:fastuser $APP
cp $APP/deploy/index.html $SITE/index.html && chown fastuser:fastuser $SITE/index.html

cp $APP/deploy/tlm-api.service /etc/systemd/system/tlm-api.service
cp $APP/deploy/nginx-limits.conf /etc/nginx/conf.d/tlm-api-limits.conf
cp $APP/deploy/nginx-site.includes /etc/nginx/fastpanel2-sites/fastuser/api.tlm.umolab.ru.includes
systemctl daemon-reload
systemctl enable -q tlm-api
systemctl restart tlm-api
nginx -t -q && systemctl reload nginx

for i in \$(seq 1 60); do curl -sf http://127.0.0.1:8790/v1/health >/dev/null && break; sleep 1; done
curl -s http://127.0.0.1:8790/v1/health; echo
rm -rf $STAGE
echo "[server] free \$(df -Pm / | awk 'NR==2{print \$4}') MB, service memory \$(( \$(systemctl show tlm-api -p MemoryCurrent --value) / 1048576 )) MB"
REMOTE
