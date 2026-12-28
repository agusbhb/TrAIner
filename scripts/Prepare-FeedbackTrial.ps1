# Prepara exclusivamente el ensayo: nunca autoriza ni ejecuta Anthropic.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$taskRoot = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $taskRoot
if (-not (Test-Path -LiteralPath '.tools/ca-bundle.pem' -PathType Leaf)) {
    throw 'Falta la CA local utilizada por el proyecto. No se desactiva TLS.'
}
function New-TrialSecret {
    return [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32)).ToLowerInvariant()
}
$taskEnv = Join-Path $taskRoot '.tools/feedback-phase5.env'
if (-not (Test-Path -LiteralPath $taskEnv)) {
    $taskText = "FB5_MONGO_ROOT_PASSWORD=$(New-TrialSecret)`nFB5_MONGO_APP_PASSWORD=$(New-TrialSecret)`nFB5_JWT_SECRET=$(New-TrialSecret)`n"
    [IO.File]::WriteAllText($taskEnv, $taskText, [Text.UTF8Encoding]::new($false))
}
foreach ($taskFile in @('.tools/feedback-phase5.anthropic.key', '.tools/feedback-phase5.access.json')) {
    if (-not (Test-Path -LiteralPath $taskFile)) {
        [IO.File]::WriteAllText((Join-Path $taskRoot $taskFile), '', [Text.UTF8Encoding]::new($false))
    }
}
$taskCompose = @('--env-file', '.tools/feedback-phase5.env', '-p', 'trainer-feedback-phase5', '-f', 'compose.feedback-trial.yml')
& docker compose @taskCompose config --quiet
if ($LASTEXITCODE -ne 0) { throw 'Configuración del ensayo no válida.' }
& docker compose @taskCompose up -d --build --wait
if ($LASTEXITCODE -ne 0) { throw 'No se pudo preparar el stack aislado.' }
# Nginx resuelve el upstream al arrancar: refrescarlo si backend cambió de IP.
& docker compose @taskCompose restart frontend
if ($LASTEXITCODE -ne 0) { throw 'No se pudo refrescar el frontend aislado.' }
& docker compose @taskCompose exec -T backend python -m scripts.feedback_trial verificar
if ($LASTEXITCODE -ne 0) { throw 'No se superó la verificación del ensayo.' }
Write-Output 'Ensayo disponible en http://localhost:15176; credenciales de ensayo en .tools/feedback-phase5.access.json.'
Write-Output 'La preparación no autoriza Anthropic. No se ha modificado .env habitual.'
