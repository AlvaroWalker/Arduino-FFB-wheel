# Windows wrapper:  .\tools\build.ps1 all [--promicro] [--zip build.zip]
$ErrorActionPreference = "Stop"
python "$PSScriptRoot\build.py" @args
exit $LASTEXITCODE
