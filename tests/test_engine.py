"""Runs, schedules, files and what happens when things go wrong."""

import time
from datetime import datetime, timedelta

import pytest

from tests.conftest import finish, make, run
from zqautonxg import schedule
from zqautonxg.engine import BusyError, NotReadyError, find_problems
from zqautonxg.service import Service


def wait_for(test, seconds=10):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if value := test():
            return value
        time.sleep(0.01)
    raise AssertionError("It did not happen in time")


def test_the_time_taken_is_measured(service):
    flow = make(service, [("w", "wait", {"amount": 0.3, "unit": "seconds"})])
    result = run(service, flow)
    # The clock of Windows moves in steps of up to 16 ms.
    assert 280 <= result["duration_ms"] < 3000
    assert result["steps"][0]["duration_ms"] >= 280


def test_a_failed_step_stops_the_rest(service, website):
    website.page("/x", "", status=500)
    flow = make(
        service,
        [
            ("a", "web_page", {"url": website.address + "/x"}),
            ("b", "notify", {"title": "never"}),
        ],
    )
    result = run(service, flow)
    assert result["status"] == "failed"
    assert [step["status"] for step in result["steps"]] == ["failed", "skipped"]
    run(service, flow)
    inbox = service.storage.list_inbox()
    assert len(inbox) == 1 and "could not finish" in inbox[0]["title"], "told once, not each time"


def test_carry_on_after_a_problem(service, website):
    flow = make(
        service,
        [
            ("a", "web_page", {"url": website.address + "/none"}, {"on_error": "continue"}),
            ("b", "notify", {"title": "Title: {{a.title}}"}),
        ],
    )
    result = run(service, flow)
    assert result["status"] == "partial"
    assert service.storage.list_inbox()[0]["title"] == "Title:"


def test_trying_again(service, website):
    url = website.page("/x", "", status=503)
    flow = make(service, [("a", "web_page", {"url": url}, {"retries": 1})])
    first = service.run_now(flow["id"])
    wait_for(lambda: len(website.received) == 1)
    website.page("/x", "fine")
    result = finish(service, first["id"])
    assert result["status"] == "success" and result["steps"][0]["attempts"] == 2


def test_a_practice_run_changes_nothing(service, website):
    url = website.page("/hook", "ok")
    flow = make(
        service,
        [
            ("d", "decide", {"left": "no", "rule": "yes"}),
            ("a", "save_to_list", {"list": "L", "columns": [{"name": "a", "value": "1"}]}),
            ("b", "make_file", {"name": "f", "content": "x"}),
            ("c", "chat_message", {"link": url, "message": "File {{b.file}}, rows {{a.size}}"}),
            ("e", "notify", {"title": "t"}),
        ],
    )
    result = run(service, flow, practice=True)
    assert result["status"] == "success", result["summary"]
    assert {step["status"] for step in result["steps"]} == {"practice"}
    assert not website.received and not service.storage.list_inbox()
    assert not service.storage.list_lists() and not list(service.settings.files_dir.iterdir())
    assert service.storage.last_runs() == {}


def test_stopping_and_no_double_runs(service):
    flow = make(service, [("w", "wait", {"amount": 60}), ("n", "notify", {"title": "x"})])
    first = service.run_now(flow["id"])
    with pytest.raises(BusyError):
        service.run_now(flow["id"])
    assert service.engine.cancel(first["id"])
    result = finish(service, first["id"], 5)
    assert result["status"] == "cancelled" and not service.storage.list_inbox()


def test_problems_are_named_in_plain_words(service):
    flow = make(
        service,
        [
            ("a", "web_page", {}),
            ("b", "notify", {"title": "{{later.text}} {{a.wrong}}"}),
            ("c", "nonsense", {}),
        ],
    )
    messages = [item["message"] for item in find_problems(flow)]
    assert "Web page address: fill this in." in messages
    assert any("later.text" in text for text in messages)
    assert any("a.wrong" in text for text in messages)
    with pytest.raises(NotReadyError):
        service.run_now(flow["id"])
    with pytest.raises(NotReadyError):
        service.turn_on(flow["id"])


def test_next_run_times():
    now = datetime(2026, 12, 30, 23, 30)  # a Wednesday
    at = lambda config: schedule.next_run(config, now)  # noqa: E731
    assert at({"every": "minutes", "interval": 5}) == datetime(2026, 12, 30, 23, 35)
    assert at({"every": "day", "time": "08:00"}) == datetime(2026, 12, 31, 8)
    assert at({"every": "week", "days": ["sun", "wed"], "time": "23:30"}) == datetime(2027, 1, 3, 23, 30)
    assert at({"every": "month", "day_of_month": 31, "time": "09:00"}) == datetime(2026, 12, 31, 9)
    february = datetime(2027, 2, 1)
    assert schedule.next_run({"every": "month", "day_of_month": 31, "time": "09:00"}, february) == datetime(2027, 2, 28, 9)
    for bad in ({"every": "minutes", "interval": 0}, {"every": "day", "time": "25:00"}, {"every": "week", "days": []}):
        with pytest.raises(ValueError):
            at(bad)


def every_day(**extra):
    return {"type": "schedule", "config": {"every": "day", "time": "08:00", **extra}}


def runs_of(service, flow):
    return service.storage.list_runs(flow["id"])


