"""Every kind of step, run for real."""

import gzip
import json
import socket
import socketserver
import threading
import time
from datetime import date, timedelta

import pytest

from tests.conftest import make, run
from tests.helpers_xlsx import write_xlsx
from zqautonxg import net, sheets, values


def only_step(record):
    return record["steps"][0]


def test_site_check_reports_only_changes(service, website):
    url = website.page("/shop", "<h1>Open</h1>")
    flow = make(
        service,
        [
            ("check", "site_check", {"url": url}),
            ("only", "decide", {"left": "{{check.changed}}", "rule": "yes"}),
            ("tell", "notify", {"title": "Site", "message": "{{check.message}}"}),
        ],
    )
    assert run(service, flow)["status"] == "stopped"
    website.page("/shop", "broken", status=500)
    assert run(service, flow)["status"] == "success"
    assert run(service, flow)["status"] == "stopped", "the same problem is told once"
    website.page("/shop", "<h1>Open</h1>")
    assert run(service, flow)["status"] == "success"
    messages = [item["body"] for item in service.storage.list_inbox()]
    assert "is working" in messages[0]
    assert "error code 500" in messages[1]
    assert len(messages) == 2


def test_site_check_notices_missing_words_and_no_server(service, website):
    url = website.page("/", "<p>Hello</p>")
    flow = make(service, [("a", "site_check", {"url": url, "must_contain": "Buy now"})])
    output = only_step(run(service, flow))["output"]
    assert output["working"] is False and "missing" in output["message"]
    flow = make(service, [("a", "site_check", {"url": "http://127.0.0.1:9"})])
    output = only_step(run(service, flow))["output"]
    assert output["working"] is False and output["status"] == 0


def test_a_change_is_told_again_if_telling_failed(service, website):
    url = website.page("/", "ok")
    flow = make(
        service,
        [
            ("check", "site_check", {"url": url}),
            ("only", "decide", {"left": "{{check.changed}}", "rule": "yes"}),
            ("mail", "send_email", {"to": "a@example.com", "subject": "x", "message": "y"}),
        ],
    )
    website.page("/", "no", status=503)
    first, second = run(service, flow), run(service, flow)
    assert first["status"] == second["status"] == "failed"
    assert "Set up your email" in second["summary"]


def test_page_watch_shows_what_changed(service, website):
    url = website.page("/p", "<title>Prices</title><p>Tea 1.500</p><p>Coffee 2.000</p>")
    flow = make(service, [("w", "page_watch", {"url": url})])
    assert only_step(run(service, flow))["output"]["changed"] is False
    website.page("/p", "<title>Prices</title><p>Tea 1.750</p><p>Coffee 2.000</p>")
    output = only_step(run(service, flow))["output"]
    assert output["changed"] is True
    assert "New:\nTea 1.750" in output["summary"] and "Gone:\nTea 1.500" in output["summary"]
    assert "Coffee" not in output["summary"]


FEED = """<rss version="2.0"><channel><title>N</title>{}</channel></rss>"""
ITEM = "<item><title>{0}</title><link>https://example.com/{0}</link><guid>{0}</guid></item>"


def test_news_feed_brings_only_new_items(service, website):
    kind = "application/rss+xml"
    url = website.page("/feed", FEED.format(ITEM.format("One") + ITEM.format("Two")), kind=kind)
    flow = make(service, [("n", "news_feed", {"url": url})])
    assert only_step(run(service, flow))["output"]["count"] == 2
    website.page("/feed", FEED.format(ITEM.format("Three") + ITEM.format("One")), kind=kind)
    output = only_step(run(service, flow))["output"]
    assert output["count"] == 1 and output["first_title"] == "Three"


def test_news_feed_refuses_entity_tricks(service, website):
    url = website.page("/feed", '<!DOCTYPE x [<!ENTITY a "b">]><rss>&a;</rss>', kind="text/xml")
    result = run(service, make(service, [("n", "news_feed", {"url": url})]))
    assert result["status"] == "failed" and "not a news feed" in result["summary"]


