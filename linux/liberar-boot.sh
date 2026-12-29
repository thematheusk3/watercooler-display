#!/bin/bash
# Uso: sudo bash linux/liberar-boot.sh
# 1) Põe o usuário no grupo da porta serial (uucp), para o display acender antes
#    do login. Só com "uaccess" a permissão chega apenas quando alguém entra.
# 2) Liga o Num Lock na tela de login (SDDM).
set -euo pipefail
[ "$(id -u)" = 0 ] || { echo "Rode com sudo."; exit 1; }
DONO="${SUDO_USER:-}"
[ -n "$DONO" ] && [ "$DONO" != root ] || { echo "Rode com sudo a partir do seu usuário."; exit 1; }

usermod -aG uucp "$DONO"

mkdir -p /etc/sddm.conf.d
printf '[General]\nNumlock=on\n' > /etc/sddm.conf.d/numlock.conf

id "$DONO"
cat /etc/sddm.conf.d/numlock.conf
echo "Pronto. Reinicie o PC para valer."
