# WaterCooler Display

App leve para o display do water cooler **Jungle Leopard Pro Flow 240** (tela de **5,5 polegadas, 960×480**), com editor visual no navegador.

> **Testado somente no Arch Linux**, com esse modelo. Há suporte a Windows no código, mas a versão atual não foi testada nele, nem em outras distribuições ou modelos.

Projeto independente, sem vínculo com a Jungle Leopard.

Substitui o Jungle Leopard Display. Detalhes do protocolo em [PROTOCOLO.md](PROTOCOLO.md).

![Temas](docs/temas.jpg)

## Usar no Windows

```bash
.venv/Scripts/pythonw.exe run_watercooler.pyw
```

Clique duas vezes no ícone da bandeja (ou use o menu **Abrir editor**) para abrir o editor no navegador.
O menu também tem: próxima tela, brilho, pausar, iniciar com o Windows, pasta de configuração e sair.

## Linux

Instale com `./linux/instalar.sh`. Roda como serviço do usuário, sem bandeja. O editor abre pelo atalho
**WaterCooler Display** do menu ou com `.venv/bin/python -m watercooler --open`.

```bash
systemctl --user restart watercooler        # reiniciar
journalctl --user -u watercooler -f         # log
```

Configuração em `~/.config/WaterCoolerDisplay/`. A porta do editor é a 8960. A temperatura da CPU vem do
hwmon; o consumo da CPU só aparece
depois de `sudo ./linux/liberar-consumo.sh`, que dá ao seu grupo a leitura do contador de energia do kernel.

Para voltar ao monitor antigo: `systemctl --user disable --now watercooler && systemctl --user enable --now proflow`.

## Temas e modo jogo

- `scenes.py`: cenas em estilo anime desenhadas por código. `themes.py`: paleta e disposição de cada tema.
- `games.py`: a cada 3 s procura o processo `SteamLaunch AppId=N` (ou os programas cadastrados no editor) e monta
  a tela com a arte e o logo de `appcache/librarycache` da Steam. As cores saem da própria arte.
- Prioridade: tela aberta no editor, jogo em execução, rotação normal.
- Fontes em `static/fonts` (Chakra Petch, Rajdhani, M PLUS Rounded 1c), todas sob a licença SIL OFL 1.1.

## Editor

- **Telas:** crie quantas quiser e reordene, duplique, ative ou desative cada uma.
  Na aba **Rotação** você escolhe quais entram na troca automática, o tempo e a ordem (em sequência ou aleatória, sem repetir até todas aparecerem).
  - *Sensores:* cards de CPU, GPU, memória, rede e relógio. Cada card pode ser ligado ou desligado.
  - *Relógio:* relógio grande, com temperaturas opcionais.
  - *Só mídia:* só o fundo.
- **Fundo:** gradiente, cor, imagem (PNG/JPG/WebP/BMP), GIF animado ou vídeo (MP4/MKV/WebM/MOV/AVI).
  Tem encaixe (preencher/caber/esticar), escurecer e desfoque.
- **Estilo:** fonte (Chakra Petch, Rajdhani, M PLUS Rounded), opacidade dos cards e cores
  de cada elemento.
- **Prévia ao vivo:** mostra exatamente o que vai para o display. Enquanto o editor está aberto,
  o display mostra a tela selecionada; desmarque a opção para seguir a rotação.

As mudanças aparecem no display na hora, mas só ficam gravadas ao clicar em **Salvar**. Fechar o editor sem salvar volta ao que estava. **Salvar como nova** mantém a tela original. O editor também funciona no celular. Os arquivos enviados ficam em `%APPDATA%\WaterCoolerDisplay\media`.

O editor só aceita conexões do próprio PC (`127.0.0.1`) e exige a senha, que é o campo `token` de `editor.json` na pasta de configuração (mínimo de 6 caracteres; pare o app antes de trocar). O atalho já entra com ela. Dez senhas erradas bloqueiam o aparelho por 15 minutos. Com `--rede`, atende também a rede de casa e o Tailscale, sempre com a senha; o tráfego é HTTP, então use só em redes de confiança.
A porta padrão é a 8765; se estiver ocupada, o app usa outra livre.

## Requisitos

- O **Jungle Leopard Display precisa estar fechado**, porque só um programa por vez usa a porta.
  Ele inicia pela tarefa agendada `Jungle_Leopard_Display`.
- A temperatura, o consumo e o clock da CPU vêm do **LibreHardwareMonitor** rodando com
  *Options → Remote Web Server* ligado (porta 8085). Sem ele, esses campos mostram "—".
- Configuração e log ficam em `%APPDATA%\WaterCoolerDisplay\` (`config.json`, `app.log`).

## Linha de comando

```bash
.venv/Scripts/python.exe -m watercooler --console
.venv/Scripts/python.exe -m watercooler --preview painel.png
.venv/Scripts/python.exe -m watercooler --port 9000
```

## Instalar dependências

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt
```

## Estrutura

| Arquivo | Função |
|---|---|
| `watercooler/device.py` | Protocolo serial do display |
| `watercooler/sensors.py` | CPU/GPU/RAM/rede (psutil, NVML, LibreHardwareMonitor) |
| `watercooler/config.py` | Configuração, telas e validação |
| `watercooler/backgrounds.py` | Fundos: gradiente, cor, imagem, GIF, vídeo (PyAV) |
| `watercooler/dashboard.py` | Camadas de informação (sensores, relógio) |
| `watercooler/compositor.py` | Junta fundo e camada, troca telas |
| `watercooler/web.py`, `static/index.html` | Editor local |
| `watercooler/app.py` | Laço do display e bandeja |