def test_web_page_picks_out_a_price(service, website):
    url = website.page(
        "/item",
        "<head><title>Lamp</title><script>var x='Price: 1'</script></head>"
        "<body><p>Price: OMR 1,284.500 only</p></body>",
    )
    flow = make(service, [("p", "web_page", {"url": url, "start": "Price:", "end": "only"})])
    output = only_step(run(service, flow))["output"]
    assert output["title"] == "Lamp"
    assert output["picked"] == "OMR 1,284.500" and output["number"] == 1284.5
    assert "var x" not in output["text"]


def test_spreadsheet_finds_due_dates_in_excel(service):
    base = date(1899, 12, 30)
    soon, late, far = (
        (date.today() + timedelta(days=days) - base).days for days in (10, -5, 200)
    )
    write_xlsx(
        service.settings.files_dir / "staff.xlsx",
        [["Name", "Expiry date"], ["Aisha", soon], ["Salim", late], ["Maryam", far], ["Omar", None]],
        date_columns=(1,),
    )
    config = {"file": "staff.xlsx", "rule": "due", "column": "expiry DATE", "value": "30"}
    output = only_step(run(service, make(service, [("s", "spreadsheet", config)])))["output"]
    assert [row["Name"] for row in output["rows"]] == ["Aisha", "Salim"]
    assert output["all_rows"] == 4
    assert output["rows"][0]["Expiry date"] == (date.today() + timedelta(days=10)).isoformat()


def test_spreadsheet_adds_up_and_counts_bad_cells(service):
    (service.settings.files_dir / "costs.csv").write_text(
        'Item,Amount\nTaxi,"OMR 1,200.500"\nLunch,10\nTea,free\n', encoding="utf-8"
    )
    flow = make(service, [("s", "spreadsheet", {"file": "costs.csv", "add_up": "Amount"})])
    output = only_step(run(service, flow))["output"]
    assert output["total"] == 1210.5 and output["not_numbers"] == 1 and output["count"] == 3


def test_spreadsheet_says_which_columns_exist(service):
    (service.settings.files_dir / "a.csv").write_text("One,Two\n1,2\n")
    flow = make(service, [("s", "spreadsheet", {"file": "a.csv", "add_up": "Three"})])
    assert "This file has: One, Two" in run(service, flow)["summary"]


def test_files_outside_the_folder_cannot_be_read(service):
    (service.settings.data_dir / "secret.csv").write_text("a\n1\n")
    for name in ("../secret.csv", "..", "/etc/passwd", ".hidden", "a/b.csv", "C:\\x.csv"):
        flow = make(service, [("s", "spreadsheet", {"file": name})])
        assert "not a usable file name" in run(service, flow)["summary"]


def test_web_request_sends_and_reads_data(service, website):
    url = website.page("/api", '{"rate": 2.6}', kind="application/json")
    flow = make(
        service,
        [
            ("get", "web_request", {"method": "GET", "url": url}),
            ("sum", "calculate", {"sum": "100 * {{get.data.rate}}", "decimals": 2}),
            ("post", "web_request", {"method": "POST", "url": url, "body": '{"total": {{sum.result}}}'}),
        ],
    )
    assert run(service, flow)["status"] == "success"
    assert json.loads(website.received[-1]["body"]) == {"total": 260}


def test_save_to_list_skips_repeats(service):
    columns = [{"name": "Name", "value": "Aisha"}, {"name": "Note", "value": "=1+1"}]
    flow = make(service, [("s", "save_to_list", {"list": "People", "columns": columns})])
    assert only_step(run(service, flow))["output"]["added"] == 1
    assert only_step(run(service, flow))["output"]["added"] == 0
    assert service.storage.count_records("People") == 1


def test_make_file_writes_a_safe_csv(service):
    service.storage.add_records("People", [{"Name": "=HYPERLINK(1)", "Age": -3}], None)
    config = {"name": "Report: {{today}}", "format": "csv", "from": "list", "list": "People"}
    output = only_step(run(service, make(service, [("f", "make_file", config)])))["output"]
    text = (service.settings.files_dir / output["file"]).read_text(encoding="utf-8-sig")
    assert output["file"] == f"Report- {date.today()}.csv"
    assert "'=HYPERLINK(1)" in text and "-3" in text and "'-3" not in text


