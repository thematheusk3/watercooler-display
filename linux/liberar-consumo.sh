#!/usr/bin/env bash
# Deixa o grupo do seu usuário ler o consumo da CPU, agora e a cada boot. Uso: sudo ./linux/liberar-consumo.sh
# O kernel restringe essa leitura porque, em teoria, ela permite inferir dados de outros programas.
# Para desfazer: sudo rm /etc/tmpfiles.d/watercooler-consumo.conf e reiniciar o PC.
set -euo pipefail
[ "$(id -u)" = 0 ] && [ -n "${SUDO_USER:-}" ] || { echo "Rode com sudo, a partir do seu usuário."; exit 1; }
arquivo=/sys/devices/virtual/powercap/intel-rapl/intel-rapl:0/energy_uj
[ -e "$arquivo" ] || { echo "Este PC não tem o contador em $arquivo"; exit 1; }
echo "z $arquivo 0440 root $(id -gn "$SUDO_USER") -" > /etc/tmpfiles.d/watercooler-consumo.conf
systemd-tmpfiles --create /etc/tmpfiles.d/watercooler-consumo.conf
ls -l "$arquivo"
