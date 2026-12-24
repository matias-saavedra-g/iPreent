import json
import urllib.request

import pytest

from ipreent.desktop.server import Server


class FakeWorker:
    def __init__(self):
        self.jobs = {}

    def feed(self, lines):
        self.jobs[1] = {"id": 1, "label": "Feed paper", "state": "queued", "error": None}
        return 1


DEFAULTS = {"dither": "atkinson", "darkness": 3, "brightness": 0, "contrast": 100, "trim": True, "rotate": True}


@pytest.fixture
def server():
    worker, queued = FakeWorker(), []

    def print_items(label, make_items, opts):
        jid = len(worker.jobs) + 1
        worker.jobs[jid] = {"id": jid, "label": label, "state": "queued", "error": None}
        queued.append((label, make_items(384), opts))
        return jid
    s = Server(worker, print_items, lambda: DEFAULTS)
    yield s, queued
    s.stop()


def call(port, path, body=None, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def test_local_print_text_and_options(server):
    s, queued = server
    assert s.start("127.0.0.1", 0, "tok")
    port = s.httpd.server_address[1]
    code, job = call(port, "/text?darkness=5&copies=2", b"hello")
    assert code == 200 and job["state"] == "queued"
    label, items, opts = queued[0]
    assert opts["darkness"] == 5 and opts["copies"] == 2 and items[0][1] is True
    assert call(port, "/text?darkness=9", b"x")[0] == 400
    assert call(port, f"/jobs/{job['id']}")[1]["label"] == "API text"


def test_network_mode_needs_token(server):
    s, _ = server
    assert s.start("0.0.0.0", 0, "secret")
    port = s.httpd.server_address[1]
    assert call(port, "/status")[0] == 401
    assert call(port, "/status", headers={"Authorization": "Bearer wrong"})[0] == 401
    assert call(port, "/status", headers={"Authorization": "Bearer secret"})[0] == 200
    assert call(port, "/status?token=secret")[0] == 200


def test_print_detects_image(server):
    import io
    from PIL import Image
    s, queued = server
    s.start("127.0.0.1", 0, "")
    buf = io.BytesIO()
    Image.new("L", (50, 50), 0).save(buf, "PNG")
    code, _ = call(s.httpd.server_address[1], "/print", buf.getvalue(), {"Content-Type": "image/png"})
    assert code == 200 and queued[0][1][0][1] is False


def test_receipt_endpoint(server):
    s, queued = server
    s.start("127.0.0.1", 0, "")
    port = s.httpd.server_address[1]
    body = json.dumps({"business": "MT", "items": [{"name": "Café", "price": 1800, "qty": 2}]}).encode()
    code, job = call(port, "/receipt", body, {"Content-Type": "application/json"})
    assert code == 200 and job["total"] == 3600 and len(job["number"]) == 12
    assert queued[0][0] == "API receipt $3.600" and queued[0][1][0][0].width == 384
    assert call(port, "/receipt", b'{"items": []}')[0] == 400
    assert call(port, "/receipt", b"not json")[0] == 400


def test_local_mode_refuses_web_pages_and_rebinding(server):
    s, queued = server
    assert s.start("127.0.0.1", 0, "tok")
    port = s.httpd.server_address[1]
    code, err = call(port, "/text", b"drive-by", {"Origin": "https://evil.example"})
    assert code == 403 and "web pages" in err["error"]
    code, _ = call(port, "/status", None, {"Host": "evil.example:8787"})
    assert code == 403
    code, _ = call(port, "/text", b"script", {"Host": f"localhost:{port}"})
    assert code == 200 and len(queued) == 1


def test_templates_list_and_print(server, tmp_path):
    pytest.importorskip("resvg_py")
    s, queued = server
    assert s.start("127.0.0.1", 0, "tok")
    port = s.httpd.server_address[1]
    code, items = call(port, "/templates")
    assert code == 200 and any(t["id"] == "big-heart" for t in items)
    code, job = call(port, "/template", json.dumps({"name": "big-heart", "values": {"message": "hola"}}).encode(),
                     {"Content-Type": "application/json"})
    assert code == 200 and job["label"] == "API Big heart" and queued[-1][1][0][0].width == 384
    assert call(port, "/template?name=to-do", "Leche".encode())[0] == 200
    assert call(port, "/template", b'{"name": "big-heart", "values": {"nope": "x"}}')[0] == 400
    assert call(port, "/template", b'{"name": "zzz"}')[0] == 404
    svg = tmp_path / "x.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
    assert call(port, "/template", json.dumps({"name": str(svg)}).encode())[0] == 404   # no file paths


def test_templates_search(server):
    s, _ = server
    assert s.start("127.0.0.1", 0, "tok")
    port = s.httpd.server_address[1]
    code, hits = call(port, "/templates?q=gatito")
    assert code == 200 and (hits[0]["id"], hits[0]["similar"]) == ("cat-stamp", False) and hits[0]["fields"]
    assert hits[-1]["similar"] is True
    assert call(port, "/templates?q=cumplea%C3%B1os")[1][0]["id"] == "birthday"
    assert call(port, "/templates?q=xqzwvk") == (200, [])
    everything = call(port, "/templates")[1]
    assert call(port, "/templates?q=%20")[1] == everything and "similar" not in everything[0]


def test_codes(server):
    s, queued = server
    assert s.start("127.0.0.1", 0, "tok")
    port = s.httpd.server_address[1]
    as_json = {"Content-Type": "application/json"}

    def post(path, obj):
        return call(port, path, json.dumps(obj).encode(), as_json)
    code, kinds = call(port, "/codes")
    assert code == 200 and {"wifi", "ean13"} <= {k["id"] for k in kinds}
    assert call(port, "/qr", b"https://example.com")[0] == 200                          # as before: plain text
    assert call(port, "/barcode", b"ORDER-12345")[0] == 200
    assert post("/qr", {"text": "hola"})[0] == 200 and post("/barcode", {"text": "A-1"})[0] == 200
    assert post("/qr", {"type": "wifi", "ssid": "Casa", "password": "clave1234", "hidden": True, "details": True})[0] == 200
    assert post("/barcode", {"type": "ean13", "data": 400638133393, "size": "small", "caption": "Tea"})[0] == 200
    assert len(queued) == 6 and all(items[0][0].width == 384 for _, items, _ in queued)
    code, err = post("/barcode", {"type": "ean13", "data": "4006381333930"})
    assert code == 400 and "should be 1" in err["error"]
    for path, bad in (("/qr", {"type": "ean13"}), ("/qr", {"type": "wifi"}), ("/qr", {"text": "x", "size": "huge"}), ("/qr", [])):
        assert post(path, bad)[0] == 400, bad
    assert call(port, "/qr", b"  ")[0] == 400 and len(queued) == 6
