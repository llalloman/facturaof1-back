$ErrorActionPreference = 'Stop'

function Assert-NativeSuccess([string]$step) {
    if ($LASTEXITCODE -ne 0) {
        throw "$step fallo con exit code $LASTEXITCODE."
    }
}

$repoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$primaryEnv = Join-Path $repoRoot '.env'
$webProjects = @(
    @{ Name = 'FacturaOF1'; Directory = 'facturaof1-web' },
    @{ Name = 'OF1 Admin'; Directory = 'of1-admin-web' },
    @{ Name = 'Firmador'; Directory = 'facturaof1-firmador' }
)

foreach ($project in $webProjects) {
    $projectPath = Join-Path $repoRoot $project.Directory
    Push-Location $projectPath
    try {
        Write-Host "== $($project.Name) dependencies ==" -ForegroundColor Cyan
        npm ci
        Assert-NativeSuccess "$($project.Name) npm ci"

        Write-Host "== $($project.Name) tests ==" -ForegroundColor Cyan
        npm run test -- --run
        Assert-NativeSuccess "$($project.Name) tests"

        Write-Host "== $($project.Name) production build ==" -ForegroundColor Cyan
        npm run build
        Assert-NativeSuccess "$($project.Name) build"

        $composePath = Join-Path $projectPath 'docker-compose.yml'
        Write-Host "== $($project.Name) Compose config ==" -ForegroundColor Cyan
        docker compose --env-file $primaryEnv -f $composePath config --quiet
        Assert-NativeSuccess "$($project.Name) Compose config"
    }
    finally {
        Pop-Location
    }
}

$posPath = Join-Path $repoRoot 'facturaof1-pos'
Push-Location $posPath
try {
    Write-Host '== POS Electron dependencies ==' -ForegroundColor Cyan
    npm ci
    Assert-NativeSuccess 'POS Electron npm ci'

    Write-Host '== POS Electron production build ==' -ForegroundColor Cyan
    npm run build
    Assert-NativeSuccess 'POS Electron build'
}
finally {
    Pop-Location
}

$apiCompose = Join-Path $repoRoot 'facturaof1-back\docker-compose.yml'
Write-Host '== API Compose config ==' -ForegroundColor Cyan
docker compose --env-file $primaryEnv -f $apiCompose config --quiet
Assert-NativeSuccess 'API Compose config'

Write-Host 'Independent product verification completed.' -ForegroundColor Green
