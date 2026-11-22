# Creates one random secret per file in ./secrets. Existing files are kept, so it is safe to run again.
$dir = Join-Path (Split-Path $PSScriptRoot -Parent) 'secrets'
New-Item -ItemType Directory -Force $dir | Out-Null
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$names = 'pg_superuser_password', 'app_pg_password', 'owner_pg_password', 'n8n_pg_password', 'camunda_pg_password',
         'camunda_admin_password', 'camunda_worker_password', 'n8n_encryption_key', 'hmac_secret'
foreach ($n in $names) {
    $path = Join-Path $dir "$n.txt"
    if (Test-Path $path) { continue }
    $b = New-Object byte[] 32
    $rng.GetBytes($b)
    # Hex only: safe inside SQL literals, URLs and basic-auth headers.
    [IO.File]::WriteAllText($path, -join ($b | ForEach-Object { $_.ToString('x2') }))
    Write-Host "created $n"
}
