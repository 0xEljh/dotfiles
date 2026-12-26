from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import personal_telegram_bot.digests as digests
from bot_test_helpers import capture_sends, make_config
from personal_telegram_bot.formatters import format_papers
from personal_telegram_bot.providers import paper_inbox

TZ = ZoneInfo("Asia/Singapore")
NOW = datetime(2026, 7, 4, 9, 0, tzinfo=TZ)  # ISO week 2026-W27
NEXT_WEEK = NOW + timedelta(days=7)


def _cfg(tmp_path, **overrides):
    settings = {
        "notion_token": "ntn",
        "paper_inbox_datasource_id": "papers-ds",
        "paper_inbox_url": "https://notion.so/paper-inbox",
    }
    return make_config(tmp_path, **(settings | overrides))


def _stub_pending(monkeypatch, titles):
    monkeypatch.setattr(paper_inbox, "fetch_pending", lambda *a, **k: list(titles))


def _fail_fetch(*a, **k):
    raise AssertionError("fetch_pending must not be called when unconfigured")


def test_sends_once_then_dedupes_within_iso_week(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    sent = capture_sends(monkeypatch)
    _stub_pending(monkeypatch, ["Attention Is All You Need", "Mamba"])

    first = digests.deliver_papers_digest(cfg, trigger="timer", now=NOW)
    second = digests.deliver_papers_digest(cfg, trigger="timer", now=NOW)
    next_week = digests.deliver_papers_digest(cfg, trigger="timer", now=NEXT_WEEK)

    assert first is True
    assert second is False
    assert next_week is True
    assert len(sent) == 2
    assert "week 27" in sent[0]
    assert "2 papers to review" in sent[0]
    assert "Attention Is All You Need" in sent[0]


def test_dry_run_prints_but_does_not_send_or_record(tmp_path, monkeypatch, capsys):
    cfg = _cfg(tmp_path)
    sent = capture_sends(monkeypatch)
    _stub_pending(monkeypatch, ["Mamba"])

    assert digests.deliver_papers_digest(cfg, trigger="timer", dry_run=True, now=NOW) is True
    assert sent == []
    assert "Mamba" in capsys.readouterr().out
    assert digests.deliver_papers_digest(cfg, trigger="timer", now=NOW) is True
    assert len(sent) == 1


def test_missing_datasource_returns_false_without_sending(tmp_path, monkeypatch, capsys):
    cfg = _cfg(tmp_path, paper_inbox_datasource_id=None)
    sent = capture_sends(monkeypatch)
    monkeypatch.setattr(paper_inbox, "fetch_pending", _fail_fetch)

    assert digests.deliver_papers_digest(cfg, trigger="timer", now=NOW) is False
    assert sent == []
    assert "not configured" in capsys.readouterr().out


def test_missing_notion_token_returns_false_without_sending(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, notion_token=None)
    sent = capture_sends(monkeypatch)
    monkeypatch.setattr(paper_inbox, "fetch_pending", _fail_fetch)

    assert digests.deliver_papers_digest(cfg, trigger="timer", now=NOW) is False
    assert sent == []


def test_zero_pending_sends_clear_one_liner(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    sent = capture_sends(monkeypatch)
    _stub_pending(monkeypatch, [])

    assert digests.deliver_papers_digest(cfg, trigger="timer", now=NOW) is True
    assert len(sent) == 1
    assert "Paper inbox clear" in sent[0]


def test_format_papers_escapes_and_links():
    out = format_papers(
        ["Q&A over graphs"],
        "week 27",
        board_url="https://notion.so/inbox?x=1&y=2",
        log_url="https://0xeljh.com/posts",
    )
    assert "1 paper to review · week 27" in out
    assert "• Q&amp;A over graphs" in out
    assert "https://notion.so/inbox?x=1&amp;y=2" in out
    assert "https://0xeljh.com/posts" in out


def test_papers_preview_is_short_and_retains_inbox_when_titles_are_long():
    titles = [f"Paper {i} " + "<&" * 400 for i in range(20)]
    out = format_papers(titles, "week 27", board_url="https://notion.so/inbox")
    assert len(out) <= 3900
    assert "20 papers to review" in out
    assert "more in the paper inbox" in out
    assert out.endswith('<a href="https://notion.so/inbox">Paper inbox</a>')
    assert "<blockquote expandable>" in out
    assert out.count("<blockquote") == out.count("</blockquote>") == 1
