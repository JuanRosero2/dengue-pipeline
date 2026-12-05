"""Server in front of Gemini (proxy/api/plan.js). Gemini is replaced by a fake: no internet."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
PROXY = (ROOT / "proxy" / "api" / "plan.js").as_uri()
CHARTS = ROOT / "web" / "demo" / "charts.js"
PAGE = "https://juanrosero2.github.io"


def _node(code: str) -> Any:
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs Node.js")
    result = subprocess.run(
        [node, "--input-type=module", "-e", code], capture_output=True, text=True, check=True
    )
    return json.loads(result.stdout)


def _call(body: object, *, origin: str = PAGE, key: str = "test-key") -> Any:
    answer = {"candidates": [{"content": {"parts": [{"text": '{"charts":[]}'}]}}]}
    return _node(
        f"""
        process.env.GEMINI_API_KEY = {json.dumps(key)};
        let sent = null;
        globalThis.fetch = async (url, options) => {{
          sent = {{url, headers: options.headers, body: JSON.parse(options.body)}};
          return {{ok: true, json: async () => ({json.dumps(answer)})}};
        }};
        const {{default: handler}} = await import({json.dumps(PROXY)});
        let text = "";
        const response = {{setHeader() {{}}, end(t = "") {{ text = t; }}}};
        await handler({{method: "POST", headers: {{origin: {json.dumps(origin)}}},
          body: {json.dumps(body)}}}, response);
        console.log(JSON.stringify({{status: response.statusCode, text, sent}}));
        """
    )


def test_sends_only_data_names_and_the_request() -> None:
    result = _call({"data": ["sex", "unknown"], "request": "una torta", "figures": [987654]})
    assert result["status"] == 200
    assert result["sent"]["headers"]["x-goog-api-key"] == "test-key"
    sent = json.dumps(result["sent"]["body"], ensure_ascii=False)
    assert "una torta" in sent
    assert "unknown" not in sent
    assert "987654" not in sent
    assert "test-key" not in result["text"] + sent


@pytest.mark.parametrize(
    ("body", "origin", "key", "status"),
    [
        ({"data": ["sex"]}, "https://example.com", "k", 403),
        ({"data": ["unknown"]}, PAGE, "k", 400),
        ({"data": ["sex"], "request": "x" * 201}, PAGE, "k", 400),
        ({"data": ["sex"]}, PAGE, "", 503),
    ],
)
def test_rejects_without_calling_gemini(body: object, origin: str, key: str, status: int) -> None:
    result = _call(body, origin=origin, key=key)
    assert result["status"] == status
    assert result["sent"] is None


def test_uses_the_backup_model_when_the_first_one_fails() -> None:
    answer = {"candidates": [{"content": {"parts": [{"text": '{"charts":[]}'}]}}]}
    result = _node(
        f"""
        process.env.GEMINI_API_KEY = "k";
        const asked = [];
        console.error = () => {{}};
        globalThis.fetch = async url => {{
          asked.push(url.split("/models/")[1].split(":")[0]);
          if (asked.length === 1) return {{ok: false, status: 503, text: async () => "busy"}};
          return {{ok: true, json: async () => ({json.dumps(answer)})}};
        }};
        const {{default: handler}} = await import({json.dumps(PROXY)});
        let text = "";
        const response = {{setHeader() {{}}, end(t = "") {{ text = t; }}}};
        await handler({{method: "POST", headers: {{origin: {json.dumps(PAGE)}}},
          body: {{data: ["sex"]}}}}, response);
        console.log(JSON.stringify({{status: response.statusCode, asked, text}}));
        """
    )
    assert result["status"] == 200
    assert result["asked"] == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert json.loads(result["text"])["model"] == "gemini-3.5-flash-lite"


def test_catalog_matches_the_page() -> None:
    result = _node(
        f"""
        import {{readFileSync}} from "node:fs";
        const page = new Function(readFileSync({json.dumps(str(CHARTS))}, "utf8")
          + "; return Charts;")();
        const server = await import({json.dumps(PROXY)});
        const shape = sets => Object.fromEntries(
          Object.entries(sets).map(([k, v]) => [k, [v.name, v.types]]));
        console.log(JSON.stringify([shape(page.DATASETS), shape(server.DATASETS),
          page.TYPES, server.TYPES]));
        """
    )
    assert result[0] == result[1]
    assert result[2] == result[3]