def test_chat_message_uses_the_right_shape(service, website):
    url = website.page("/hook", "ok")
    for app, key in (("slack", "text"), ("discord", "content")):
        flow = make(service, [("c", "chat_message", {"app": app, "link": url, "message": "Hi"})])
        assert run(service, flow)["status"] == "success"
        assert json.loads(website.received[-1]["body"]) == {key: "Hi"}


class _Mail(socketserver.StreamRequestHandler):
    """Just enough of a mail server to receive a message."""

    def handle(self):
        self.wfile.write(b"220 test\r\n")
        while line := self.rfile.readline():
            word = line.strip().upper()
            if word.startswith(b"DATA"):
                self.wfile.write(b"354 go\r\n")
                body = b""
                while (part := self.rfile.readline()) != b".\r\n":
                    body += part
                self.server.messages.append(body.decode())
                self.wfile.write(b"250 ok\r\n")
            elif word.startswith(b"QUIT"):
                self.wfile.write(b"221 bye\r\n")
                return
            else:
                self.wfile.write(b"250 ok\r\n")


def test_send_email_really_sends(service):
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), _Mail) as server:
        server.messages = []
        threading.Thread(target=server.serve_forever, daemon=True).start()
        service.storage.set_setting(
            "email",
            {"host": "127.0.0.1", "port": server.server_address[1], "security": "none",
             "address": "me@example.com", "name": "Me"},
        )
        config = {"to": "a@example.com; b@example.com", "subject": "Hello {{today}}", "message": "Body text"}
        result = run(service, make(service, [("m", "send_email", config)]))
        server.shutdown()
    assert result["status"] == "success", result["summary"]
    assert "To: a@example.com, b@example.com" in server.messages[0]
    assert f"Subject: Hello {date.today()}" in server.messages[0]


@pytest.mark.parametrize("rule,left,right,expected", [
    ("is", "Yes ", "yes", True), ("is", "1,000", "1000", True), ("is", "INV-7", "RET-7", False),
    ("more", "OMR 12.5", "12", True), ("less", 3, 2, False), ("contains", "Hello World", "world", True),
    ("empty", "", None, True), ("not_empty", [], None, False), ("yes", True, None, True), ("no", False, None, True),
])  # fmt: skip
def test_comparisons(rule, left, right, expected):
    from zqautonxg.blocks import _compare

    assert _compare(left, rule, right) is expected


def test_sums_never_run_code():
    assert values.calculate("(10 + 5) * 1.05") == 15.75
    for text in ("__import__('os')", "2**99999", "a+1", "1/0", "(" * 400, "[1]"):
        with pytest.raises(ValueError):
            values.calculate(text)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://localhost/", "http://10.0.0.1/", "http://169.254.169.254/latest",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/", "http://2130706433/",
    "http://0x7f.1/", "http://127.1/", "http://0177.0.0.1/",
    "file:///etc/passwd", "ftp://example.com/", "http://user:pass@example.com/",
])  # fmt: skip
def test_private_addresses_are_blocked(url):
    with pytest.raises(net.WebError) as caught:
        net.fetch(url, timeout=3)
    assert isinstance(caught.value, net.BlockedAddressError), caught.value


def test_a_redirect_cannot_reach_the_private_network(website, monkeypatch):
    website.page("/go", "", status=302, Location="http://10.0.0.1/admin")
    seen = []
    real = net._is_public
    monkeypatch.setattr(net, "_is_public", lambda ip: seen.append(ip) or ip == "127.0.0.1" or real(ip))
    with pytest.raises(net.BlockedAddressError):
        net.fetch(website.address + "/go")
    assert seen[-1] == "10.0.0.1"


