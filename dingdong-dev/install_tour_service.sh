#!/usr/bin/env bash
set -euo pipefail
if [[ "$EUID" -ne 0 ]]; then
  echo "请运行 sudo bash install_tour_service.sh" >&2
  exit 1
fi
APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
RUN_USER="${SUDO_USER:-sunrise}"
RUN_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
[[ -n "$RUN_HOME" && -f "$APP_DIR/eye_config.json" && -f "$APP_DIR/dance_config.json" ]] || {
  echo "请先以普通用户运行 python3 prepare_tour.py --cache-voice --install-reference" >&2
  exit 1
}
[[ "$APP_DIR" != *'"'* && "$APP_DIR" != *'%'* && "$APP_DIR" != *$'\n'* ]] || exit 1
if systemctl cat dingdong.service >/dev/null 2>&1; then
  echo "停用旧 dingdong.service，避免同时占用相机和串口；保留旧服务文件。"
  systemctl disable --now dingdong.service
fi
if [[ -f /etc/systemd/system/dingdong-tour.service ]]; then
  cp -a /etc/systemd/system/dingdong-tour.service "/etc/systemd/system/dingdong-tour.service.bak.$(date +%Y%m%d-%H%M%S)"
fi
cat > /etc/systemd/system/dingdong-tour.service <<EOF
[Unit]
Description=DINGDONG remote Shanghai tour
Wants=network-online.target
After=network-online.target sound.target
StartLimitIntervalSec=0

[Service]
Type=simple
User=$RUN_USER
SupplementaryGroups=dialout video audio
WorkingDirectory=$APP_DIR
Environment="HOME=$RUN_HOME"
Environment="PYTHONUNBUFFERED=1"
ExecStart=/bin/bash "$APP_DIR/start_tour.sh"
Restart=on-failure
RestartSec=5
KillMode=control-group
KillSignal=SIGINT
TimeoutStopSec=15
UMask=0022

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now dingdong-tour.service
echo "已启用开机旅行服务。异常重启后回到等待你好，不会自动恢复舞蹈。"
echo "日志 sudo journalctl -u dingdong-tour -f -o cat"
