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

## Upload para a placa

Use o `arduino-cli` baixado em `.tools/` ou o XLoader (pasta `XLoader/`):

```bash
.tools/arduino-cli --config-file .tools/arduino-cli.yaml upload -p COMx --fqbn arduino:avr:leonardo brWheel_my
```

Ou grave o `.hex` desejado com o XLoader a 57600 baud (ATmega32U4), como no README.
