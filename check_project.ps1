$ErrorActionPreference = "Stop"

try {
    $projectRoot = $PSScriptRoot
    $pythonPath = Join-Path $projectRoot ".venv\Scripts\python.exe"

    if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) {
        throw "Не найден Python виртуального окружения: $pythonPath"
    }

    $requiredFiles = @(
        "app.py",
        "config.py",
        "health_server.py",
        "deployment_check.py",
        "google_sheets.py",
        "sheet_structure.py",
        "training_data.py",
        "training_catalog.py",
        "notification_service.py",
        "notification_scheduler.py",
        "workout_status.py",
        "setup_google.py",
        "credentials.json.example",
        "workouts.py",
        "scheduler.py",
        ".env",
        ".env.example",
        ".gitignore",
        "requirements.txt",
        "README.md",
        "start_bot.ps1",
        "check_project.ps1",
        "bot\__init__.py",
        "bot\handlers.py",
        "bot\keyboards.py",
        "bot\states.py",
        "bot\formatters.py",
        "bot\validators.py",
        "tests\test_validators.py",
        "tests\test_google_sheets.py",
        "tests\test_training_catalog.py",
        "tests\test_notifications.py",
        "tests\test_credentials.py",
        "tests\test_fsm_navigation.py",
        "tests\test_skip_workout.py",
        "tests\test_deployment.py",
        "Procfile",
        ".python-version",
        "DEPLOY_KOYEB.md",
        "runtime.txt",
        "start.sh"
    )

    foreach ($relativePath in $requiredFiles) {
        $fullPath = Join-Path $projectRoot $relativePath
        if (-not (Test-Path -LiteralPath $fullPath -PathType Leaf)) {
            throw "Отсутствует обязательный файл: $relativePath"
        }
    }

    Push-Location $projectRoot
    try {
        & $pythonPath -m compileall -q app.py config.py health_server.py deployment_check.py google_sheets.py sheet_structure.py setup_google.py training_data.py training_catalog.py notification_service.py notification_scheduler.py workout_status.py workouts.py scheduler.py bot tests
        if ($LASTEXITCODE -ne 0) {
            throw "Компиляция Python-файлов завершилась с ошибкой."
        }

        & $pythonPath -c "import app, config, health_server, deployment_check, google_sheets, sheet_structure, setup_google, training_data, training_catalog, notification_service, notification_scheduler, workout_status, workouts, scheduler; import bot.handlers, bot.keyboards, bot.states, bot.formatters, bot.validators"
        if ($LASTEXITCODE -ne 0) {
            throw "Проверка импортов завершилась с ошибкой."
        }

        & $pythonPath -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) {
            throw "Автоматические тесты завершились с ошибкой."
        }

        & $pythonPath -m pip check
        if ($LASTEXITCODE -ne 0) {
            throw "pip check обнаружил несовместимые зависимости."
        }

        if (Test-Path -LiteralPath (Join-Path $projectRoot "database.py")) {
            throw "В проекте остался файл database.py."
        }

        $sqliteMatches = Get-ChildItem -LiteralPath $projectRoot -Recurse -File -Filter "*.py" |
            Where-Object { $_.FullName -notlike "*\.venv\*" } |
            Select-String -Pattern "sqlite3|database"
        if ($sqliteMatches) {
            throw "В Python-коде остались ссылки на SQLite."
        }

        if (-not (Select-String -LiteralPath (Join-Path $projectRoot ".gitignore") -Pattern "^\.env$")) {
            throw "Файл .env не добавлен в .gitignore."
        }
        if (-not (Select-String -LiteralPath (Join-Path $projectRoot ".gitignore") -Pattern "^credentials\.json$")) {
            throw "Файл credentials.json не добавлен в .gitignore."
        }

        $sourceFiles = Get-ChildItem -LiteralPath $projectRoot -Recurse -File |
            Where-Object {
                $_.FullName -notlike "*\.venv\*" -and
                $_.FullName -notlike "*\__pycache__\*" -and
                $_.Name -notin @(".env", "credentials.json") -and
                $_.Extension -in @(".py", ".ps1", ".md", ".txt", ".example")
            }

        $tokenLine = Get-Content -LiteralPath (Join-Path $projectRoot ".env") -Encoding utf8 |
            Where-Object { $_ -match "^\s*BOT_TOKEN\s*=" } |
            Select-Object -First 1
        if ($tokenLine) {
            $token = ($tokenLine -split "=", 2)[1].Trim().Trim('"').Trim("'")
            if ($token -and $token -notmatch "ВСТАВЬТЕ") {
                foreach ($sourceFile in $sourceFiles) {
                    if ((Get-Content -Raw -LiteralPath $sourceFile.FullName -Encoding utf8).Contains($token)) {
                        throw "BOT_TOKEN найден в исходном файле: $($sourceFile.Name)"
                    }
                }
            }
        }

        $credentialsPath = Join-Path $projectRoot "credentials.json"
        if (Test-Path -LiteralPath $credentialsPath -PathType Leaf) {
            $privateKey = (Get-Content -Raw -LiteralPath $credentialsPath -Encoding utf8 | ConvertFrom-Json).private_key
            if ($privateKey) {
                foreach ($sourceFile in $sourceFiles) {
                    if ((Get-Content -Raw -LiteralPath $sourceFile.FullName -Encoding utf8).Contains($privateKey)) {
                        throw "Приватный ключ найден в исходном файле: $($sourceFile.Name)"
                    }
                }
            }
        }
    }
    finally {
        Pop-Location
    }

    Write-Host "ПРОВЕРКА ПРОЙДЕНА"
    exit 0
}
catch {
    Write-Error "ПРОВЕРКА НЕ ПРОЙДЕНА: $($_.Exception.Message)"
    exit 1
}
