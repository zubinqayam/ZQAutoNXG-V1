"""The web interface, who may use it, and the ready-made automations."""

import json
import re
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import HEADERS, local_client
from zqautonxg.app import create_app
from zqautonxg.blocks import STEPS, TRIGGERS
from zqautonxg.engine import find_problems
from zqautonxg.recipes import RECIPES, suggest

NOTE = {"name": "Note", "steps": [{"id": "n", "type": "notify", "config": {"title": "Hello"}}]}


def finished(client, run_id):
    for _ in range(500):
        run = client.get(f"/api/v1/runs/{run_id}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.01)
    raise AssertionError(run)


def test_make_run_and_delete(client):
    made = client.post("/api/v1/workflows", json=NOTE)
    assert made.status_code == 201
    address = f"/api/v1/workflows/{made.json()['id']}"
    started = client.post(f"{address}/run", json={})
    assert started.status_code == 202
    assert finished(client, started.json()["id"])["status"] == "success"
    assert client.get("/api/v1/inbox").json()[0]["title"] == "Hello"
    overview = client.get("/api/v1/overview").json()
    assert overview["today"] == {"success": 1} and overview["unread"] == 1
    assert client.get(address).json()["last_run"]["status"] == "success"
    assert client.delete(address).status_code == 204
    assert client.get(address).status_code == 404


def test_unfinished_automations_explain_themselves(client):
    made = client.post("/api/v1/workflows", json={"name": "Empty"}).json()
    answer = client.post(f"/api/v1/workflows/{made['id']}/run", json={})
    assert answer.status_code == 422
    assert "Add at least one" in answer.json()["detail"]["message"]
    assert client.post("/api/v1/workflows", json={**NOTE, "status": "on"}).status_code == 422


def test_incoming_link(client):
    recipe = next(item for item in RECIPES if item["id"] == "collect-enquiries")
    body = {key: recipe[key] for key in ("name", "description", "trigger", "steps")}
    made = client.post("/api/v1/workflows", json=body).json()
    form = {"name": "Aisha", "phone": "9", "message": "Hi"}
    hook = made["hook_path"]
    assert client.post(hook, json=form).status_code == 422, "off until it is turned on"
    client.post(f"/api/v1/workflows/{made['id']}/on")
    answer = client.post(hook, data=form)
    assert answer.status_code == 202
    assert finished(client, answer.json()["run_id"])["status"] == "success"
    rows = client.get("/api/v1/lists/rows", params={"name": "Enquiries"}).json()
    assert rows[0]["data"]["Name"] == "Aisha"
    csv = client.get("/api/v1/lists/download", params={"name": "Enquiries"})
    assert "Aisha" in csv.text
    assert client.post("/api/v1/hooks/wrong", json={}).status_code == 404


def test_files(client):
    assert client.put("/api/v1/files/a.csv", content=b"Name,Age\nAli,3\n").status_code == 201
    assert client.get("/api/v1/files").json()["files"][0]["name"] == "a.csv"
    preview = client.get("/api/v1/files/a.csv/preview").json()
    assert preview == {"columns": ["Name", "Age"], "rows": [{"Name": "Ali", "Age": "3"}], "count": 1}
    assert "attachment" in client.get("/api/v1/files/a.csv").headers["content-disposition"]
    for name in ("..%2Fzqautonxg.db", "%2e%2e", ".hidden", "..%5Cx"):
        assert client.get(f"/api/v1/files/{name}").status_code in {400, 404}
        assert client.put(f"/api/v1/files/{name}", content=b"x").status_code in {400, 404, 405}
    assert client.delete("/api/v1/files/a.csv").status_code == 204


def test_the_mail_password_never_comes_back(client):
    email = {"host": "mail.example.com", "user": "me", "password": "hunter2-secret"}
    answer = client.put("/api/v1/settings", json={"email": email})
    assert "hunter2" not in answer.text and answer.json()["email"]["password_saved"] is True
    client.put("/api/v1/settings", json={"email": {**email, "password": None, "name": "Me"}})
    storage = client.app.state.service.storage
    assert storage.get_setting("email")["password"] == "hunter2-secret"
    client.put("/api/v1/settings", json={"email": {**email, "password": None, "host": "evil.example"}})
    assert storage.get_setting("email")["password"] == ""


def test_shared_files_leave_out_private_links(client):
    step = {"id": "c", "type": "chat_message", "config": {"link": "https://hooks.example/SECRET", "message": "Hi"}}
    made = client.post("/api/v1/workflows", json={"name": "Chat", "steps": [step]}).json()
    shared = client.get(f"/api/v1/workflows/{made['id']}/export")
    assert "SECRET" not in shared.text and "Hi" in shared.text


def test_status_tells_the_truth(settings):
    settings.background = True
    with local_client(create_app(settings)) as client:
        for _ in range(100):
            if client.get("/status").json()["status"] == "healthy":
                break
            time.sleep(0.05)
        assert client.get("/status").json()["status"] == "healthy"
        client.app.state.service._stop.set()
        client.app.state.service._thread.join()
        answer = client.get("/status").json()
        assert answer["status"] == "unhealthy"
        assert answer["components"]["clock"]["status"] == "unavailable"


def test_health_and_metrics(client):
    assert client.get("/health").json()["status"] == "healthy"
    assert client.get("/readyz").json()["status"] == "ready"
    assert "zqautonxg_runs_total" in client.get("/metrics").text


# Who may use it ------------------------------------------------------------------


def test_other_computers_are_turned_away(settings):
    app = create_app(settings)
    with local_client(app) as client:
        assert client.get("/api/v1/workflows").status_code == 200
        away = TestClient(app, base_url="http://localhost:8000", client=("192.168.1.9", 1), headers=HEADERS)
        assert away.get("/api/v1/workflows").status_code == 403
        assert away.get("/api/v1/session").json() == {"state": "local"}
        # A website that points its own name at this computer is not let in either.
        rebind = TestClient(app, base_url="http://evil.example", client=("127.0.0.1", 1), headers=HEADERS)
        assert rebind.get("/api/v1/workflows").status_code == 403
        proxied = client.get("/api/v1/workflows", headers={"X-Forwarded-For": "8.8.8.8"})
        assert proxied.status_code == 403


def test_other_websites_cannot_press_buttons(settings):
    app = create_app(settings)
    with TestClient(app, base_url="http://localhost:8000", client=("127.0.0.1", 1)) as client:
        assert client.post("/api/v1/workflows", json=NOTE).status_code == 403
        foreign = {**HEADERS, "Origin": "https://evil.example"}
        assert client.post("/api/v1/workflows", json=NOTE, headers=foreign).status_code == 403
        same = {**HEADERS, "Origin": "http://localhost:8000"}
        assert client.post("/api/v1/workflows", json=NOTE, headers=same).status_code == 201


def test_access_code(settings):
    settings.access_code = "open-sesame-42"
    app = create_app(settings)
    with TestClient(app, base_url="http://office:8000", client=("192.168.1.9", 1), headers=HEADERS) as client:
        assert client.get("/api/v1/workflows").status_code == 401
        assert client.post("/api/v1/session", json={"code": "nope"}).status_code == 401
        assert client.post("/api/v1/session", json={"code": "open-sesame-42"}).status_code == 200
        assert client.get("/api/v1/workflows").status_code == 200
        client.cookies.set("zq_session", "9999999999.forged", domain="office.local", path="/")
        client.cookies.clear()
        assert client.get("/api/v1/workflows").status_code == 401
        for _ in range(9):
            client.post("/api/v1/session", json={"code": "guess"})
        assert client.post("/api/v1/session", json={"code": "open-sesame-42"}).status_code == 429


def test_the_hosted_page_runs_nothing(settings):
    settings.hosted_preview = True
    app = create_app(settings)
    with local_client(app) as client:
        assert app.state.service is None and not settings.data_dir.exists()
        assert client.get("/api/v1/session").json() == {"state": "preview"}
        for path in ("/api/v1/workflows", "/api/v1/settings", "/status", "/docs"):
            assert client.get(path).status_code == 403
        assert client.post("/api/v1/hooks/x", json={}).status_code == 403
        page = client.get("/").text
        assert "/_vercel/insights/script.js" in page
        assert "/_vercel/speed-insights/script.js" in page


def test_the_page_is_protected_and_loads_nothing_from_elsewhere(client):
    page = client.get("/")
    assert "ZQAutoNXG" in page.text and "_vercel" not in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    web = Path(__file__).resolve().parents[1] / "zqautonxg" / "web"
    for path in re.findall(r'(?:src|href)="(/ui/[^"#]+)"', page.text):
        assert client.get(path).status_code == 200, path
    for file in web.glob("*.js"):
        text = file.read_text(encoding="utf-8")
        assert "innerHTML" not in text and "eval(" not in text
        assert "elevenlabs" not in text.lower()


# Ready-made automations -------------------------------------------------------------


def test_recipes_fit_the_catalogue():
    for recipe in RECIPES:
        assert recipe["trigger"]["type"] in TRIGGERS
        blanks = {(item["step"], item["field"]) for item in recipe["ask"]}
        for problem in find_problems(recipe):
            assert (problem["step"], problem["field"]) in blanks, (recipe["id"], problem)
        for step, field in blanks:
            block = STEPS[next(item["type"] for item in recipe["steps"] if item["id"] == step)]
            assert field in {item.key for item in block.fields}


@pytest.mark.parametrize("words,recipe,check", [
    ("Tell me if my website example.com goes down every 10 minutes", "website-down",
     lambda r: r["steps"][0]["config"]["url"] == "https://example.com" and r["trigger"]["config"]["interval"] == 10),
    ("warn me 2 weeks before staff licences expire, every sunday at 7:30 am", "expiry-dates",
     lambda r: r["steps"][0]["config"]["value"] == "14" and r["trigger"]["config"] == {"every": "week", "days": ["sun"], "time": "07:30", "catch_up": True}),
    ("Remind me to pay the rent every month on the 25th at 9am", "reminder",
     lambda r: r["steps"][0]["config"]["title"] == "Pay the rent" and r["trigger"]["config"]["day_of_month"] == 25 and r["trigger"]["config"]["time"] == "09:00"),
    ("news about solar power every morning", "news-digest",
     lambda r: r["steps"][0]["config"]["words"] == "solar power" and r["trigger"]["config"]["time"] == "08:00"),
    ("Is www.example.com working? Check every 5 min", "website-down",
     lambda r: r["steps"][0]["config"]["url"] == "https://www.example.com" and r["trigger"]["config"]["interval"] == 5),
    ("add up my expenses spreadsheet", "add-up-files", lambda r: True),
    ("email me@example.com when the price on https://shop.example/lamp changes", "page-change",
     lambda r: r["steps"][-1]["type"] == "send_email" and r["steps"][0]["config"]["url"] == "https://shop.example/lamp"),
])  # fmt: skip
def test_plain_words(words, recipe, check):
    found = suggest(words)
    assert found["id"] == recipe and check(found), found


def test_words_that_match_nothing():
    assert suggest("make me a sandwich") is None


def test_the_example_in_the_documentation_works(client):
    page = (Path(__file__).parent.parent / "docs/API_REFERENCE.md").read_text("utf-8")
    example = json.loads(page.split("```json")[1].split("```")[0])
    made = client.post("/api/v1/workflows", json=example)
    assert made.status_code == 201 and made.json()["problems"] == [], made.text
    assert made.json()["when"] == "Every day at 08:00"


def test_long_nonsense_is_matched_quickly():
    started = time.perf_counter()
    for text in ("remind me every " + " " * 480, "remind " + "+" * 490, "expire " + "9" * 490, "news about " + "a " * 240):
        suggest(text)
    assert time.perf_counter() - started < 1
