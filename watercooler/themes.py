"""Temas prontos: cena + paleta + disposição dos painéis."""

_BASE = {"text": "#f8fafc", "card_opacity": .62, "font": "Chakra Petch"}


def _theme(id_, name, desc, scene, side="right", layout="side", **style):
    return {"id": id_, "name": name, "desc": desc, "scene": scene, "side": side, "layout": layout,
            "style": {**_BASE, **style}}


THEMES = [
    _theme("sunset", "Pôr do sol", "Fim de tarde à beira-mar", "sunset", muted="#e6cfe0", card="#1f1238",
           cpu_accent="#ffb27a", gpu_accent="#ff8fb4", ram_accent="#ffd98f", net_down="#c9a7ff", net_up="#ffb27a"),
    _theme("sakura", "Noite de sakura", "Torii, lua cheia e pétalas", "sakura", muted="#cfc6ea", card="#100e30",
           font="M PLUS Rounded", cpu_accent="#ffa6cb", gpu_accent="#a9b4ff", ram_accent="#ffd9c2",
           net_down="#a9b4ff", net_up="#ffa6cb"),
    _theme("neon", "Chuva neon", "Rua iluminada sob a chuva", "neon", muted="#bdb8e6", card="#090720", card_opacity=.8,
           cpu_accent="#2ee6ff", gpu_accent="#ff5fae", ram_accent="#ffd24d", net_down="#2ee6ff", net_up="#ff5fae"),
    _theme("summer", "Céu de verão", "Nuvem gigante e campo ao vento", "summer", muted="#cfe3f7", card="#0d2b52",
           font="M PLUS Rounded", card_opacity=.72, cpu_accent="#8fdcff", gpu_accent="#a6f08e",
           ram_accent="#ffe37a", net_down="#8fdcff", net_up="#ffc48a"),
    _theme("comet", "Cometa", "Céu estrelado sobre o vale", "comet", muted="#bcd0ee", card="#071233",
           font="Rajdhani", cpu_accent="#7fd8ff", gpu_accent="#ff9fd2", ram_accent="#ffd49a",
           net_down="#7fd8ff", net_up="#ff9fd2"),
]


def theme_screen(theme, duration=600):
    return {"name": theme["name"], "type": "dashboard", "enabled": True, "duration": duration,
            "layout": theme["layout"], "side": theme["side"],
            "background": {"type": "scene", "scene": theme["scene"], "dim": 0},
            "style": dict(theme["style"])}
