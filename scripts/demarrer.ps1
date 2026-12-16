# Démarre tout en local : Ollama, reranker (si son modèle est présent) et l'application web.
# Usage : .\scripts\demarrer.ps1            (ce PC seulement)
#         .\scripts\demarrer.ps1 -Reseau    (accessible aussi depuis les téléphones du même réseau)
param([switch]$Reseau, [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$conf = @{}
if (Test-Path .env) { Get-Content .env -Encoding UTF8 | Where-Object { $_ -match '^\s*[^#].*=' } | ForEach-Object { $k, $v = $_ -split '=', 2; $conf[$k.Trim([char]0xFEFF, ' ')] = $v.Trim(' "') } }
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { throw "Environnement Python absent. Suivez l'étape 1 du README." }
New-Item -ItemType Directory -Force logs | Out-Null

function Test-Url($url) { try { $null = Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 2; $true } catch { $false } }
function Wait-Url($url, $seconds) { for ($i = 0; $i -lt $seconds; $i++) { if (Test-Url $url) { return $true }; Start-Sleep 1 }; $false }

$ollamaDir = $conf['OLLAMA_DIR']
$ollama = if ($ollamaDir) { Join-Path $ollamaDir 'ollama.exe' } else { (Get-Command ollama -ErrorAction SilentlyContinue).Source }
if (-not $ollama -or -not (Test-Path $ollama)) { throw "Ollama introuvable. Installez-le ou indiquez OLLAMA_DIR dans .env." }
$lib = Join-Path (Split-Path $ollama -Parent) 'lib\ollama'

if (Test-Url 'http://127.0.0.1:11434/api/version') { Write-Host 'Ollama : déjà démarré' }
else {
    $env:OLLAMA_HOST = '127.0.0.1:11434'; $env:OLLAMA_NO_CLOUD = '1'; $env:OLLAMA_KEEP_ALIVE = '-1'; $env:OLLAMA_FLASH_ATTENTION = '1'; $env:OLLAMA_MAX_LOADED_MODELS = '2'
    $env:LLAMA_ARG_CACHE_RAM = '512'     # Mo de conversations gardées par le moteur ; par défaut, il prend jusqu'à 8 Go après quelques heures
    if ($ollamaDir -and (Test-Path "$ollamaDir\models")) { $env:OLLAMA_MODELS = "$ollamaDir\models" }
    # Mesuré sur GTX 1650 : Vulkan lit les extraits 3 fois plus vite que CUDA. BACKEND=cuda pour revenir à CUDA.
    if ($conf['BACKEND'] -ne 'cuda') { $env:OLLAMA_VULKAN = '1'; $env:OLLAMA_LLM_LIBRARY = 'vulkan'; $env:CUDA_VISIBLE_DEVICES = '-1' }
    Start-Process $ollama 'serve' -WindowStyle Hidden -RedirectStandardError logs\ollama.log -RedirectStandardOutput logs\ollama.out.log
    if (-not (Wait-Url 'http://127.0.0.1:11434/api/version' 60)) { throw 'Ollama ne démarre pas : voir logs\ollama.log' }
    Write-Host 'Ollama : démarré'
}

$gguf = Get-ChildItem models -Filter '*rerank*.gguf' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($gguf -and -not (Test-Url 'http://127.0.0.1:8012/health')) {
    $server = Join-Path $lib 'llama-server.exe'
    $vk = Join-Path $lib 'vulkan\ggml-vulkan.dll'
    if (Test-Path $vk) { $env:GGML_BACKEND_PATH = $vk; $env:PATH = "$lib;$(Split-Path $vk -Parent);$env:PATH" }
    $ngl = if ($conf['RERANK_GPU_LAYERS']) { $conf['RERANK_GPU_LAYERS'] } else { '99' }
    Start-Process $server "-m `"$($gguf.FullName)`" --rerank --host 127.0.0.1 --port 8012 -c 6144 -b 1024 -ub 1024 -np 8 -ngl $ngl" -WindowStyle Hidden -RedirectStandardError logs\reranker.log -RedirectStandardOutput logs\reranker.out.log
    if (Wait-Url 'http://127.0.0.1:8012/health' 60) { Write-Host 'Reranker : démarré' } else { Write-Warning 'Reranker indisponible, la recherche utilise le score sémantique. Voir logs\reranker.log' }
} elseif (-not $gguf) { Write-Warning 'Modèle de reranking absent (dossier models) : la recherche utilise le score sémantique.' }

if (Test-Url "http://127.0.0.1:$Port/api/sante") { throw "Le chatbot tourne déjà sur le port $Port. Fermez l'autre fenêtre ou utilisez -Port 8001." }
$env:PORT = $Port
$env:HOST = if ($Reseau) { '0.0.0.0' } else { '127.0.0.1' }
Write-Host "`nOuvrez http://localhost:$Port (Ctrl+C pour arrêter)" -ForegroundColor Green
if ($Reseau) { Get-NetIPAddress -AddressFamily IPv4 | Where-Object { $_.IPAddress -notmatch '^(127|169)\.' } | ForEach-Object { Write-Host "Téléphone : http://$($_.IPAddress):$Port" } }
& $python -m app.server
