# The door in front of Dify. No port on this PC: only the tunnel container on fx-door-net reaches it.
# It is started only when both networks are joined; otherwise the new container is removed again.
param([string]$Name = 'fx-door', [string]$DifyNetwork = 'dify_default')
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false  # exit codes are checked here, whatever the session has set
if (docker ps -aq --filter "name=^$Name$") { throw "$Name is there already. Nothing was changed." }
if (-not (docker network ls -q --filter name=^fx-door-net$)) {
    docker network create fx-door-net | Out-Null
    if ($LASTEXITCODE) { throw 'Unable to create fx-door-net' }
}
$id = docker create --name $Name --restart unless-stopped --network fx-door-net --read-only --tmpfs /tmp:uid=101,gid=101 --user 101:101 `
    --cap-drop ALL --security-opt no-new-privileges --memory 64m `
    --mount "type=bind,source=$PSScriptRoot\nginx.conf,target=/etc/nginx/nginx.conf,readonly" `
    --entrypoint nginx nginx@sha256:de707b1306d43065f013aa76e07e2730dc380dd813e45cfd4d36a3cd54fc195d -g 'daemon off;'
if ($LASTEXITCODE) { throw "Unable to create $Name" }
$ready = $false
try {
    docker network connect $DifyNetwork $id
    if ($LASTEXITCODE) { throw "Unable to connect $Name to $DifyNetwork. It was removed again." }
    docker start $id | Out-Null
    if ($LASTEXITCODE) { throw "Unable to start $Name. It was removed again." }
    $ready = $true
} finally {
    if (-not $ready) { docker rm -f $id | Out-Null }
}
