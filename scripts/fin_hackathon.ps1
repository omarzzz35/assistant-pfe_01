# Fin du hackathon (R2) : supprime de ce projet l'index, les rapports ajoutés, les journaux et les questions d'évaluation, qui contiennent des extraits du corpus.
# Usage : .\scripts\fin_hackathon.ps1              (montre ce qui serait supprimé, ne supprime rien)
#         .\scripts\fin_hackathon.ps1 -Supprimer   (supprime, après confirmation)
# Les dossiers du corpus lui-même ne sont jamais touchés : le script en donne la liste, à supprimer à la main.
param([switch]$Supprimer)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$cibles = @('data', 'logs') + @(Get-ChildItem eval -Filter '*.json' -ErrorAction SilentlyContinue | ForEach-Object { "eval\$($_.Name)" }) | Where-Object { Test-Path $_ }
$total = 0
foreach ($c in $cibles) {
    $taille = (Get-ChildItem $c -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
    $total += $taille
    Write-Host ('{0,10:N0} Mo  {1}' -f ($taille / 1MB), (Join-Path $root $c))
}
Write-Host ('{0,10:N0} Mo  au total' -f ($total / 1MB))
$conf = if (Test-Path .env) { Get-Content .env -Encoding UTF8 | Where-Object { $_ -match '^\s*(BIBLIOTHEQUE_DIR|CORPUS_DIR)\s*=' } | ForEach-Object { ($_ -split '=', 2)[1].Trim(' "') } }
Write-Host "`nÀ supprimer vous-même, ainsi que toute autre copie du corpus (clé USB, copie classée exportée, corbeille) :"
$conf | Select-Object -Unique | ForEach-Object { Write-Host "  $_" }
if (-not $Supprimer) { Write-Host "`nRien n'a été supprimé. Ajoutez -Supprimer pour le faire."; return }
if ((Read-Host "`nSuppression définitive. Arrêtez d'abord le chatbot, puis tapez SUPPRIMER") -cne 'SUPPRIMER') { Write-Host 'Annulé.'; return }
foreach ($c in $cibles) { Remove-Item -LiteralPath (Join-Path $root $c) -Recurse -Force }
Write-Host 'Supprimé. Le chatbot ne contient plus aucun extrait du corpus.'