def test_a_schedule_starts_a_run_on_time_and_once(service):
    flow = service.turn_on(make(service, [("n", "notify", {"title": "x"})], every_day())["id"])
    due = datetime.fromisoformat(flow["next_run"])
    service.tick(due - timedelta(seconds=1))
    assert not runs_of(service, flow)
    service.tick(due + timedelta(seconds=1))
    service.tick(due + timedelta(seconds=2))
    (only,) = runs_of(service, flow)
    assert finish(service, only["id"])["started_by"] == "its schedule"
    following = datetime.fromisoformat(service.storage.get_workflow(flow["id"])["next_run"])
    assert following.date() == due.date() + timedelta(days=1)


@pytest.mark.parametrize("catch_up", [True, False])
def test_missed_runs_are_admitted(service, catch_up):
    flow = make(service, [("n", "notify", {"title": "x"})], every_day(catch_up=catch_up))
    flow = service.turn_on(flow["id"])
    service.tick(datetime.fromisoformat(flow["next_run"]) + timedelta(days=3))
    assert len(runs_of(service, flow)) == int(catch_up)
    if catch_up:
        finish(service, runs_of(service, flow)[0]["id"])
    assert any("the app was not running" in item["message"] for item in service.storage.list_logs())


def test_a_new_file_starts_a_run_but_its_own_files_do_not(service):
    folder = service.settings.files_dir
    (folder / "old.csv").write_text("Amount\n1\n")
    flow = make(
        service,
        [
            ("s", "spreadsheet", {"file": "{{trigger.file}}", "add_up": "Amount"}),
            ("f", "make_file", {"name": "out", "format": "csv", "from": "step", "rows": "{{s.rows}}"}),
        ],
        {"type": "new_file", "config": {"kind": "sheet"}},
    )
    service.turn_on(flow["id"])
    for _ in range(3):
        service.tick()
    assert not runs_of(service, flow), "files that were already there are not new"
    (folder / "new.csv").write_text("Amount\n5\n7\n")
    (folder / "notes.txt").write_text("x")
    for _ in range(12):
        service.tick()
        wait_for(lambda: not service.engine.is_active(flow["id"]))
    (only,) = runs_of(service, flow)
    result = service.storage.get_run(only["id"])
    assert result["status"] == "success" and result["steps"][0]["output"]["total"] == 12


def test_data_and_cut_off_runs_survive_a_restart(settings):
    first = Service(settings)
    first.open()
    flow = make(first, [("n", "notify", {"title": "x"})], every_day())
    first.turn_on(flow["id"])
    cut = first.storage.create_run(flow, "you", False)
    first.close()
    second = Service(settings)
    second.open()
    assert second.storage.get_workflow(flow["id"])["status"] == "on"
    assert second.storage.get_run(cut["id"])["status"] == "interrupted"
    second.close()


def test_the_real_clock_thread_starts_runs(settings):
    settings.background = True
    service = Service(settings)
    service.open()
    try:
        flow = make(service, [("n", "notify", {"title": "Ding"})], every_day())
        service.turn_on(flow["id"])
        service.storage.set_next_run(flow["id"], datetime.now().astimezone().isoformat())
        wait_for(lambda: service.storage.list_inbox())
        wait_for(lambda: service.clock_running)
    finally:
        service.close()


def test_earlier_versions_can_be_brought_back(service):
    flow = make(service, [("n", "notify", {"title": "First"})])
    service.save(flow["id"], {"steps": [{"id": "n", "type": "notify", "config": {"title": "Second"}}]})
    (version,) = service.storage.list_versions(flow["id"])
    restored = service.storage.restore_version(flow["id"], version["id"])
    assert restored["steps"][0]["config"]["title"] == "First"


def test_an_edit_that_breaks_it_turns_it_off(service):
    flow = make(service, [("n", "notify", {"title": "x"})], every_day())
    service.turn_on(flow["id"])
    assert service.save(flow["id"], {"steps": []})["status"] == "off"


def test_a_replaced_step_does_not_use_what_the_old_one_remembered(service, website):
    page = website.page("/a", "<p>One</p>")
    flow = make(service, [("step1", "site_check", {"url": page})])
    assert run(service, flow)["status"] == "success"
    watch = {"id": "step1", "type": "page_watch", "name": "", "config": {"url": page}, "retries": 0, "on_error": "stop"}
    service.save(flow["id"], {"steps": [watch]})
    first = run(service, service.storage.get_workflow(flow["id"]))
    assert first["status"] == "success" and "First look" in first["steps"][0]["output"]["summary"]
    # Another page is a new start too, and not a change.
    watch["config"] = {"url": website.page("/b", "<p>Two</p>")}
    service.save(flow["id"], {"steps": [watch]})
    other = run(service, service.storage.get_workflow(flow["id"]))
    assert other["steps"][0]["output"]["changed"] is False


@pytest.mark.parametrize("kind,old", [
    ("page_watch", {"lines": ["One"]}), ("site_check", {"working": True}), ("news_feed", ["item-1"]),
])  # fmt: skip
def test_what_version_7_0_0_remembered_does_no_harm(service, website, kind, old):
    page = website.page("/f", "<rss><channel><item><title>A</title><guid>item-1</guid></item></channel></rss>")
    flow = make(service, [("s", kind, {"url": page})])
    service.storage.remember(flow["id"], "s", old)
    assert [run(service, flow)["status"] for _ in range(2)] == ["success", "success"]
