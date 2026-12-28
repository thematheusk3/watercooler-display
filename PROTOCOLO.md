# Protocolo do display do WaterCooler (Jungle Leopard Display)

Obtido lendo o código do app oficial (`Jungle Leopard Display 1.0.87`, Electron,
`resources/app.asar` → `main/_baseClass/device.js` e `serialport.js`).

## Dispositivo

| Campo | Valor |
|---|---|
| Conexão | Porta serial USB (CDC), atualmente **COM4** |
| VID / PID | `33C3` / `7788` |
| Baud | 2.000.000 (DTR ligado) |
| Modelo (firmware) | `TXW818-ST7701S-5.5inch-hor` |
| Resolução | **960 × 480** (horizontal), `angle: 0` |
| Versão firmware | `3.1` |
| UID | número de série do aparelho (12 dígitos) |

Só um programa por vez consegue abrir a porta: o app oficial precisa estar fechado.

## Pacote de comando

```
55 AA | len_lo len_hi | key | payload... | sum_lo sum_hi
```

- `len` = tamanho do payload + 7 (cabeçalho + key + checksum)
- `sum` = soma de todos os bytes anteriores, `& 0xFFFF`, little-endian
- A resposta usa o mesmo formato; `bytes[5:-2]` costuma ser JSON UTF-8.

## Comandos conhecidos

| key | Nome | Payload | Resposta |
|---|---|---|---|
| `0x06` | getDeviceInfo | — | JSON (`uid`, `width`, `height`, `brightness`, `model`, `version`, `angle`…) |
| `0x11` | entrar em modo ao vivo / keep-alive | — | não espera; o app reenvia a cada 1,5 s |
| `0x03` | brilho | `[0..100]` | confirma, mas **não muda nada visível** neste modelo. O app oficial sempre manda 100 e escurece a própria imagem |
| `0x01` | reiniciar | — | |
| `0x21` | fechar (firmware ≥ 3.1) | — | |
| `0x14` | ação antes de desligar a tela | `[a, b]` | |
| `0x15` | timeout de movimento (fw ≥ 2.8) | `[a, b]` | |
| `0x26` | timeout de reprodução ao vivo (fw ≥ 4.1) | `[s]` | |
| `0x20` | setRegion | string UTF-8 | |
| `0x0C` | OTA (atualização de firmware) | — | **não usar** |

## Sequência de conexão (testada e funcionando)

Igual à do app oficial (`%APPDATA%\Jungle_Leopard_Display\logs\main.log`):

1. Abrir a porta (2 Mbaud).
2. "Limpar": enviar bytes crus `FF D9 FF D9`, depois `00 00 00 00`.
3. Esperar ~200 ms, enviar `key 0x06` e ler o JSON de info.
4. `key 0x15 [0, 3]` (setMotionTimeout); responde `55 AA 08 00 15 00 …` (status 0).
5. `key 0x03 [100]` (brilho).
6. `key 0x11` para entrar em modo ao vivo. **Esperar a confirmação e ~300 ms
   antes do primeiro quadro.** Mandar quadros logo em seguida não mostrou nada.
7. Enviar quadros; repetir `key 0x11` a cada ~1,5 s como keep-alive. Ler e
   descartar as confirmações que chegam (`55 AA 08 00 <key> 00 <sum>`).
8. Para parar: bytes crus `FF D9 FF D9`.

Todo comando é confirmado com `55 AA 08 00 <key> <status> <sum16>`, e status 0 = ok.
Os quadros de imagem não recebem confirmação.

Ao sair pela bandeja, o app oficial manda `key 0x14 [0, 0]`, que **apaga a tela**.
Os passos 4 a 6 a acendem de novo.

## Quadro de imagem (modo ao vivo)

Imagem JPEG em 960×480. Para firmware > 2.8:

```
size (uint32 LE) | JPEG bytes | sum16 LE de (size + JPEG)
```

(firmware ≤ 2.8 recebe o JPEG cru). O app limita o JPEG a ~80 KB
(baixando a qualidade de 2 em 2 até caber) e envia a ~30 fps.
