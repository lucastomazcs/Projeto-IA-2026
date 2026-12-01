$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
& $compiler /nologo /target:exe "/out:$projectRoot\Precifica.exe" "$PSScriptRoot\Precifica.cs"
if ($LASTEXITCODE -ne 0) { throw 'Falha ao compilar o iniciador.' }
Write-Output "Executável criado: $projectRoot\Precifica.exe"
