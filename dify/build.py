"""Write the Dify workflows. python -X utf8 build.py <id of FX 指示書> <id of ぜじへの指示> <id of FX 振り返りの指示> <id of FX 経験則の会議の指示>
make-plan.yml "[claude・chatgpt] FX 方針づくり": both AIs make a new plan. show-plan.yml "[muse] FX 最新の方針": the saved plans, no AI is called.
auto-plan.yml: the same as make-plan.yml, but Dify starts it by the clock, for one symbol.
market.yml, signal.yml and feedback.yml: the other things muse uses. A signal is checked, and sent to the demo account when that is on.
review.yml: Dify starts the daily look back by the clock. meeting.yml: the same for the meeting about rules of thumb.
check.yml: a few lines, so that muse need not read everything each time.
notes.yml: what muse reads first, the steps from the knowledge and the messages. reply.yml: what muse has to say.
The method and the instructions are not in here: the workflow reads them from Dify's knowledge on every run."""
import json, sys
import uuid
from pathlib import Path
DATASET = sys.argv[1] if len(sys.argv) > 1 else "00000000-0000-0000-0000-000000000000"
MUSE = sys.argv[2] if len(sys.argv) > 2 else "00000000-0000-0000-0000-000000000000"
REVIEW = sys.argv[3] if len(sys.argv) > 3 else "00000000-0000-0000-0000-000000000000"
MEETING = sys.argv[4] if len(sys.argv) > 4 else "00000000-0000-0000-0000-000000000000"
COLLECT = '''import json

def main(found: list, symbol: str) -> dict:
    pieces = {item.get("content", "").strip() for item in found}
    texts = []
    # Each document must arrive whole, as one chunk: never ask an AI with a part of the instructions.
    for first, last in (("【指示書1：方針の作り方】", "【指示書1 ここまで】"), ("【指示書2：手法】", "【指示書2 ここまで】")):
        whole = [p for p in pieces if p.startswith(first) and p.endswith(last)]
        if len(whole) != 1:
            raise ValueError("ナレッジの指示書が丸ごと届いていません：" + first)
        texts.append(whole[0])
    text = "\\n\\n".join(texts)
    body = lambda trader: json.dumps({"symbol": symbol, "trader": trader, "instructions": text}, ensure_ascii=False)
    return {"claude": body("claude"), "codex": body("codex")}
'''
SHOW = '''import json

def main(claude_status: int, claude_body: str, codex_status: int, codex_body: str) -> dict:
    out, good = [], 0
    for name, status, body in (("Claude", claude_status, claude_body), ("ChatGPT（Codex）", codex_status, codex_body)):
        try:
            data = json.loads(body)
        except ValueError:
            data = {}
        if status == 200:
            good += 1
            out.append(data["text"])
        else:
            out.append("## " + name + " の方針は作れませんでした\\n" + str(data.get("error", status)) + "　" + str(data.get("detail", "")))
    return {"text": "\\n\\n---\\n\\n".join(out), "made": good}
'''
LATEST = '''import json

def main(status: int, body: str, symbol: str) -> dict:
    if status != 200:
        raise ValueError("方針サービスが答えませんでした：" + str(status))
    plans = json.loads(body)["plans"]
    if not plans:
        return {"text": symbol + " の有効な方針は今ありません（未作成か期限切れ）。古い方針で売買しないこと。", "found": 0}
    return {"text": "\\n\\n---\\n\\n".join(p["text"] for p in plans), "found": len(plans)}
'''
def node(id, x, y, **data):
    return {"id": id, "type": "custom", "position": {"x": x, "y": y}, "positionAbsolute": {"x": x, "y": y}, "width": 244, "height": 90,
            "sourcePosition": "right", "targetPosition": "left", "data": {"desc": "", "selected": False, **data}}
def http(id, y, title, key):
    return node(id, 1240, y, type="http-request", title=title, method="post", url="http://fx-strategy:8090/plan",
                authorization={"type": "no-auth", "config": None}, headers="Content-Type:application/json", params="",
                body={"type": "raw-text", "data": [{"id": "b", "key": "", "type": "text", "value": "{{#collect." + key + "#}}"}]},
                timeout={"connect": 10, "read": 200, "write": 20, "max_connect_timeout": 0, "max_read_timeout": 0, "max_write_timeout": 0},
                retry_config={"retry_enabled": False, "max_retries": 1, "retry_interval": 1000}, variables=[])
START = node("start", 40, 300, type="start", title="はじめ（銘柄を選ぶ）", variables=[{"variable": "symbol", "label": "銘柄", "type": "select",
         "required": True, "options": ["GBPUSD#", "USDJPY#", "GOLD#"], "default": "GBPUSD#", "max_length": 48}])
MANY = COLLECT.replace('    body = lambda trader: json.dumps({"symbol": symbol,', '    body = lambda trader, one: json.dumps({"symbol": one,').replace(
    '    return {"claude": body("claude"), "codex": body("codex")}', '''    names = [s.strip() for s in symbol.split(",")]
    if len(names) != 3:
        raise ValueError("銘柄は3つ書いてください")
    return {a + str(i): body(a, s) for i, s in enumerate(names, 1) for a in ("claude", "codex")}''')
