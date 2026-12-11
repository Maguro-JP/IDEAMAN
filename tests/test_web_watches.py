"""ブラウザ版の「見に行く先」と状態表示の試験。

旧画面には無かった口（watches の登録・表示、`/api/observe`、
`/api/status`）が、CLI の `ideaman watch` と同じ決まりで動くことを確かめる。
"""

import pytest
from fastapi.testclient import TestClient

from ideaman.app import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    db = tmp_path / "web.db"
    monkeypatch.setenv("IDEAMAN_DB", str(db))
    monkeypatch.setenv("IDEAMAN_STOCK", "0")
    monkeypatch.delenv("IDEAMAN_SCAN_ROOT", raising=False)
    with TestClient(app) as c:
        assert c.app.state.store.path == db
        yield c


def _theme(client, name="配信の仕組み"):
    res = client.post("/api/themes", json={"name": name, "materials": ["通知"]})
    assert res.status_code == 200
    return res.json()


def test_theme_dict_carries_watches(client):
    theme = _theme(client)
    assert theme["watches"] == []


def test_add_and_drop_rss_watch(client):
    theme = _theme(client)
    res = client.post(
        f"/api/themes/{theme['id']}/watches",
        json={"kind": "rss", "location": "https://example.com/feed.xml"},
    )
    assert res.status_code == 200
    watches = res.json()["watches"]
    assert [(w["kind"], w["location"]) for w in watches] == [
        ("rss", "https://example.com/feed.xml")
    ]

    res = client.post(
        f"/api/themes/{theme['id']}/watches/drop",
        json={"location": "https://example.com/feed.xml"},
    )
    assert res.status_code == 200
    assert res.json()["watches"] == []


def test_add_arxiv_watch(client):
    theme = _theme(client)
    res = client.post(
        f"/api/themes/{theme['id']}/watches",
        json={"kind": "arxiv", "location": "cat:cs.AI"},
    )
    assert res.status_code == 200
    assert res.json()["watches"][0]["kind"] == "arxiv"


def test_rss_watch_requires_https(client):
    theme = _theme(client)
    res = client.post(
        f"/api/themes/{theme['id']}/watches",
        json={"kind": "rss", "location": "http://example.com/feed.xml"},
    )
    assert res.status_code == 422


def test_unknown_kind_is_rejected(client):
    theme = _theme(client)
    res = client.post(
        f"/api/themes/{theme['id']}/watches",
        json={"kind": "carrier-pigeon", "location": "どこか"},
    )
    assert res.status_code == 422


def test_watch_for_missing_theme_is_404(client):
    res = client.post(
        "/api/themes/9999/watches",
        json={"kind": "rss", "location": "https://example.com/feed.xml"},
    )
    assert res.status_code == 404


def test_dir_watch_is_closed_without_scan_root(client):
    """Web からは、読ませてよい範囲が設定されていない限りディレクトリを登録できない。"""
    theme = _theme(client)
    res = client.post(
        f"/api/themes/{theme['id']}/watches",
        json={"kind": "dir", "location": "/etc"},
    )
    assert res.status_code == 403


def test_observe_with_no_watches_reads_nothing(client):
    _theme(client)
    res = client.post("/api/observe")
    assert res.status_code == 200
    body = res.json()
    assert body["read"] == 0
    assert body["found"] == []
    assert body["lines"][0] == "読んだ先: 0"


def test_status_reports_provider(client):
    res = client.get("/api/status")
    assert res.status_code == 200
    body = res.json()
    assert "provider" in body
    assert "backends" in body
