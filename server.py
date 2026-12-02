"""票据自动赎回备款试算 —— Flask 离线网页服务。

运行：
    python server.py            # 本地 http://127.0.0.1:8000
    docker compose up --build  # 容器内监听 8000

页面本身不引用任何外部 CDN/字体/脚本，断网可用；Docker 构建时才需要拉取
Flask 依赖。
"""

from __future__ import annotations

import os

from flask import Flask, jsonify, render_template, request

from sample_data import SAMPLE_PAYLOAD
from solver import InputError, solve_payload

app = Flask(__name__)
try:  # 让 /api/solve 的中文原因以原生 UTF-8 返回（Flask 3）
    app.json.ensure_ascii = False
except Exception:  # 旧版 Flask 回退
    app.config["JSON_AS_ASCII"] = False


@app.get("/")
def index():
    # 样例以内嵌 JSON 形式下发，页面首屏即有可编辑数据，且无需额外请求。
    return render_template("index.html", sample=SAMPLE_PAYLOAD)


@app.get("/api/sample")
def api_sample():
    return jsonify(SAMPLE_PAYLOAD)


@app.get("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.post("/api/solve")
def api_solve():
    payload = request.get_json(force=True, silent=True)
    if not isinstance(payload, dict):
        return jsonify({"status": "invalid", "errors": ["请求体必须是 JSON 对象"]}), 400
    try:
        result = solve_payload(payload)
    except InputError as exc:
        return jsonify({"status": "invalid", "errors": exc.errors}), 422
    # status 为 ok / conflict 均返回 200，由前端按“冲突只报冲突”渲染。
    return jsonify(result)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8000"))
    app.run(host="0.0.0.0", port=port, debug=False)