SHOW3 = '''import json

def main(**got) -> dict:
    out, good = [], 0
    for i in "123":
        for who, name in (("claude", "Claude"), ("codex", "ChatGPT（Codex）")):
            try:
                data = json.loads(got[who + i])
            except ValueError:
                data = {}
            if data.get("text"):
                good += 1
            out.append(data.get("text") or "## " + name + " の" + i + "つ目の銘柄の方針は作れませんでした\\n" + str(data.get("error", "")) + "　" + str(data.get("detail", "")))
    return {"text": "\\n\\n---\\n\\n".join(out), "made": good}
'''
nodes = [
    START,
    node("query", 340, 300, type="template-transform", title="探す言葉", template="方針 指示 手法 時間 損切 利確 相場 上位 確定 場合", variables=[]),
    node("read", 640, 300, type="knowledge-retrieval", title="ナレッジから指示書を読む", query_variable_selector=["query", "output"],
         query_attachment_selector=[], dataset_ids=[DATASET], retrieval_mode="multiple",
         multiple_retrieval_config={"top_k": 10, "score_threshold": None, "reranking_enable": False}),
    node("collect", 940, 300, type="code", title="指示書がそろったか確かめる", code_language="python3", code=COLLECT,
         variables=[{"variable": "found", "value_selector": ["read", "result"], "value_type": "array[object]"},
                    {"variable": "symbol", "value_selector": ["start", "symbol"], "value_type": "string"}],
         outputs={"claude": {"type": "string", "children": None}, "codex": {"type": "string", "children": None}}),
    http("claude", 180, "Claude に方針を頼む", "claude"), http("codex", 420, "ChatGPT（Codex）に方針を頼む", "codex"),
    node("show", 1540, 300, type="code", title="読みやすくまとめる", code_language="python3", code=SHOW,
         variables=[{"variable": a + "_" + k, "value_selector": [a, s], "value_type": t} for a in ("claude", "codex")
                    for k, s, t in (("status", "status_code", "number"), ("body", "body", "string"))],
         outputs={"text": {"type": "string", "children": None}, "made": {"type": "number", "children": None}}),
    node("end", 1840, 300, type="end", title="できた方針", outputs=[{"variable": v, "value_selector": ["show", v], "value_type": t}
                                                             for v, t in (("text", "string"), ("made", "number"))]),
]
# A workflow that the clock starts cannot ask for the symbol, so it is written here.
AUTO = "GBPUSD#,USDJPY#,GOLD#"
SIX = [a + i for i in "123" for a in ("claude", "codex")]
moved = lambda n, x, y: dict(n, position={"x": x, "y": y}, positionAbsolute={"x": x, "y": y})
THREE = node("symbol", 190, 480, type="template-transform", title="銘柄（3つ）", template=AUTO, variables=[])
auto_nodes = [
    # Every 6 hours from 7:15 (not 7:00: in winter the day changes then, and there may be no price for some minutes).
    # Monday 1:15 and Saturday from 7:15 find the market closed and end without asking an AI.
    node("start", 40, 300, type="trigger-schedule", title="7:15 から6時間ごと（日本時間）", mode="cron", frequency=None,
         cron_expression="15 1,7,13,19 * * 1-6", visual_config=None, timezone="Asia/Tokyo"),
    THREE,
    *(n for n in nodes if n["id"] in ("query", "read")),
    node("collect", 940, 300, type="code", title="指示書がそろったか確かめる", code_language="python3", code=MANY,
         variables=[{"variable": "found", "value_selector": ["read", "result"], "value_type": "array[object]"},
                    {"variable": "symbol", "value_selector": ["symbol", "output"], "value_type": "string"}],
         outputs={k: {"type": "string", "children": None} for k in SIX}),
    *(moved(http(a + i, y, f"{name}：{i}つ目の銘柄", a + i), 940 + 300 * int(i), y) for i in "123" for a, name, y in (("claude", "Claude", 180), ("codex", "ChatGPT", 420))),
    node("show", 2140, 300, type="code", title="読みやすくまとめる", code_language="python3", code=SHOW3,
         variables=[{"variable": k, "value_selector": [k, "body"], "value_type": "string"} for k in SIX],
         outputs={"text": {"type": "string", "children": None}, "made": {"type": "number", "children": None}}),
    node("end", 2440, 300, type="end", title="できた方針", outputs=[{"variable": v, "value_selector": ["show", v], "value_type": t}
                                                             for v, t in (("text", "string"), ("made", "number"))]),
]
show_nodes = [
    START,
    node("fetch", 340, 300, type="http-request", title="保存してある方針を読む", method="get", url="http://fx-strategy:8090/plans/latest",
         authorization={"type": "no-auth", "config": None}, headers="", params="symbol:{{#start.symbol#}}", body={"type": "none", "data": []},
         timeout={"connect": 10, "read": 30, "write": 20, "max_connect_timeout": 0, "max_read_timeout": 0, "max_write_timeout": 0},
         retry_config={"retry_enabled": False, "max_retries": 1, "retry_interval": 1000}, variables=[]),
    node("latest", 640, 300, type="code", title="読みやすくまとめる", code_language="python3", code=LATEST,
         variables=[{"variable": "status", "value_selector": ["fetch", "status_code"], "value_type": "number"},
                    {"variable": "body", "value_selector": ["fetch", "body"], "value_type": "string"},
                    {"variable": "symbol", "value_selector": ["start", "symbol"], "value_type": "string"}],
         outputs={"text": {"type": "string", "children": None}, "found": {"type": "number", "children": None}}),
    node("end", 940, 300, type="end", title="今の方針", outputs=[{"variable": v, "value_selector": ["latest", v], "value_type": t}
                                                            for v, t in (("text", "string"), ("found", "number"))]),
]


