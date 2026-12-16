"""Write make-plan.yml, the Dify workflow "FX 方針づくり". python -X utf8 build.py <knowledge id>
The method and the instructions are not in here: the workflow reads them from Dify's knowledge on every run."""
import json, sys
from pathlib import Path
DATASET = sys.argv[1] if len(sys.argv) > 1 else "00000000-0000-0000-0000-000000000000"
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
def node(id, x, y, **data):
    return {"id": id, "type": "custom", "position": {"x": x, "y": y}, "positionAbsolute": {"x": x, "y": y}, "width": 244, "height": 90,
            "sourcePosition": "right", "targetPosition": "left", "data": {"desc": "", "selected": False, **data}}
def http(id, y, title, key):
    return node(id, 1240, y, type="http-request", title=title, method="post", url="http://fx-strategy:8090/plan",
                authorization={"type": "no-auth", "config": None}, headers="Content-Type:application/json", params="",
                body={"type": "raw-text", "data": [{"id": "b", "key": "", "type": "text", "value": "{{#collect." + key + "#}}"}]},
                timeout={"connect": 10, "read": 200, "write": 20, "max_connect_timeout": 0, "max_read_timeout": 0, "max_write_timeout": 0},
                retry_config={"retry_enabled": False, "max_retries": 1, "retry_interval": 1000}, variables=[])
nodes = [
    node("start", 40, 300, type="start", title="はじめ（銘柄を選ぶ）", variables=[{"variable": "symbol", "label": "銘柄", "type": "select",
         "required": True, "options": ["GBPUSD#", "USDJPY#", "GOLD#"], "default": "GBPUSD#", "max_length": 48}]),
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
kind = {n["id"]: n["data"]["type"] for n in nodes}
edges = [{"id": a + "-" + b, "source": a, "sourceHandle": "source", "target": b, "targetHandle": "target", "type": "custom", "zIndex": 0,
          "data": {"sourceType": kind[a], "targetType": kind[b], "isInIteration": False, "isInLoop": False}}
         for a, b in (("start", "query"), ("query", "read"), ("read", "collect"), ("collect", "claude"), ("collect", "codex"),
                      ("claude", "show"), ("codex", "show"), ("show", "end"))]
app = {"app": {"name": "FX 方針づくり", "description": "ナレッジの指示書を読み、ClaudeとChatGPTが相場の方針を1つずつ作る。注文は出さない。",
               "icon": "🧭", "icon_background": "#E4F7F1", "icon_type": "emoji", "mode": "workflow", "use_icon_as_answer_icon": False},
       "dependencies": [], "kind": "app", "version": "0.7.0",
       "workflow": {"conversation_variables": [], "environment_variables": [], "features": {}, "graph": {"nodes": nodes, "edges": edges,
                    "viewport": {"x": 0, "y": 0, "zoom": 0.7}}}}
# JSON is valid YAML, so no YAML library is needed here.
Path(__file__).with_name("make-plan.yml").write_text(json.dumps(app, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
