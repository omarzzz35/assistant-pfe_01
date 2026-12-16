# Indexe toute la bibliothèque : inventaire, lecture, puis vecteurs sur la carte graphique. Le chatbot peut rester ouvert.
# Usage : .\scripts\indexer.ps1              (reprend là où il s'était arrêté)
#         .\scripts\indexer.ps1 -Vecteurs    (seulement les vecteurs manquants)
param([switch]$Vecteurs, [string]$Carte = 'Vulkan0')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$conf = @{}
if (Test-Path .env) { Get-Content .env -Encoding UTF8 | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object { $k, $v = $_ -split '=', 2; $conf[$k.Trim([char]0xFEFF, ' ')] = $v.Trim(' "') } }
$python = Join-Path $root '.venv\Scripts\python.exe'
New-Item -ItemType Directory -Force logs | Out-Null

$dir = $conf['OLLAMA_DIR']
if (-not $dir) { $cmd = Get-Command ollama -ErrorAction SilentlyContinue; if ($cmd) { $dir = Split-Path $cmd.Source -Parent } }
$models = if ($dir -and (Test-Path "$dir\models")) { "$dir\models" } elseif ($env:OLLAMA_MODELS) { $env:OLLAMA_MODELS } else { "$HOME\.ollama\models" }
$server = "$dir\lib\ollama\llama-server.exe"; $vk = "$dir\lib\ollama\vulkan\ggml-vulkan.dll"
$manifest = "$models\manifests\registry.ollama.ai\library\bge-m3\latest"
$proc = $null
try {
    $pret = try { $null = Invoke-WebRequest 'http://127.0.0.1:8013/health' -UseBasicParsing -TimeoutSec 2; $true } catch { $false }
    if (-not $pret -and (Test-Path $server) -and (Test-Path $vk) -and (Test-Path $manifest)) {
        $layer = (Get-Content $manifest -Raw | ConvertFrom-Json).layers | Where-Object { $_.mediaType -like '*image.model' } | Select-Object -First 1
        $gguf = "$models\blobs\" + $layer.digest.Replace(':', '-')
        $env:GGML_BACKEND_PATH = $vk; $env:PATH = "$dir\lib\ollama;$dir\lib\ollama\vulkan;$env:PATH"
        $proc = Start-Process $server "-m `"$gguf`" --embedding --pooling cls --host 127.0.0.1 --port 8013 -c 8192 -np 4 -b 2048 -ub 2048 -ngl 99 --device $Carte" -WindowStyle Hidden -PassThru -RedirectStandardError logs\vecteurs.log -RedirectStandardOutput logs\vecteurs.out.log
        $null = $proc.Handle
        for ($i = 0; $i -lt 60 -and -not $proc.HasExited; $i++) { try { $null = Invoke-WebRequest 'http://127.0.0.1:8013/health' -UseBasicParsing -TimeoutSec 2; break } catch { Start-Sleep 1 } }
    }
    if (-not $pret -and (-not $proc -or $proc.HasExited)) { Write-Warning 'Serveur de vecteurs indisponible : Ollama prend le relais, plus lentement.' }
    if ($Vecteurs) { & $python -m app.ingest --vecteurs } else { & $python -m app.ingest }
} finally { if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id } }