TEXT = '''import json

def main(status: int, body: str) -> dict:
    try:
        data = json.loads(body)
    except ValueError:
        data = {}
    if status != 200:  # the agent has to see why, so this is an answer and not a failed run
        return {"text": "できませんでした：" + str(data.get("error", status)) + "　" + str(data.get("detail", "")), "ok": 0}
    return {"text": data["text"], "ok": 1}
'''
BODY = '''import json

def main(symbol, action, planId, reason, entryType=None, entry=None, stop=None, target=None, expiresMinutes=None) -> dict:
    return {"json": json.dumps({"symbol": symbol, "action": action, "entryType": entryType, "entry": entry, "stop": stop, "target": target,
                                "expiresMinutes": expiresMinutes, "planId": planId, "reason": reason}, ensure_ascii=False)}
'''


def call(x, title, method, path, read, body=None):
    return node("fetch", x, 300, type="http-request", title=title, method=method, url="http://fx-strategy:8090" + path,
                authorization={"type": "no-auth", "config": None}, headers="Content-Type:application/json" if body else "",
                params="" if body else "symbol:{{#start.symbol#}}",
                body={"type": "raw-text", "data": [{"id": "b", "key": "", "type": "text", "value": body}]} if body else {"type": "none", "data": []},
                timeout={"connect": 10, "read": read, "write": 20, "max_connect_timeout": 0, "max_read_timeout": 0, "max_write_timeout": 0},
                retry_config={"retry_enabled": False, "max_retries": 1, "retry_interval": 1000}, variables=[])


def result(x, title):
    return [node("text", x, 300, type="code", title="読みやすくまとめる", code_language="python3", code=TEXT,
                 variables=[{"variable": "status", "value_selector": ["fetch", "status_code"], "value_type": "number"},
                            {"variable": "body", "value_selector": ["fetch", "body"], "value_type": "string"}],
                 outputs={"text": {"type": "string", "children": None}, "ok": {"type": "number", "children": None}}),
            node("end", x + 300, 300, type="end", title=title, outputs=[{"variable": v, "value_selector": ["text", v], "value_type": t}
                                                                      for v, t in (("text", "string"), ("ok", "number"))])]


def field(name, label, type, required=False, **more):
    return {"variable": name, "label": label, "type": type, "required": required, "options": [], "default": "", "max_length": 48, **more}


FIELDS = [START["data"]["variables"][0],
          field("action", "買い・売り・見送り", "select", True, options=["buy", "sell", "skip"]),
          # Dify refuses an empty choice, so "none" stands for it (a skip has no entry).
          field("entryType", "入り方（成行・指値・逆指値。見送りは none）", "select", options=["none", "market", "limit", "stop"], default="none"),
          field("entry", "入る価格（成行なら不要）", "number"), field("stop", "損切り", "number"), field("target", "利確", "number"),
          field("expiresMinutes", "有効な時間（分。5〜1440）", "number"), field("planId", "使った方針の番号", "text-input", max_length=80),
          field("reason", "理由", "paragraph", True, max_length=2000)]
signal_nodes = [
    node("start", 40, 300, type="start", title="シグナルを受け取る", variables=FIELDS),
    node("body", 340, 300, type="code", title="送る形にする", code_language="python3", code=BODY,
         variables=[{"variable": f["variable"], "value_selector": ["start", f["variable"]], "value_type": "number" if f["type"] == "number" else "string"}
                    for f in FIELDS], outputs={"json": {"type": "string", "children": None}}),
    call(640, "検査して、デモ口座に注文する", "post", "/signals", 115, "{{#body.json#}}"), *result(940, "受付の結果")]


