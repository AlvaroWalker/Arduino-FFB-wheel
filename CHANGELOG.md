# Changelog — Arduino-FFB-wheel

Formato baseado em [Keep a Changelog](https://keepachangelog.com/). Registra
as mudanças relevantes de cada envio ao repositório (fork
`AlvaroWalker/Arduino-FFB-wheel`); o histórico completo do firmware original
permanece em `brWheel_my/docs/fwChangeLog.txt`.

## [Não lançado]

### Adicionado
- `BUILDING.md`: arquitetura do sistema (HID FFB ↔ ATmega32U4 ↔ motor/pedais/
  botões; canal CDC de configuração), resumo completo do protocolo RS232
  (ordem dos campos do `U`, tabela de comandos e faixas, byte PWM/DAC,
  Monitor FFB), guia de escolha de variante por hardware e regras de EEPROM.
- `README.md`: seção *System documentation* ligando BUILDING.md e `docs/`.
- Este `CHANGELOG.md`.

## 2026-12-11 — Modernização do build

### Adicionado
- `tools/build.py` (+ wrappers PS1/SH): build reprodutível com arduino-cli
  pinado (1.6.0) e core `arduino:avr@1.6.21` instalados em `.tools/` local do
  projeto; overlay do core FFB legado aplicado só na cópia local, com os
  arquivos de compatibilidade 1.6.21 em `tools/core-compat/`.
- Variantes compiladas por flags `-D` (sem reescrever `Config.h`); guards
  `NO_QUADRATURE_ENCODER`/`NO_EEPROM` nos defines padrão.

### Alterado
- CI (`.github/workflows/build-hex.yml`): matrix Windows+Ubuntu executando o
  mesmo script local; `build_hex.py` mantido como shim de compatibilidade.

### Verificado
- 44/47 variantes Leonardo v250 compilam e reproduzem os HEX commitados
  (módulo CRLF); 3 variantes com overflow pré-existente de flash
  (`v250fxl`, `v250hfxnl`, `v250zhfxnl`) já estouravam no método antigo
  (mesmos 28674 bytes em `v250fxl`) — documentadas no BUILDING.md.
