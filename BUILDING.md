# Build moderno do firmware (sem Arduino IDE 1.8.19 manual)

## Resumo

Antes: instalar Arduino IDE 1.8.19 + Boards 1.6.21, renomear na mão a pasta
`cores/arduino` em `AppData/Local/Arduino15/...`, copiar o core modificado e
restaurar 4 arquivos na mão.

Agora: **um comando**, multiplataforma (Windows/Linux/macOS), tudo pinado e
isolado na pasta local `.tools/` do projeto (nada é instalado no sistema):

```bash
python tools/build.py setup     # baixa arduino-cli pinado + core arduino:avr@1.6.21 e aplica o overlay do core FFB legado
python tools/build.py build     # compila as variantes Leonardo da versão em .github/versions-to-build.txt
python tools/build.py all       # setup + build
python tools/build.py all --promicro --zip build.zip   # + ProMicro e zip final
```

Windows (PowerShell):

```powershell
.\tools\build.ps1 all
.\tools\build.ps1 build --only v250,v250x   # só variantes específicas
```

Requisitos: Python 3.10+ e internet (só no primeiro `setup`). O `arduino-cli`
(1.6.0) e o core `arduino:avr@1.6.21` são baixados para `.tools/`.

## Como funciona

- `tools/build.py` gera `.tools/arduino-cli.yaml` apontando `data/downloads/user`
  para `.tools/` — nenhuma mutação na instalação global do Arduino.
- O overlay do core: a cópia local de `cores/arduino` em `.tools/` é substituída
  pelo core FFB legado vendorizado em `arduino-1.8.5/hardware/arduino/cores/arduino`,
  restaurando `IPAddress.cpp/.h` e `new.cpp/.h` do 1.6.21 (guardados em
  `tools/core-compat/`).
- Bibliotecas vendorizadas são usadas no lugar via `--libraries arduino-1.8.5/libraries`.
- Variantes: as letras do nome do HEX (ex.: `v250dwfx`) viram flags `-D`
  (`-DUSE_AS5600 -DNO_QUADRATURE_ENCODER ...`) passadas ao compilador.
  Os defines desligáveis padrão do `Config.h` usam guardas `NO_*`
  (`NO_QUADRATURE_ENCODER`, `NO_EEPROM`) porque um `-U` seria anulado pelo
  `#define` padrão do arquivo.
  `Config.h` **não é mais reescrito** durante o build (acabou o risco de ficar
  com o arquivo trocado se o build for interrompido). Para isso, os 3 defines
  ligados por padrão (`USE_CONFIGCDC`, `USE_QUADRATURE_ENCODER`, `USE_EEPROM`)
  foram protegidos com `#ifndef` em `Config.h`.
- Saída: HEX gravado nas pastas existentes `brWheel_my/leonardo hex/fw_v250/`
  (e `promicro hex/` com `--promicro`), igual ao fluxo anterior. Artefatos
  intermediários em `build/`, toolchain em `.tools/` (ambos no `.gitignore`).
- CI (`.github/workflows/build-hex.yml`): roda o mesmo comando em
  `windows-latest` + `ubuntu-latest`; o job Windows commita os HEX rebuildados
  em push na branch padrão, como antes.

## Por que o core/toolchain antigos continuam pinados

O `HID.cpp`/`USBCore.cpp` de FFB usa a API antiga do core AVR e foi feito para
o avr-gcc 4.9.2 do `arduino:avr@1.6.21`. Ele **não compila** no core atual
(1.8.x, ex.: via PlatformIO) sem portar a camada USB/HID — testado: o PlatformIO
também não concatena os vários `.ino` do sketch como o builder do Arduino faz.
Modernizar o build (reprodutível, isolado, um comando, CI multiplataforma) foi
o escopo desta atualização; portar o core HID é um projeto separado.

## Variantes com overflow de flash (pré-existente)

Três variantes Leonardo excedem os 28672 bytes com o código atual e falham em
qualquer método de build (verificado: gerar `v250fxl` editando `Config.h` à mão
— método antigo — produz os mesmos 28674 bytes): `v250fxl` (+2 bytes),
`v250hfxnl` e `v250zhfxnl`. Os HEX commitados dessas três são de builds
anteriores, quando o código cabia. O script sai com código 1 nesses casos
(mas gera o zip com as demais); para corrigir, é preciso reduzir código nas
combinações load cell + XY shifter (ex.: revisar `Inputs.ino`/`pwm.ino`) ou
descontinuar essas variantes — fora do escopo da modernização do build.