def write(file, name, description, icon, nodes, links, secrets=(), dependencies=()):
    kind = {n["id"]: n["data"]["type"] for n in nodes}
    edges = [{"id": a + "-" + b, "source": a, "sourceHandle": (*how, "source")[0], "target": b, "targetHandle": "target", "type": "custom",
              "zIndex": 0, "data": {"sourceType": kind[a], "targetType": kind[b], "isInIteration": False, "isInLoop": False}}
             for a, b, *how in links]
    app = {"app": {"name": name, "description": description, "icon": icon, "icon_background": "#E4F7F1", "icon_type": "emoji",
                   "mode": "workflow", "use_icon_as_answer_icon": False}, "dependencies": list(dependencies), "kind": "app", "version": "0.7.0",
           "workflow": {"conversation_variables": [], "environment_variables": [
               {"id": str(uuid.uuid5(uuid.NAMESPACE_URL, name + s)), "name": s, "value_type": "secret", "value": "", "description": text, "selector": ["env", s]}
               for s, text in secrets], "features": {},
                        "graph": {"nodes": nodes, "edges": edges, "viewport": {"x": 0, "y": 0, "zoom": 0.7}}}}
    # JSON is valid YAML, so no YAML library is needed here.
    Path(__file__).with_name(file).write_text(json.dumps(app, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


write("make-plan.yml", "[claude・chatgpt] FX 方針づくり", "ナレッジの指示書を読み、ClaudeとChatGPTが相場の方針を1つずつ作る。注文は出さない。", "🧭", nodes,
      (("start", "query"), ("query", "read"), ("read", "collect"), ("collect", "claude"), ("collect", "codex"),
       ("claude", "show"), ("codex", "show"), ("show", "end")))
write("auto-plan.yml", "[claude・chatgpt] FX 方針づくり（自動・3銘柄）", "7:15から6時間ごとに、ClaudeとChatGPTが3銘柄の方針を1つずつ作り、向きをMT4に表示する。注文は出さない。", "⏰", auto_nodes,
      (("start", "symbol"), ("symbol", "query"), ("query", "read"), ("read", "collect"), ("collect", "claude1"), ("collect", "codex1"),
       # one symbol after the other: an AI makes one plan at a time
       *((a + i, b + str(int(i) + 1)) for i in "12" for a in ("claude", "codex") for b in ("claude", "codex")),
       ("claude3", "show"), ("codex3", "show"), ("show", "end")))
write("show-plan.yml", "[muse] FX 最新の方針", "保存してある、まだ有効な方針を返す。AIは呼ばず、注文も出さない。", "📋", show_nodes,
      (("start", "fetch"), ("fetch", "latest"), ("latest", "end")))
for file, name, text, icon, title, path in (
        ("market.yml", "[muse] FX 相場データ", "W1〜M5の足、21・75SMA、手描きラインを返す。AIは呼ばず、注文も出さない。", "📈", "相場データを読む", "/market"),
        ("check.yml", "[muse] FX 価格チェック", "今の価格と、方針の価格帯までの距離だけを数行で返す。AIは呼ばず、注文も出さない。", "📏", "価格帯までの距離を調べる", "/check"),
        ("feedback.yml", "[muse] FX フィードバック", "記録したシグナルと、その後の値動きから計算した結果を返す。実際の注文の結果ではない。", "🔁", "記録と結果を読む", "/feedback")):
    write(file, name, text, icon, [START, call(340, title, "get", path, 115), *result(640, "結果")],
          (("start", "fetch"), ("fetch", "text"), ("text", "end")))
write("signal.yml", "[muse] FX トレード執行（デモ口座）", "ぜじの売買シグナルを検査し、通ったものをMT4のデモ口座に注文する。見送りは記録だけ。", "✍️", signal_nodes,
      (("start", "body"), ("body", "fetch"), ("fetch", "text"), ("text", "end")))

POSITION = '''import json

def main(action, signalId=None, currentStop=None, stop=None, reason=None) -> dict:
    return {"json": json.dumps({"action": action, "signalId": signalId, "currentStop": currentStop, "stop": stop, "reason": reason}, ensure_ascii=False)}
'''
HELD = [field("action", "見る・SLを動かす・途中で決済（そのまま持つなら show だけ）", "select", True, options=["show", "move", "close"], default="show"),
        field("signalId", "ポジションの番号（show で出る S から始まるもの）", "text-input", max_length=80),
        field("currentStop", "直前の show で読んだ「今のSL」（move と close では必須）", "number"),
        field("stop", "新しいSLの価格（move の時だけ）", "number"),
        field("reason", "理由（move と close では必須）", "paragraph", max_length=2000)]
write("positions.yml", "[muse] FX 保有ポジションの見直し", "持っているポジションの損益と今のSLを見る。決まりの中でSLを動かすか、途中で決済する。デモ口座だけ。", "🛡️", [
    node("start", 40, 300, type="start", title="はじめ", variables=HELD),
    node("body", 340, 300, type="code", title="送る形にする", code_language="python3", code=POSITION,
         variables=[{"variable": f["variable"], "value_selector": ["start", f["variable"]], "value_type": "number" if f["type"] == "number" else "string"}
                    for f in HELD], outputs={"json": {"type": "string", "children": None}}),
    call(640, "決まりを確かめて、MT4に伝える", "post", "/positions", 115, "{{#body.json#}}"), *result(940, "ポジションの状態")],
      (("start", "body"), ("body", "fetch"), ("fetch", "text"), ("text", "end")))

NOTES = '''import json

def main(found: list, status: int, body: str) -> dict:
    # A failed run is right here: muse does nothing when it cannot read its instructions.
    whole = {p for p in (item.get("content", "").strip() for item in found) if p.startswith("【ぜじへの指示：いつもの手順】") and p.endswith("【ぜじへの指示 ここまで】")}
    if len(whole) != 1:
        raise ValueError("ナレッジの「ぜじへの指示」が丸ごと届いていません")
    if status != 200:
        raise ValueError("伝言を読めませんでした：" + str(status))
    data = json.loads(body)
    return {"text": "# 新しい伝言（いつもの手順より優先）\\n" + data["text"] + "\\n\\n# いつもの手順\\n" + whole.pop(), "count": data["count"]}
'''
REPLY = '''import json

def main(kind, text) -> dict:
    return {"json": json.dumps({"kind": kind, "text": text}, ensure_ascii=False)}
'''
read = next(n for n in nodes if n["id"] == "read")
fetch = call(940, "新しい伝言を読む", "get", "/notes", 30)
fetch["data"]["params"] = ""
notes_nodes = [
    node("start", 40, 300, type="start", title="はじめ", variables=[]),
    node("query", 340, 300, type="template-transform", title="探す言葉", template="方針 手順 伝言 シグナル 相場 指値 理由 返事", variables=[]),
    dict(read, data={**read["data"], "title": "ナレッジから「ぜじへの指示」を読む", "dataset_ids": [MUSE]}), fetch,
    node("text", 1240, 300, type="code", title="1つにまとめる", code_language="python3", code=NOTES,
         variables=[{"variable": "found", "value_selector": ["read", "result"], "value_type": "array[object]"},
                    {"variable": "status", "value_selector": ["fetch", "status_code"], "value_type": "number"},
                    {"variable": "body", "value_selector": ["fetch", "body"], "value_type": "string"}],
         outputs={"text": {"type": "string", "children": None}, "count": {"type": "number", "children": None}}),
    node("end", 1540, 300, type="end", title="伝言と手順", outputs=[{"variable": v, "value_selector": ["text", v], "value_type": t}
                                                             for v, t in (("text", "string"), ("count", "number"))])]
reply_nodes = [
    node("start", 40, 300, type="start", title="返事を受け取る", variables=[
        field("kind", "種類（report＝報告、idea＝気づき、trouble＝困りごと）", "select", True, options=["report", "idea", "trouble"], default="report"),
        field("text", "内容（2000字まで）", "paragraph", True, max_length=2000)]),
    node("body", 340, 300, type="code", title="送る形にする", code_language="python3", code=REPLY,
         variables=[{"variable": v, "value_selector": ["start", v], "value_type": "string"} for v in ("kind", "text")],
         outputs={"json": {"type": "string", "children": None}}),
    call(640, "書き残す", "post", "/replies", 30, "{{#body.json#}}"), *result(940, "受付の結果")]
write("notes.yml", "[muse] FX 伝言を読む", "ぜじが毎回最初に読む。新しい伝言と、ナレッジ「ぜじへの指示」のいつもの手順を返す。", "📮", notes_nodes,
      (("start", "query"), ("query", "read"), ("read", "fetch"), ("fetch", "text"), ("text", "end")))
write("reply.yml", "[muse] FX 返事を書く", "ぜじが報告、気づき、困りごとを書き残す。注文や設定は変わらない。", "✉️", reply_nodes,
      (("start", "body"), ("body", "fetch"), ("fetch", "text"), ("text", "end")))

LOOK = '''import json

def main(found: list, symbol: str) -> dict:
    whole = {p for p in (item.get("content", "").strip() for item in found) if p.startswith("【振り返りの指示】") and p.endswith("【振り返りの指示 ここまで】")}
    if len(whole) != 1:
        raise ValueError("ナレッジの「FX 振り返りの指示」が丸ごと届いていません")
    text = whole.pop()
    body = lambda **more: json.dumps({"symbol": symbol, "instructions": text, **more}, ensure_ascii=False)
    return {"claude": body(trader="claude"), "codex": body(trader="codex"), "summary": body()}
'''
LOOK3 = LOOK.replace('    body = lambda **more: json.dumps({"symbol": symbol,', '    body = lambda one, **more: json.dumps({"symbol": one,').replace(
    '    return {"claude": body(trader="claude"), "codex": body(trader="codex"), "summary": body()}', '''    names = [s.strip() for s in symbol.split(",")]
    if len(names) != 3:
        raise ValueError("銘柄は3つ書いてください")
    out = {}
    for i, s in enumerate(names, 1):
        out.update({"claude" + str(i): body(s, trader="claude"), "codex" + str(i): body(s, trader="codex"), "summary" + str(i): body(s)})
    return out''')
LOOKED = '''import json

def main(symbol: str, **got) -> dict:
    out, good = [], 0
    for i, one in enumerate(symbol.split(","), 1):
        out.append("# " + one.strip())
        for key, name in (("summary", "まとめ"), ("claude", "Claude"), ("codex", "ChatGPT")):
            try:
                data = json.loads(got[key + str(i)])
            except ValueError:
                data = {}
            good += key == "summary" and bool(data.get("text"))
            out.append(data.get("text") or "## " + name + " は作れませんでした\\n" + str(data.get("error", "")) + "　" + str(data.get("detail", "")))
    return {"text": "\\n\\n---\\n\\n".join(out), "ok": good}
'''


def post(id, x, y, title, path):
    made = http(id, y, title, id)
    return dict(made, position={"x": x, "y": y}, positionAbsolute={"x": x, "y": y}, data={**made["data"], "url": "http://fx-strategy:8090" + path})


NINE = [a + i for i in "123" for a in ("claude", "codex", "summary")]
review_nodes = [
    # 6:30 in Japan, Tuesday to Saturday: the New York day is nearly over, and the next plans are made at 7:15.
    node("start", 40, 300, type="trigger-schedule", title="火〜土 6:30（日本時間）", mode="cron", frequency=None,
         cron_expression="30 6 * * 2-6", visual_config=None, timezone="Asia/Tokyo"),
    THREE,
    node("query", 340, 300, type="template-transform", title="探す言葉", template="振り返り 記録 結果 方針 評価 教訓 まとめ", variables=[]),
    dict(read, data={**read["data"], "title": "ナレッジから振り返りの指示を読む", "dataset_ids": [REVIEW]}),
    node("collect", 940, 300, type="code", title="指示がそろったか確かめる", code_language="python3", code=LOOK3,
         variables=[{"variable": "found", "value_selector": ["read", "result"], "value_type": "array[object]"},
                    {"variable": "symbol", "value_selector": ["symbol", "output"], "value_type": "string"}],
         outputs={k: {"type": "string", "children": None} for k in NINE}),
    *(post(a + i, 640 + 600 * int(i) + (300 if a == "summary" else 0), y, f"{i}つ目の銘柄：{name}", path) for i in "123" for a, y, name, path in (
        ("claude", 180, "Claude が振り返る", "/review"), ("codex", 420, "ChatGPT が振り返る", "/review"), ("summary", 300, "1つにまとめて保存", "/review/summary"))),
    node("show", 3040, 300, type="code", title="読みやすく並べる", code_language="python3", code=LOOKED,
         variables=[{"variable": "symbol", "value_selector": ["symbol", "output"], "value_type": "string"}]
         + [{"variable": k, "value_selector": [k, "body"], "value_type": "string"} for k in NINE],
         outputs={"text": {"type": "string", "children": None}, "ok": {"type": "number", "children": None}}),
    node("end", 3340, 300, type="end", title="振り返り", outputs=[{"variable": v, "value_selector": ["show", v], "value_type": t}
                                                            for v, t in (("text", "string"), ("ok", "number"))])]
write("review.yml", "[claude・chatgpt] FX 振り返り（自動・3銘柄）", "火〜土の6:30に、2人が前の日の記録を銘柄ごとに別々に振り返り、1つにまとめる。まとめは次の方針づくりに渡る。", "🪞", review_nodes,
      (("start", "symbol"), ("symbol", "query"), ("query", "read"), ("read", "collect"), ("collect", "claude1"), ("collect", "codex1"),
       *((a + i, "summary" + i) for i in "123" for a in ("claude", "codex")),
       *(("summary" + i, a + str(int(i) + 1)) for i in "12" for a in ("claude", "codex")), ("summary3", "show"), ("show", "end")))

MEET = LOOK.replace("振り返りの指示", "経験則の会議の指示").replace('"summary": body()}', '"claude2": body(trader="claude"), "codex2": body(trader="codex"), "close": body()}').replace(
    "found: list, symbol: str", "found: list").replace('{"symbol": symbol, "instructions"', '{"instructions"')
MET = '''import json

def main(close: str, claude: str, codex: str, claude2: str, codex2: str, status: int) -> dict:
    read = []
    for body in (close, claude, codex, claude2, codex2):
        try:
            read.append(json.loads(body))
        except ValueError:
            read.append({})
    if status == 200 and not read[0].get("held"):
        return {"text": read[0].get("text", ""), "ok": 1}
    out = [d.get("text") or "## うまくいかなかった所\\n" + str(d.get("error", "")) + "　" + str(d.get("detail", "")) for d in read]
    return {"text": "\\n\\n---\\n\\n".join(out), "ok": 1 if status == 200 else 0}
'''
steps = ("claude", "codex", "claude2", "codex2", "close")
meeting_nodes = [
    # 15 minutes after the review, so that the newest summary is there, and before the plans of 7:15. Saturday sees Friday's trades.
    node("start", 40, 300, type="trigger-schedule", title="火〜土 6:45（日本時間）", mode="cron", frequency=None,
         cron_expression="45 6 * * 2-6", visual_config=None, timezone="Asia/Tokyo"),
    node("query", 340, 300, type="template-transform", title="探す言葉", template="経験則 会議 意見 反論 投票 採用 保留 却下", variables=[]),
    dict(read, data={**read["data"], "title": "ナレッジから会議の指示を読む", "dataset_ids": [MEETING]}),
    node("collect", 940, 300, type="code", title="指示がそろったか確かめる", code_language="python3", code=MEET,
         variables=[{"variable": "found", "value_selector": ["read", "result"], "value_type": "array[object]"}],
         outputs={k: {"type": "string", "children": None} for k in steps}),
    post("claude", 1240, 180, "1回目：Claude の意見と案", "/meeting/propose"), post("codex", 1240, 420, "1回目：ChatGPT の意見と案", "/meeting/propose"),
    post("claude2", 1540, 180, "2回目：Claude の反論と投票", "/meeting/vote"), post("codex2", 1540, 420, "2回目：ChatGPT の反論と投票", "/meeting/vote"),
    post("close", 1840, 300, "票を数えて経験則を決める", "/meeting/close"),
    node("show", 2140, 300, type="code", title="読みやすく並べる", code_language="python3", code=MET,
         variables=[{"variable": k, "value_selector": [k, "body"], "value_type": "string"} for k in steps]
         + [{"variable": "status", "value_selector": ["close", "status_code"], "value_type": "number"}],
         outputs={"text": {"type": "string", "children": None}, "ok": {"type": "number", "children": None}}),
    node("end", 2440, 300, type="end", title="会議の結果", outputs=[{"variable": v, "value_selector": ["show", v], "value_type": t}
                                                              for v, t in (("text", "string"), ("ok", "number"))])]
write("meeting.yml", "[claude・chatgpt] FX 経験則の会議（自動・3銘柄）", "3銘柄合わせて決着した売買が10件溜まるごとに、2人が反論し合って投票し、経験則を決める。2人とも採用としたものだけが次の方針づくりに渡る。", "🗳️", meeting_nodes,
      (("start", "query"), ("query", "read"), ("read", "collect"), ("collect", "claude"), ("collect", "codex"),
       ("claude", "claude2"), ("codex", "claude2"), ("claude", "codex2"), ("codex", "codex2"), ("claude2", "close"), ("codex2", "close"),
       ("close", "show"), ("show", "end")))

page_nodes = [
    node("start", 40, 300, type="trigger-schedule", title="月〜土の毎時25分（日本時間）", mode="cron", frequency=None,
         cron_expression="25 * * * 1-6", visual_config=None, timezone="Asia/Tokyo"),
    node("collect", 340, 300, type="template-transform", title="頼む内容（空）", template="{}", variables=[]),
    dict(post("output", 640, 300, "成績ページを作り直す", "/page"), id="make"),
    node("show", 940, 300, type="code", title="結果を読む", code_language="python3", code=TEXT,
         variables=[{"variable": "status", "value_selector": ["make", "status_code"], "value_type": "number"},
                    {"variable": "body", "value_selector": ["make", "body"], "value_type": "string"}],
         outputs={"text": {"type": "string", "children": None}, "ok": {"type": "number", "children": None}}),
    node("end", 1240, 300, type="end", title="できたページ", outputs=[{"variable": "text", "value_selector": ["show", "text"], "value_type": "string"},
                                                             {"variable": "ok", "value_selector": ["show", "ok"], "value_type": "number"}])]
write("page.yml", "[自動] FX 成績ページ", "毎時25分に、今週の成績のHTMLを作り直す。AIは呼ばず、注文も出さない。", "📊", page_nodes,
      (("start", "collect"), ("collect", "make"), ("make", "show"), ("show", "end")))

# ---- every day at 0:08: the page to GitHub, then the day's result and the link to Discord
PAGES = "https://api.github.com/repos/imokemnpi/running-history/contents/"
KEY = "Authorization:Bearer {{#env.GITHUB_TOKEN#}}\nAccept:application/vnd.github+json\nX-GitHub-Api-Version:2022-11-28"


def github(id, x, title, method, url, body=None):
    """A call to GitHub. When it fails the workflow goes on, so the text still reaches Discord."""
    made = http(id, 300, title, id)
    return dict(made, position={"x": x, "y": 300}, positionAbsolute={"x": x, "y": 300}, data={
        **made["data"], "method": method, "url": url, "headers": KEY, "error_strategy": "default-value",
        "default_value": [{"key": "body", "type": "string", "value": ""}, {"key": "status_code", "type": "number", "value": 0},
                          {"key": "headers", "type": "object", "value": "{}"}],
        "body": {"type": "raw-text", "data": [{"id": "b", "key": "", "type": "text", "value": body}]} if body else {"type": "none", "data": []}})


OLD = '''import json

def main(status: int, body: str, listed: str) -> dict:
    if status != 200:
        raise ValueError("成績ページを作れませんでした")
    file = json.loads(body)["file"]
    try:
        sha = next((f["sha"] for f in json.loads(listed) if f["name"] == file), "")
    except (ValueError, TypeError, KeyError):
        sha = ""
    return {"file": file, "body": json.dumps({"file": file, "sha": sha})}
'''
MESSAGE = '''import json

def main(status: int, body: str, put: int, file: str) -> dict:
    if status != 200:
        raise ValueError("成績の文章を作れませんでした")
    data = json.loads(body)
    link = "https://imokemnpi.github.io/running-history/" + file if put in (200, 201) else "（今日はページを更新できませんでした）"
    return {"text": data["text"] + "\\n" + link, "send": data["active"]}
'''
SENT = '''def main(answer: str, text: str) -> dict:
    if "successfully" not in answer:
        raise ValueError("Discordに送れませんでした。環境変数 DISCORD_WEBHOOK を確かめてください")
    return {"text": text}
'''
DISCORD = "langgenius/discord:0.0.11@c1faacfb6400703b4fa119fabf2d2729bfe64b90f18255ad2ce9ac431193f2cc"
TELL = '''import json

def main(status: int, body: str) -> dict:
    if status != 200:
        raise ValueError("文章を作れませんでした：" + body[:200])
    data = json.loads(body)
    return {"text": data["text"], "send": data["send"]}
'''
code = lambda id, x, title, source, variables, outputs: node(id, x, 300, type="code", title=title, code_language="python3", code=source,
    variables=[{"variable": v, "value_selector": s, "value_type": t} for v, s, t in variables], outputs={k: {"type": t, "children": None} for k, t in outputs})
def discord(x, name):
    return node("discord", x, 220, type="tool", title="Discordに送る", provider_id="langgenius/discord/discord", provider_type="builtin",
         provider_name="langgenius/discord/discord", tool_name="discord_webhook", tool_label="Discord Webhook", tool_description="", is_team_authorization=True,
         plugin_id="langgenius/discord", plugin_unique_identifier=DISCORD, tool_node_version="2", paramSchemas=[], params={}, output_schema=None,
         tool_parameters={"content": {"type": "mixed", "value": "{{#message.text#}}"}, "username": {"type": "mixed", "value": name}},
         tool_configurations={"webhook_url": {"type": "mixed", "value": "{{#env.DISCORD_WEBHOOK#}}"}})


def notice(file, name, about, icon, when, cron, ask, path, condition, sender):
    """A workflow that asks fx-strategy for a text by the clock and posts it to Discord when there is something to say."""
    write(file, name, about, icon, [
        node("start", 40, 300, type="trigger-schedule", title=when, mode="cron", frequency=None, cron_expression=cron, visual_config=None, timezone="Asia/Tokyo"),
        node("collect", 340, 300, type="template-transform", title="頼む内容（空）", template="{}", variables=[]),
        dict(post("output", 640, 300, ask, path), id="made"),
        code("message", 940, "結果を読む", TELL, [("status", ["made", "status_code"], "number"), ("body", ["made", "body"], "string")],
             [("text", "string"), ("send", "number")]),
        node("any", 1240, 300, type="if-else", title=condition, cases=[{"case_id": "true", "id": "true", "logical_operator": "and", "conditions": [
            {"id": "c", "varType": "number", "variable_selector": ["message", "send"], "comparison_operator": "=", "value": "1"}]}]),
        discord(1540, sender),
        dict(code("sent", 1840, "送れたか確かめる", SENT, [("answer", ["discord", "text"], "string"), ("text", ["message", "text"], "string")], [("text", "string")])),
        node("end", 2140, 220, type="end", title="送った文章", outputs=[{"variable": "text", "value_selector": ["sent", "text"], "value_type": "string"}]),
        node("quiet", 1540, 460, type="end", title="送らずに終わる", outputs=[{"variable": "text", "value_selector": ["message", "text"], "value_type": "string"}])],
        (("start", "collect"), ("collect", "made"), ("made", "message"), ("message", "any"), ("any", "discord", "true"), ("any", "quiet", "false"),
         ("discord", "sent"), ("sent", "end")),
        secrets=(("DISCORD_WEBHOOK", "送り先のDiscordのWebhook URL"),),
        dependencies=[{"type": "marketplace", "value": {"marketplace_plugin_unique_identifier": DISCORD}}])


# Ten minutes after the plans: three symbols take one to a few minutes.
notice("directions.yml", "[自動] FX 方向予測（Discord）", "方針づくりの10分後に、2人の方向（W1・D1・H4・H1）をDiscordに送る。作れなかった銘柄も書く。AIは呼ばない。", "🧭",
       "7:25 から6時間ごと（日本時間）", "25 1,7,13,19 * * 1-6", "2人の方向をまとめる", "/directions", "市場が開いている時だけ送る", "FX 方向予測")
notice("moves.yml", "[自動] FX 急変アラート（Discord）", "5分ごとに値動きを調べ、急に動いた時だけDiscordに送る。AIは呼ばない。", "⚡",
       "5分ごと（月〜土）", "1-56/5 * * * 1-6", "急な値動きを探す", "/moves", "急に動いた時だけ送る", "FX 急変アラート")
daily_nodes = [
    node("start", 40, 300, type="trigger-schedule", title="毎日 0:08（日本時間）", mode="cron", frequency=None,
         cron_expression="8 0 * * *", visual_config=None, timezone="Asia/Tokyo"),
    node("collect", 340, 300, type="template-transform", title="頼む内容（空）", template="{}", variables=[]),
    dict(post("output", 640, 300, "成績ページを作り直す", "/page"), id="make"),
    github("list", 940, "GitHubにあるページを調べる", "get", PAGES),
    code("old", 1240, "前の版を探す", OLD, [("status", ["make", "status_code"], "number"), ("body", ["make", "body"], "string"),
                                       ("listed", ["list", "body"], "string")], [("file", "string"), ("body", "string")]),
    node("public", 1540, 300, **{**http("x", 0, "公開用のページを用意する", "x")["data"], "url": "http://fx-strategy:8090/page/public",
         "body": {"type": "raw-text", "data": [{"id": "b", "key": "", "type": "text", "value": "{{#old.body#}}"}]}}),
    github("put", 1840, "GitHubにページを載せる", "put", PAGES + "{{#old.file#}}", "{{#public.body#}}"),
    dict(post("output", 2140, 300, "その日の成績をまとめる", "/daily"), id="daily"),
    code("message", 2440, "文章にリンクを付ける", MESSAGE, [("status", ["daily", "status_code"], "number"), ("body", ["daily", "body"], "string"),
         ("put", ["put", "status_code"], "number"), ("file", ["old", "file"], "string")], [("text", "string"), ("send", "number")]),
    node("any", 2740, 300, type="if-else", title="何かあった日だけ送る", cases=[{"case_id": "true", "id": "true", "logical_operator": "and", "conditions": [
        {"id": "c", "varType": "number", "variable_selector": ["message", "send"], "comparison_operator": "=", "value": "1"}]}]),
    discord(3040, "FX 日次成績"),
    dict(code("sent", 3340, "送れたか確かめる", SENT, [("answer", ["discord", "text"], "string"), ("text", ["message", "text"], "string")], [("text", "string")])),
    node("end", 3640, 220, type="end", title="送った文章", outputs=[{"variable": "text", "value_selector": ["sent", "text"], "value_type": "string"}]),
    node("quiet", 3040, 460, type="end", title="送らずに終わる", outputs=[{"variable": "text", "value_selector": ["message", "text"], "value_type": "string"}])]
write("daily.yml", "[自動] FX 日次成績（Discord）", "毎日0:08に、成績ページをGitHubに載せ、その日の成績とリンクをDiscordに送る。AIは呼ばず、注文も出さない。", "📣", daily_nodes,
      (("start", "collect"), ("collect", "make"), ("make", "list"), ("list", "old"), ("old", "public"), ("public", "put"), ("put", "daily"), ("daily", "message"),
       ("message", "any"), ("any", "discord", "true"), ("any", "quiet", "false"), ("discord", "sent"), ("sent", "end")),
      secrets=(("GITHUB_TOKEN", "running-history だけの鍵。Contents は Read and write"), ("DISCORD_WEBHOOK", "送り先のDiscordのWebhook URL")),
      dependencies=[{"type": "marketplace", "value": {"marketplace_plugin_unique_identifier": DISCORD}}])