def test_compressed_and_oversized_answers(website):
    url = website.page("/z", gzip.compress(b"hello"), kind="text/plain", **{"Content-Encoding": "gzip"})
    assert net.fetch(url, allow_private=True).text == "hello"
    url = website.page("/big", b"x" * 5000, kind="text/plain")
    with pytest.raises(net.WebError, match="too large"):
        net.fetch(url, allow_private=True, max_bytes=1000)


def test_a_small_answer_that_unpacks_too_large_is_refused(website):
    url = website.page("/bomb", gzip.compress(b"x" * 5000), **{"Content-Encoding": "gzip"})
    with pytest.raises(net.WebError, match="too large"):
        net.fetch(url, allow_private=True, max_bytes=1000)


@pytest.fixture
def raw_site():
    """A server that sends the pieces it is given, with a pause between them."""
    listener = socket.create_server(("127.0.0.1", 0))

    def serve(pieces, pause=0.0):
        def work():
            client, _ = listener.accept()
            with client:
                client.recv(65536)
                for piece in pieces:
                    try:
                        client.sendall(piece)
                    except OSError:
                        return
                    time.sleep(pause)

        threading.Thread(target=work, daemon=True).start()
        return f"http://127.0.0.1:{listener.getsockname()[1]}/"

    yield serve
    listener.close()


@pytest.mark.parametrize("start", [
    b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nX-Slow: ",
])  # fmt: skip
def test_a_very_slow_website_is_cut_off_in_time(raw_site, start):
    url = raw_site([start, *[b"x"] * 200], pause=0.03)
    began = time.monotonic()
    with pytest.raises(net.WebError, match="within 0.4 seconds"):
        net.fetch(url, allow_private=True, timeout=0.4)
    assert time.monotonic() - began < 1.5


def test_pieces_are_put_together_and_half_an_answer_is_refused(raw_site):
    chunked = [b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n", b"3\r\nabc\r\n", b"2\r\nde\r\n0\r\n\r\n"]
    assert net.fetch(raw_site(chunked, 0.02), allow_private=True).body == b"abcde"
    whole = [b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nab", b"cde"]
    assert net.fetch(raw_site(whole, 0.02), allow_private=True).body == b"abcde"
    half = [b"HTTP/1.1 200 OK\r\nContent-Length: 50\r\n\r\nabc"]
    with pytest.raises(net.WebError, match="broke off"):
        net.fetch(raw_site(half), allow_private=True)


def test_small_numbers_are_not_rounded_between_sums(service):
    flow = make(service, [
        ("a", "calculate", {"sum": "1 / 10000000", "decimals": 8}),
        ("b", "calculate", {"sum": "{{a.result}} * 10000000", "decimals": 2}),
    ])  # fmt: skip
    assert run(service, flow)["steps"][1]["output"]["result"] == 1


def test_a_sum_may_be_a_bare_number(service):
    flow = make(service, [("a", "calculate", {"sum": 0})])
    assert only_step(run(service, flow))["output"]["result"] == 0


def test_a_long_list_is_read_whole(service):
    service.storage.add_records("Long", [{"number": str(index)} for index in range(5001)], None)
    assert len(service.storage.list_records("Long")) == 5001
    flow = make(service, [("s", "save_to_list", {
        "list": "Long", "what": "columns", "columns": [{"name": "number", "value": "0"}]})])  # fmt: skip
    run(service, flow)
    assert service.storage.count_records("Long") == 5001


def test_csv_styles_and_damaged_excel(tmp_path):
    path = tmp_path / "a.csv"
    path.write_bytes("Name;Amount\nZoë;1\n".encode("cp1252"))
    assert sheets.read_table(path) == [{"Name": "Zoë", "Amount": "1"}]
    path = tmp_path / "bad.xlsx"
    path.write_bytes(b"not a zip")
    with pytest.raises(sheets.SheetError, match="could not be read"):
        sheets.read_table(path)


def test_dates_put_the_day_first():
    assert values.to_date("05/01/2027") == date(2027, 1, 5)
    assert values.to_date("2027-01-05 10:00") == date(2027, 1, 5)
    assert values.to_date("5 Jan 2027") == date(2027, 1, 5)
    assert values.to_date("soon") is None
