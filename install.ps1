[Console]::OutputEncoding=$OutputEncoding=[System.Text.UTF8Encoding]::new($false)
$ErrorActionPreference='Stop'
$installer=Join-Path $PSScriptRoot 'install.py'
if (Get-Command py.exe -ErrorAction SilentlyContinue) {
    & py.exe -3 -X utf8 $installer @args
} else {
    & python.exe -X utf8 $installer @args
}
if ($LASTEXITCODE) { throw 'Rongda installation failed' }