## Arquitetura do sistema

O projeto tem três camadas que se comunicam assim (fluxo de dados em tempo real):

```text
Jogo (DirectInput / HID FFB)
   │  USB HID: efeitos FFB chegam, eixos/botões saem (500 Hz no firmware)
   ▼
Arduino Leonardo/Micro/ProMicro (ATmega32U4) — firmware brWheel_my (fw-v250)
   │  ├─ Encoder do volante (óptico em quadratura, AS5600 magnético ou potenciômetro)
   │  ├─ Pedais analógicos (acelerador/freio/embreagem/freio de mão, load cell HX711 opcional)
   │  ├─ Botões (diretos, matriz 4×4, shift registers ou button box Nano)
   │  ├─ Câmbio H XY analógico (opcional)
   │  └─ Saída de força: PWM 16 bits (4 canais em 2 eixos) ou DAC MCP4725 12 bits
   │  USB CDC (porta serial virtual, 115200 baud na GUI)
   ▼
Interface de configuração (Arduino-FFB-gui: web, app Rust/Tauri ou Processing)
   └─ Lê/escreve parâmetros pelo protocolo RS232 abaixo; persiste na EEPROM
```

Pontos importantes:

- **HID FFB é a interface com o jogo.** O descritor USB/HID vem do core modificado
  (`HID.cpp`/`USBCore.cpp`/`ffb.h` em `arduino-1.8.5/hardware/.../cores/arduino`,
  com cópias no sketch). Efeitos DirectInput de 16 bits são suportados (exceto efeito
  customizado); envelope, bloco condicional, delay, duração, deadband e direção idem.
- **Serial (CDC) é a interface de configuração.** Loop principal de FFB roda a
  500 Hz (2 ms); a configuração roda a cada 10 ms (`CONFIG_SERIAL_PERIOD`).
- **Persistência:** ao ligar, o firmware carrega os parâmetros da EEPROM; o comando
  `A` grava o estado atual (exceto PWM/DAC, que o comando `W` grava na hora).
  Variante com letra `p` não tem EEPROM: tudo volta ao padrão de fábrica a cada boot.
- **Fontes da verdade no código:** `brWheel_my/Config.h` (opções/pinos/EEPROM),
  `ConfigHID.*` (descritor), `ffb_pro.*`/`ffb.*` (cálculo de efeitos), `Inputs.ino`
  (eixos/botões/câmbio), `pwm.ino` (saída), `SerialInterface.ino` (protocolo abaixo).

## Protocolo RS232 (interface de configuração)

Resumo operacional — referência completa em
`brWheel_my/docs/RS232 commands info.txt`. Comandos são case-insensíveis,
terminados em CR (13); respostas terminam em CR+LF. A interface web/Rust e a
Processing usam exatamente este protocolo.

**Leitura completa (`U`)** — 16 campos separados por espaço, nesta ordem:
rotação (°), ganho geral, damper, friction, constant, periodic, spring, inertia,
auto-centering, end-stop (% cada), torque mínimo (×0,1%), freio/balanceamento,
byte de efeitos desktop, passos PWM, CPR, byte PWM/DAC.
Exemplo: `1080 100 50 50 100 100 100 50 70 0 0 45 1 500 2400 9`

