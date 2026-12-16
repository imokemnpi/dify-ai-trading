#Requires -Version 7.3
# Tries a key through the door, at home, before anything is opened. The key is typed hidden, never shown and never stored.
# It must be able to use the [muse] workflows and nothing else. Changing is tried on a real [muse] app, by giving it
# the name it already has, so nothing changes even if the key may do it. Deleting is tried only on an app that does not exist.
param([securestring]$Secure)  # left out: it asks
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = $OutputEncoding = [Text.UTF8Encoding]::new()
if (-not $Secure) { $Secure = Read-Host -AsSecureString '鍵（個人アクセストークン）を貼り付けて Enter' }
$key = [Net.NetworkCredential]::new('', $Secure).Password.Trim()
if ($key.Length -lt 20) { Write-Host '鍵が入力されていません。'; exit 1 }
$apps = @{}
docker exec dify-db_postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -AtF "|" -c "select id, name from apps"' |
    ForEach-Object { $id, $name = $_ -split '\|', 2; $apps[$name] = $id }
$script:bad = 0
function Invoke-Mcp($Method, $Params) {
    $body = @{ jsonrpc = '2.0'; id = 1; method = $Method; params = $Params } | ConvertTo-Json -Depth 9 -Compress
    # The key goes in through standard input, so it is in no command line.
    $text = "Authorization: Bearer $key" | docker exec -i fx-door curl -s -m 110 -w '\n%{http_code}' -X POST -H '@-' -H 'Content-Type: application/json' `
        -H 'Accept: application/json, text/event-stream' -d $body http://127.0.0.1:8080/openapi/v1/mcp
    $lines = @($text); $code = $lines[-1]; $reply = ($lines[0..($lines.Count - 2)] -join "`n")
    try { $json = $reply | ConvertFrom-Json } catch { $json = $null }
    [pscustomobject]@{ Code = $code; Error = [bool]($json.error -or $json.result.isError); Text = (@($json.result.content.text) -join "`n"); Raw = $reply; Json = $json }
}
function Invoke-Op($Tool, $Op, $In) { Invoke-Mcp 'tools/call' @{ name = $Tool; arguments = @{ op = $Op; input = $In } } }
function Show-Result($Name, $Good, $Detail) {
    if (-not $Good) { $script:bad++ }
    Write-Host ("{0}  {1}" -f $(if ($Good) { '[OK]' } else { '[NG]' }), $Name)
    if ($Detail) { Write-Host ('      ' + (($Detail -replace '\s+', ' ') -replace '^(.{300}).*$', '$1…')) }
}
$r = Invoke-Mcp 'tools/list' @{}
Show-Result '鍵で入口に入れる' ($r.Code -eq '200' -and -not $r.Error) "HTTP $($r.Code) $(@($r.Json.result.tools.name) -join ', ')"
if ($r.Code -ne '200') { Write-Host 'この鍵では入れないので、ここで止めます。'; exit 1 }
$r = Invoke-Op 'dify_read' 'get.console_app' @{}
$seen = @($apps.Keys | Where-Object { $r.Text.Contains($apps[$_]) } | Sort-Object); $want = @($apps.Keys | Where-Object { $_.StartsWith('[muse]') } | Sort-Object)
Show-Result '見えるのは [muse] だけ' (-not $r.Error -and ($seen -join '/') -ceq ($want -join '/')) $(if ($r.Error) { $r.Text } else { $seen -join ' / ' })
foreach ($name in ($apps.Keys | Where-Object { -not $_.StartsWith('[muse]') })) {
    $r = Invoke-Op 'dify_write' 'run.console_app.workflow' @{ app_id = $apps[$name]; inputs = @{ symbol = 'none' } }
    Show-Result "許可していないものは動かせない：$name" ($r.Error -and $r.Text -match '403|forbidden|scope|denied') $r.Text
}
$refused = '403|forbidden|scope|denied'
foreach ($name in $want) {
    $r = Invoke-Op 'dify_write' 'set.app_info.workflow' @{ app_id = $apps[$name]; name = $name }
    Show-Result "許可したものでも変更はできない：$name" ($r.Error -and $r.Text -match $refused) $r.Text
}
$r = Invoke-Op 'dify_destructive' 'delete.console_app' @{ app_id = [guid]::NewGuid().ToString() }
Show-Result '削除はできない（存在しないアプリで確認）' ($r.Error -and $r.Text -match $refused) $r.Text
$r = Invoke-Op 'dify_write' 'run.console_app.workflow' @{ app_id = $apps['[muse] FX 最新の方針']; inputs = @{ symbol = 'GBPUSD#' } }
Show-Result '最新の方針を読める' (-not $r.Error -and $r.Text -match '方針') $r.Text
$key = $null
Write-Host ''; Write-Host $(if ($script:bad) { "確認が必要なもの：$($script:bad) 件" } else { 'すべて問題ありません。' })
exit ([int]($script:bad -gt 0))
