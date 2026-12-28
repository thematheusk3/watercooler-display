#!/usr/bin/env bash
# Instala o serviço do usuário e o atalho do editor, apontando para esta pasta.
set -euo pipefail
dir="$(cd "$(dirname "$0")/.." && pwd)"
[ -x "$dir/.venv/bin/python" ] || { python3 -m venv "$dir/.venv" && "$dir/.venv/bin/pip" install -r "$dir/requirements.txt"; }
mkdir -p ~/.config/systemd/user ~/.local/share/applications
sed "s#@DIR@#$dir#g" "$dir/linux/watercooler.service" > ~/.config/systemd/user/watercooler.service
sed "s#@DIR@#$dir#g" "$dir/linux/watercooler-editor.desktop" > ~/.local/share/applications/watercooler-editor.desktop
systemctl --user daemon-reload
systemctl --user enable watercooler.service
systemctl --user restart watercooler.service
echo "Pronto. Abra o editor pelo atalho WaterCooler Display no menu."
