"""Inicia o WaterCooler Display sem janela de console (usado também no "Iniciar com o Windows")."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from watercooler.app import main  # noqa: E402

main()
