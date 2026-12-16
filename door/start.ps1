# The door in front of Dify. No port on this PC: only the tunnel container on fx-door-net reaches it.
$ErrorActionPreference = 'Stop'
if (-not (docker network ls -q --filter name=^fx-door-net$)) { docker network create fx-door-net | Out-Null }
docker run -d --name fx-door --restart unless-stopped --network fx-door-net --read-only --tmpfs /tmp:uid=101,gid=101 --user 101:101 `
    --cap-drop ALL --security-opt no-new-privileges --memory 64m `
    --mount "type=bind,source=$PSScriptRoot\nginx.conf,target=/etc/nginx/nginx.conf,readonly" `
    --entrypoint nginx nginx@sha256:de707b1306d43065f013aa76e07e2730dc380dd813e45cfd4d36a3cd54fc195d -g 'daemon off;'
if ($LASTEXITCODE) { throw 'Unable to create fx-door' }
docker network connect dify_default fx-door
