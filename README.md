# FX 方針づくり（Dify）

Dify が定めた手順で、Claude と ChatGPT（Codex）に相場の方針を1つずつ作らせ、ぜじ（Muse）がそれを使ってMT4のデモ口座で売買し、毎朝2人が振り返る。実際のお金は使わない。

| 場所 | 役割 |
|---|---|
| Dify のナレッジ「FX 指示書」 | 方針の作り方と手法。**内容を変えるときはここを直す**（`knowledge/` は最初に入れた控え） |
| Dify のワークフロー「[claude・chatgpt] FX 方針づくり」 | 新しい方針を2人に作らせる。取り込み用は `dify/make-plan.yml` |
| Dify のワークフロー「[muse] FX 最新の方針」 | 保存してある有効な方針を返すだけ。AIは呼ばない。取り込み用は `dify/show-plan.yml` |
| Dify のワークフロー「[muse] FX 相場データ」 | W1〜M5の足、移動平均、手描きライン（`dify/market.yml`）。M5・M15・H1にはRSI(14)とATR(14)、M5・M15には直近の折り返しとRSIのダイバージェンスも付く（`indicators.py`。RSIとATRはMT4と同じ計算。方針づくりには渡さない） |
| Dify のワークフロー「[muse] FX トレード執行（デモ口座）」 | 売買シグナルを検査し、通ったものを**MT4のデモ口座に注文する**。見送りは記録だけ（`dify/signal.yml`） |
| Dify のワークフロー「[muse] FX 保有ポジションの見直し」 | 持っているポジションの損益と今のSLを見る。決まりの中でSLを動かすか、途中で決済する（`dify/positions.yml`） |
| Dify のワークフロー「[muse] FX 価格チェック」 | 今の価格と、方針の価格帯までの距離だけを数行で返す（`dify/check.yml`）。どこまで近ければ全部読むかは、ナレッジ「ぜじへの指示」に書く |
| Dify のワークフロー「[muse] FX フィードバック」 | シグナルの記録と、その後の5分足から計算した結果（`dify/feedback.yml`） |
| Dify のナレッジ「ぜじへの指示」 | ぜじが毎回守る手順。**内容を変えるときはここを直す**（`knowledge-muse/` は最初に入れた控え）。最初と最後の【ぜじへの指示…】の行は消さない |
| Dify のワークフロー「[muse] FX 伝言を読む」 | ぜじが最初に読む。新しい伝言と、上の手順を返す（`dify/notes.yml`） |
| Dify のワークフロー「[muse] FX 返事を書く」 | ぜじの報告・気づき・困りごとを残す。命令としては扱わない。1日50件まで（`dify/reply.yml`） |
| `fx-strategy` コンテナ（`server.py`） | 相場データの用意、AIの呼び出し、答えの検査、保存。指示の文は持たない |

- Dify 本体は `C:\dify\docker`（1.21.0）。画面は http://localhost:8088（家のネットワークからも開ける。`dify-setup/docker-compose.override.yaml` のアドレスは自分のPCに合わせる）。鍵は `C:\dify\docker\.env`（公開しない）。
- Dify から届く社内の相手は `fx-strategy` だけ。`fx-analyzer`（注文の窓口）には届かない。
- ナレッジに文書を入れるときの設定：汎用／チャンク識別子 `===`／最大チャンク長 4000／インデックス方法「経済的」。文書が丸ごと1つに入らないと、ワークフローは止まる（途中の欠けた指示書でAIに頼まないため）。文書の最初と最後の【指示書…】の行は消さない。
- 伝言（`messages.py`）：ぜじへの伝言を書けるのは、このPCの中からだけ。外の鍵では読むだけ。
  - 書く：`'伝える文' | docker exec -i fx-strategy python /app/messages.py say 7`（7日で消える。最長90日。PowerShell 7で使う）
  - 見る・取り消す・返事を読む：`docker exec fx-strategy python /app/messages.py notes`、`withdraw 番号`、`replies 20`
- デモ注文（`orders.py`）：MT4で動いているEA `FxAiTrader` と、`/trade` のファイルだけでやり取りする。EAはデモ口座でしか注文しない。番号（マジック）は、Claudeの方針なら2601、ChatGPTの方針なら2602。前の仕組みと同じ番号なので、**両方を同時に動かさない**。1回の損失は残高の0.5%。成行は使えない。
  - 状態：`docker exec fx-strategy python /app/orders.py status`
  - 新しい注文を止める：`... orders.py off`（持っている分の損切りと利確は残る）。始める：`... orders.py on`
  - 止めて、全部取り消し・決済する：`... orders.py flat`
- 保有ポジションの見直し（`positions.py`）：決まりはプログラムが確かめる。断ったものも記録する。
  - SLは損失が減る方向にだけ動かせる。いつ動かすかはぜじが決める（含み益の条件はない）。EA `FxAiTrader` v1.004 以上が必要で、古い間は断る。利確は動かさない。
  - 動かす時と決済する時は、読んだ「今のSL」も一緒に送る。見回りが重なって、読んだ後にSLが変わっていたら、止めて今の状態を返す。
  - 途中の決済も、いつするかはぜじが決める。方針が崩れたか（「やめる条件が成立した」か「同じAIの新しい方針が反対の向きだけになった」）は、判断の材料として表示する。
  - Rは最初のSLを基準に計算する。動かしたSLで終わったものは、損切りと分けて「動かしたSLで決済」とする。
  - 何もしなかった場合のRも、決着の後の5分足から計算して残す（最初のSLと利確のどちらに先に触れたか。週末の整理まで）。成績ページ、フィードバック、経験則の会議に出る。
