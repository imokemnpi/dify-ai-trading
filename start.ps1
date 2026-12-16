param([string]$Image = 'fx-strategy:8')
# The plan service for Dify. No port on this PC: only Dify's proxy (fx-strategy-net) reaches it.
$ErrorActionPreference = 'Stop'
docker run -d --name fx-strategy --init --restart unless-stopped --network fx-strategy-net `
    --mount 'type=volume,source=fx-strategy-data,target=/data' `
    --mount 'type=bind,source=C:/FX-Analyzer/shared/mt4-output/trade,target=/trade' `
    --mount 'type=volume,source=fx-analyzer_claude-auth,target=/home/node/.claude' `
    --mount 'type=volume,source=fx-analyzer_codex-auth,target=/home/node/.codex' $Image
if ($LASTEXITCODE) { throw 'Unable to create fx-strategy' }
docker network connect fx-codex-workflow fx-strategy