| Comando | Função | Faixa / nota |
|---|---|---|
| `V` | Versão do firmware (ex.: `fw-v250x`) | Letras = opções da variante |
| `S` | Estado do encoder | 0 não calibrado/sem Z • 1 calibrado • 2 erro |
| `U` | Leitura completa (acima) | — |
| `G <n>` | Ângulo de rotação | 30–1800° |
| `O <n>` | CPR do encoder | 4–600000 |
| `FG FC FD FF FS FM FI FA FB <n>` | Ganhos geral/constant/damper/friction/periodic/spring/inertia/auto-centering/end-stop | 0–200% |
| `FJ <n>` | Torque mínimo | 0–200 (= 0,0–20,0%) |
| `B <n>` | Pressão do freio (load cell) ou balanceamento PWM L/R | 1–255 (128 = centro no balanceamento) |
| `E <n>` | Byte efeitos desktop | bit0 auto-centering, bit1 damper, bit2 inertia, bit3 friction, bit4 monitor FFB, bits5–7 eixo FFB (opção `x`) |
| `W <n>` | Byte PWM/DAC | Grava na EEPROM já; **exige reiniciar o Arduino** |
| `A` | Salvar tudo (exceto PWM) na EEPROM | Resposta `1` |
| `C` | Definir posição atual como centro 0° | Efeito imediato |
| `Z` | Zerar offset Z-index | Só variante `z` |
| `R` | Recalibrar encoder | Com `z`: busca pulso Z; sem `z`: **gira até o batente mecânico** |
| `P` | Recalibrar pedais (autocalibração) | Não altera o fator da load cell |
| `HA..HE <n>` | Limites do câmbio XY | 0–1023 (só opção `f`) |
| `HF <n>` | Config. do câmbio XY | bit0 ré invertida, bit1 8 marchas, bit2 X invertido, bit3 Y invertido |
| `HG` / `HR` | Ler config+limites / posição XY do câmbio | `cfg a b c d e` / `x y` |
| `YA..YH <n>` | Limites manuais de pedais | 0–1023 padrão, 2047 com `s`, 4095 com `i` |
| `YR` | Ler limites de pedais | 8 valores `a..h` |

Byte PWM (`W`, sem DAC): bit0 tipo (0 fast / 1 phase-correct), bit1 direção
habilitada, bits2–5 índice de frequência (0–12), bit6 modo 0-50-100.
Modo = (bit6,bit1): `00` pwm±, `01` pwm+dir, `10` pwm0-50-100, `11` RCM
(RCM só aceita frequências ≤ 500 Hz). Com DAC (`g`): bit7 ligado, bits6–5 modo
(`00` dac±, `01` dac0-50-100, `10` dac+dir).

Monitor FFB: com o bit4 do comando `E` ligado, o firmware imprime o sinal de
force (inteiros, um por linha; dois valores em variante 2 eixos) na mesma
serial — a interface web usa isso para o medidor de força aplicada.

## Escolhendo a variante de firmware

O nome do HEX é a versão (`v250`) + letras de opção. Ex.: `v250dwfx` = sem
encoder óptico (`d`), encoder magnético AS5600 (`w`), câmbio XY (`f`) e eixo
FFB selecionável (`x`). Regras práticas:

- **Encoder:** padrão = óptico em quadratura (sem letra). Com AS5600 use `w`
  (ele desliga a quadratura); `d` sozinho = sem encoder óptico (potenciômetro
  no eixo). `z` adiciona o canal Z-index (incompatível com `s`/`g`/`w` — I2C).
- **Saída de força:** padrão PWM. Com DAC MCP4725 use `g` (2 canais se `b`).
  Dois eixos físicos de FFB: letra `b` (exige `x` para o 2º eixo analógico e é
  incompatível com load cell).
- **Pedais:** padrão calibração manual (`YA–YH`). `a` = autocalibração.
  `s` = ADC ADS1015 (limites até 2047); `i` = média de 4 amostras (até 4095);
  `s` e `i` são mutuamente exclusivos. `l` = load cell HX711 no freio (eixo Y);
  `k` = eixo combinado gás/freio (se Y livre).
- **Botões/câmbio:** `t` matriz 4×4 (16), `n` button box Nano (16), `r` shift
  registers SN74ALS166N (24), `h` hat switch (usa os 4 primeiros), `f` câmbio
  H XY (ocupa A4/A5 no Leonardo e troca o mapa de botões 1/2), `e` dois botões
  extras em A2/A3 (perde embreagem/freio de mão), `c` botão de recentralizar
  no D2 (só sem quadratura).
- **Placa:** Leonardo/Micro = pinout padrão; ProMicro = sufixo `m` nos HEX de
  `promicro hex/` (build com `--promicro`).
- Nem toda combinação cabe nos 32 KB do ATmega32U4 — a lista oficial de
  variantes montadas está em `brWheel_my/leonardo hex/fw_v250/`; para uma
  combinação nova, gere com `tools/build.py build --only <nome>` após adicionar
  o HEX esperado à pasta (o script deriva as opções do nome do arquivo).

## Upload para a placa

Use o `arduino-cli` baixado em `.tools/` ou o XLoader (pasta `XLoader/`):

```bash
.tools/arduino-cli --config-file .tools/arduino-cli.yaml upload -p COMx --fqbn arduino:avr:leonardo brWheel_my
```

Ou grave o `.hex` desejado com o XLoader a 57600 baud (ATmega32U4), como no README.
