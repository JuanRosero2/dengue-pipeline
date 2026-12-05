"""Questions about the figures (web/demo/ask.js) and their server route (proxy/api/ask.js)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
ASK = ROOT / "web" / "demo" / "ask.js"
ROUTE = (ROOT / "proxy" / "api" / "ask.js").as_uri()

#: Two departments, three towns; 2024-03 observed, 2026-03 by department only, 2026-12 forecast.
DATA = """
const towns = [{id:"a", name:"Cali", dept:"d1", pop:1000},
  {id:"b", name:"Buga", dept:"d1", pop:100}, {id:"c", name:"Pasto", dept:"d2", pop:500}];
const values = {"2024-03":{a:50, b:-1, c:20}, "2026-12":{a:80, b:10, c:90}};
const data = {kind:ym => ym === "2026-12" ? "fc" : ym.startsWith("2024") ? "obs" :
    ym.startsWith("2026") ? "obs26" : "none",
  name:ym => ym, selected:() => "2026-12", hospitalYear:"2025", years:[2024, 2026],
  warns:() => false, items:level => level === "municipio" ? towns :
    [{id:"d1", name:"Valle del Cauca", pop:1100}, {id:"d2", name:"Nariño", pop:500}],
  value:(level, item, ym) => values[ym]?.[item.id] ?? null};
const places = {departments:["Valle del Cauca", "Nariño"],
  municipalities:["Cali", "Buga", "Pasto"]};
"""


def _node(code: str, *, module: bool = False) -> Any:
    node = shutil.which("node")
    if node is None:
        pytest.skip("needs Node.js")
    flags = ["--input-type=module"] if module else []
    result = subprocess.run([node, *flags, "-e", code], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def _answer(question: str) -> Any:
    return _node(
        f"const A = require({json.dumps(str(ASK))}); {DATA}"
        f"const q = A.read({json.dumps(question)}, places);"
        "console.log(JSON.stringify({q, r:A.run(q, data)}))"
    )


def test_town_with_most_cases_in_a_month() -> None:
    out = _answer("Dame el municipio con más casos en marzo de 2024")
    assert (out["q"]["level"], out["q"]["top"], out["q"]["month"]) == ("municipio", 1, 3)
    assert [(r["name"], r["value"]) for r in out["r"]["rows"]] == [("Cali", "50 casos")]


def test_hidden_counts_are_never_shown_as_zero() -> None:
    out = _answer("municipios con menos casos en marzo de 2024 en Valle del Cauca")
    assert [(r["name"], r["value"]) for r in out["r"]["rows"]] == [
        ("Buga", "menos de 5"),
        ("Cali", "50 casos"),
    ]


def test_says_there_is_no_data_instead_of_inventing_it() -> None:
    out = _answer("municipio con más casos en marzo de 2026")
    assert "No hay datos" in out["r"]["error"]
    assert "rows" not in out["r"]


def test_a_forecast_is_labelled_as_such() -> None:
    out = _answer("municipio con más casos en diciembre de 2026")
    assert out["r"]["rows"][0]["name"] == "Pasto"
    assert "Pronóstico" in out["r"]["notes"][0]


def test_other_subjects_are_not_answered() -> None:
    assert "Solo puedo responder" in _answer("cuéntame un chiste")["r"]["error"]


@pytest.mark.parametrize(
    ("question", "status", "calls"), [("más casos en 2024", 200, 1), ("x" * 201, 400, 0)]
)
def test_server_sends_only_the_question(question: str, status: int, calls: int) -> None:
    query = json.dumps({"level": "municipio"})
    answer = {"candidates": [{"content": {"parts": [{"text": query}]}}]}
    result = _node(
        f"""
        process.env.GEMINI_API_KEY = "test-key";
        const sent = [];
        globalThis.fetch = async (url, options) => {{
          sent.push(options.body);
          return {{ok: true, json: async () => ({json.dumps(answer)})}};
        }};
        const {{default: handler}} = await import({json.dumps(ROUTE)});
        let text = "";
        const response = {{setHeader() {{}}, end(t = "") {{ text = t; }}}};
        await handler({{method: "POST", headers: {{origin: "https://juanrosero2.github.io"}},
          body: {{question: {json.dumps(question)}, figures: [987654]}}}}, response);
        console.log(JSON.stringify({{status: response.statusCode, sent, text}}));
        """,
        module=True,
    )
    assert result["status"] == status
    assert len(result["sent"]) == calls
    assert all("987654" not in body for body in result["sent"])
