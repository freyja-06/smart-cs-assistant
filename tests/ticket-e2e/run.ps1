$ErrorActionPreference = 'Stop'
$Root = Resolve-Path (Join-Path $PSScriptRoot '../..')
$Project = 'ticket-smoke-' + [guid]::NewGuid().ToString('N').Substring(0, 12)
$ComposeArgs = @('compose', '-p', $Project, '-f', (Join-Path $Root 'docker-compose.ticket-test.yml'))

function Invoke-SmokeCompose {
    & docker @ComposeArgs @args
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed: $args (exit $LASTEXITCODE)" }
}

try {
    Invoke-SmokeCompose up --build --detach --wait --wait-timeout 120
    Invoke-SmokeCompose exec -T ai-service python /fixture/smoke.py
} catch {
    & docker @ComposeArgs logs --tail 100
    throw
} finally {
    Invoke-SmokeCompose down --volumes --remove-orphans
}
