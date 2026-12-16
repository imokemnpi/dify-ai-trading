# FX 方針づくり（Dify）

Dify が定めた手順で、Claude と ChatGPT（Codex）に相場の方針を1つずつ作らせる。注文は出さない。

| 場所 | 役割 |
|---|---|
| Dify のナレッジ「FX 指示書」 | 方針の作り方と手法。**内容を変えるときはここを直す**（`knowledge/` は最初に入れた控え） |
| Dify のワークフロー「FX 方針づくり」 | 流れ。`dify/build.py <ナレッジのID>` で取り込み用の `make-plan.yml` を作る |
| `fx-strategy` コンテナ（`server.py`） | 相場データの用意、AIの呼び出し、答えの検査、保存。指示の文は持たない |

- Dify 本体は `C:\dify\docker`（1.21.0）。画面は http://localhost:8088（家のネットワークからも開ける。`dify-setup/docker-compose.override.yaml` のアドレスは自分のPCに合わせる）。鍵は `C:\dify\docker\.env`（公開しない）。
- Dify から届く社内の相手は `fx-strategy` だけ。`fx-analyzer`（注文の窓口）には届かない。
- ナレッジに文書を入れるときの設定：汎用／チャンク識別子 `===`／最大チャンク長 4000／インデックス方法「経済的」。文書が丸ごと1つに入らないと、ワークフローは止まる（途中の欠けた指示書でAIに頼まないため）。文書の最初と最後の【指示書…】の行は消さない。
- 最初の取り込み：`dify/install.py` を `dify-api-1` コンテナの中で動かす（使い方はファイルの先頭）。ナレッジを作り、`build.py` でIDを入れた `make-plan.yml` を取り込む。同じ名前のものがあれば何もしない。
- 方針はAIごとに最新の1つだけが有効。新しい方針が期限切れになっても、前の方針には戻らない。
- CodexもClaudeも、ファイルを読む・コマンドを動かす機能を止めて呼ぶ。使った形跡があれば答えを捨てる。
- 作り直し：`docker build -t fx-strategy:3 .` → `docker rm -f fx-strategy` → `start.ps1`。テストは `test_strategy.py`。
