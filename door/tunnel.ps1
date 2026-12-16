#Requires -Version 7.3
# The way out to Tailscale. It only joins the account: nothing is opened to the internet by this script.
# It sits on fx-door-net alone, so it reaches the door and not Dify. No port on this PC, no rights on the PC's network.
# Also when it was open before: open it again with the command in README.md. A restart of the PC leaves it as it was.
# The first time, "docker logs fx-tunnel" shows an address: open it and allow the machine in your own account.
# The volume fx-tunnel-state holds the machine's identity. Never publish or copy it.
param([string]$Name = 'fx-tunnel', [string]$Network = 'fx-door-net', [string]$State = 'fx-tunnel-state', [switch]$OnlyClose)
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false
if (docker ps -aq --filter "name=^$Name$") { throw "$Name is there already. Nothing was changed." }
# Two containers with one identity disturb each other, and what is in use must not be changed.
$user = docker ps --filter "volume=$State" --format '{{.Names}}'
if ($LASTEXITCODE) { throw 'Docker did not answer. Nothing was changed.' }
if ($user) { throw "$State is in use by $user. Nothing was changed." }
$image = 'tailscale/tailscale@sha256:72c1e19e0aedca96b8533bbb0b4368564410ff20b17e53b804eb6c1f04a31be4'
# The volume also remembers what was open. That is emptied first ("e30=" is {}), so a new container always starts closed.
# Tailscale's own "funnel reset" needs a connection, and then it would be open for a moment.
docker run --rm --network none --cap-drop ALL --mount "type=volume,source=$State,target=/state" --entrypoint sh $image -c @'
f=/state/tailscaled.state
[ -e $f ] || exit 0
sed -i -E 's#("_serve/[^"]*": *")[^"]*"#\1e30="#g' $f || exit 1
! grep -oE '"_serve/[^"]*": *"[^"]*"' $f | grep -qv '"e30="$'
'@
if ($LASTEXITCODE) { throw 'Unable to close what was open before. Nothing was started.' }
if ($OnlyClose) { return }
$id = docker create --name $Name --restart unless-stopped --network $Network --read-only --tmpfs /tmp --tmpfs /var/run `
    --cap-drop ALL --security-opt no-new-privileges --memory 256m --mount "type=volume,source=$State,target=/var/lib/tailscale" `
    -e TS_STATE_DIR=/var/lib/tailscale -e TS_USERSPACE=true -e TS_AUTH_ONCE=true -e TS_HOSTNAME=fx-door -e TS_ACCEPT_DNS=false `
    $image
if ($LASTEXITCODE) { throw "Unable to create $Name" }
$ready = $false
try {
    docker start $id | Out-Null
    if ($LASTEXITCODE) { throw "Unable to start $Name. It was removed again; the machine's identity is kept." }
    $ready = $true
} finally {
    if (-not $ready) { docker rm -f $id | Out-Null }
}
