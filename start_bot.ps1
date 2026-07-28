$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"
$envPath = Join-Path $projectRoot ".env"
$appPath = Join-Path $projectRoot "app.py"

if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
    Write-Error "Не найден Python виртуального окружения: $pythonPath"
    exit 1
}

if (-not (Test-Path -LiteralPath $envPath -PathType Leaf)) {
    Write-Error "Не найден файл .env. Создайте его из .env.example."
    exit 1
}

$tokenLine = Get-Content -LiteralPath $envPath -Encoding utf8 |
    Where-Object { $_ -match "^\s*BOT_TOKEN\s*=" } |
    Select-Object -First 1

if (-not $tokenLine) {
    Write-Error "В файле .env отсутствует строка BOT_TOKEN."
    exit 1
}

$token = ($tokenLine -split "=", 2)[1].Trim().Trim('"').Trim("'")
if ([string]::IsNullOrWhiteSpace($token)) {
    Write-Error "BOT_TOKEN в файле .env не должен быть пустым."
    exit 1
}

if ($token -match "ВСТАВЬТЕ") {
    Write-Error "В .env всё ещё указана заглушка. Вставьте настоящий токен от BotFather."
    exit 1
}

Push-Location $projectRoot
try {
    & $pythonPath $appPath
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
