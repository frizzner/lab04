param([string]$Destination = "backups")
$ErrorActionPreference = "Stop"
New-Item -ItemType Directory -Force -Path $Destination | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$containerFile = "/tmp/bookshop-$stamp.dump"
$target = Join-Path $Destination "bookshop-$stamp.dump"
docker compose exec -T db pg_dump -U bookshop -d bookshop -Fc -f $containerFile
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }
docker compose cp "db:${containerFile}" $target
if ($LASTEXITCODE -ne 0) { throw "Copy of backup failed" }
docker compose exec -T db rm -f $containerFile
Write-Output $target