- 振り返り（`reviews.py`、`dify/review.yml`）：火〜土の6:30に、2人が3銘柄の記録を銘柄ごとに別々に振り返り、1つにまとめる。「次に生かすこと」は3つまで。まとめは7日間、次の方針づくりに渡り、「[muse] FX フィードバック」にも出る。保存先は方針と同じデータベース。見方はナレッジ「FX 振り返りの指示」（控えは `knowledge-review/`）。
- 経験則の会議（`meetings.py`、`dify/meeting.yml`）：火〜土の6:45に動き、3銘柄合わせて決着した売買が10件溜まっていたら開く。経験則は3銘柄共通。2人が意見と案を出し、相手に反論してから全部の案に投票する。票はプログラムが数え、**2人とも採用としたものだけ**を経験則にして、毎回の方針づくりに渡す（10個まで）。今の経験則も毎回投票し直す。2人の発言がそろわなかったら何も決めず、次の朝にやり直す。決め方はナレッジ「FX 経験則の会議の指示」（控えは `knowledge-meeting/`）。
- 方針の自動作成：`auto-plan.yml`。7:15から6時間ごと（7:15、13:15、19:15、1:15。月曜7:15〜土曜1:15）に、GBPUSD・USDJPY・GOLDの方針をClaudeとChatGPTで作る。時刻はDifyの画面で変えられる。市場が閉まっている回は、AIを呼ばずに終わる。ぜじの売買と振り返りも同じ3銘柄。
- MT4の方向表示（`daily.py`）：方針を作るたびに、W1・D1・H4・H1の向きをMT4のパネルに出す。6時間10分で消える。
- 方針づくりだけは、75分前までの相場データでも作る（ゴールドは毎日1時間の休みがあり、冬は日本時間の7:00〜8:00で、7:15の回と重なるため）。売買と価格チェックは新しいデータだけを使う。
- 成績ページ（`page.py`、`page.html`、`dify/page.yml`）：月〜土の毎時25分に、今週のページ `FX-Trade-年-月日-月日.HTML` を `C:\FX-Analyzer\shared\log` に作り直す。AIは呼ばない。データは全部ファイルの中に入っているので、そのまま開ける。
- 毎日の成績（`page.daily`、`dify/daily.yml`）：毎日0:08に、ページをGitHub（`running-history`）に載せてから、その日の成績とリンクをDiscordに送る。何もなかった日は送らない。ページを載せられなかった日は、リンクの代わりにその旨を書く。公開するページには、ぜじの返事を入れない。
  - 公開用のページはDifyのHTTPノードを文字として通る。初期値の上限1MBでは足りなくなるので、Difyの `.env` に `HTTP_REQUEST_NODE_MAX_TEXT_SIZE=10485760`（10MB）を入れてある。
  - Difyのこのワークフローの環境変数に `GITHUB_TOKEN`（`running-history` だけ、ContentsのRead and write）と `DISCORD_WEBHOOK` を入れる。`daily.yml` を入れ直すと空に戻るので、もう一度入れる。
- 毎日の控え（`daily.py`）：日本時間7時を過ぎた最初の時に、方針・売買・振り返り・経験則の記録を `C:\FX-Analyzer-backup\fx-strategy` に写す。30日分。同じPCの中なので、ディスクの故障には備えられない。
- 外からの入口（`door/`）：門番の `fx-door` が、鍵の付いた `POST /openapi/v1/mcp` だけをDifyへ通す。1分60回まで（短い間なら20回まで続けて可）。PCのポートは開けない。`start.ps1` で作り、`test-key.ps1` で鍵の範囲を確かめる。`tunnel.ps1` はTailscaleにつなぐだけで、外には開かない。外への通り道（Tailscale Funnel）は次のコマンドで開け閉めする。開いたままにすると、PCの再起動後も開く。`tunnel.ps1` でコンテナを作り直した時は、必ず閉じた状態で始まる。
  - 開く：`docker exec fx-tunnel tailscale funnel --bg --https=443 --set-path=/openapi/v1/mcp http://fx-door:8080/openapi/v1/mcp`
  - 閉じる：`docker exec fx-tunnel tailscale funnel reset`
  - 今の状態：`docker exec fx-tunnel tailscale funnel status`
- シグナルの検査（`signals.py`）：有効な方針の価格帯の中か、やめる条件が出ていないか、利確が損切りの1.5倍以上か、未決着は1銘柄1つ・全体2つまで、3連敗か1日−3Rで日本時間の翌日まで停止。
- 結果の計算：同じ5分足で損切りと利確の両方に触れたら損切りとする。スプレッドは含まない。確定した足だけで決める。期限をまたぐ足では入らない。
- ワークフローの名前の先頭 `[ ]` とタグは、誰が使うものか。`muse`＝ぜじが外から読むもの、`claude`・`chatgpt`＝2人が作業するもの。付けるのは `install.py label`。
- 取り込み用のファイルは `python -X utf8 dify/build.py <FX 指示書のID> <ぜじへの指示のID> <FX 振り返りの指示のID> <FX 経験則の会議の指示のID>` で作る。公開は `install.py publish <アプリ名>`（ログインなしで開けるページを切ってから公開する）。
- 最初の取り込み：`dify/install.py` を `dify-api-1` コンテナの中で動かす（使い方はファイルの先頭）。ナレッジを作り、`build.py` でIDを入れた `make-plan.yml` を取り込む。同じ名前のものがあれば何もしない。
- 方針はAIごとに最新の1つだけが有効。新しい方針が期限切れになっても、前の方針には戻らない。
- CodexもClaudeも、ファイルを読む・コマンドを動かす機能を止めて呼ぶ。使った形跡があれば答えを捨てる。
- 作り直し：`docker build -t fx-strategy:20 .` → `docker rm -f fx-strategy` → `start.ps1`。テストは `test_strategy.py`。
