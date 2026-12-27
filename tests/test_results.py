"""Tests for scoring, comparison, reports and the command line."""

import copy

import pytest

from site_health import cli
from site_health.history import compare, load_previous
from site_health.models import CrawlResult, Issue, Page
from site_health.report import html_report
from site_health.scoring import calculate_scores

HOME = "https://site.test/"


def issue(code="missing-title", category="seo", severity="high", url=HOME, message="m"):
    return Issue(code, category, severity, url, message, "fix")


def scan(issues=(), pages=(HOME,), checked=(HOME,), not_checked=(), overall=80):
    return {
        "format": 1, "url": HOME, "scanned_at": "2026-01-01 10:00 UTC", "seconds": 1,
        "scores": {"overall": overall, "links": 100, "seo": 70, "security": 60},
        "issues": [vars(i) for i in issues], "pages": list(pages), "checked": list(checked),
        "not_checked": list(not_checked), "blocked_by_robots": [],
    }


def test_perfect_score():
    assert set(calculate_scores([], 5).values()) == {100}


def test_widespread_problem_costs_more_than_a_single_one():
    one = calculate_scores([issue()], 10)["seo"]
    everywhere = calculate_scores([issue(url=f"{HOME}{n}") for n in range(10)], 10)["seo"]
    assert (one, everywhere) == (78, 60)


def test_info_is_free_and_scores_never_go_below_zero():
    assert calculate_scores([issue(severity="info")], 1)["overall"] == 100
    many = [issue(code=str(n)) for n in range(20)]
    assert calculate_scores(many, 1)["seo"] == 0


def test_compare_finds_new_and_fixed_issues():
    change = compare(scan([issue("a")], overall=70), scan([issue("b")], overall=75))
    assert [i["code"] for i in change["new"]] == ["b"]
    assert [i["code"] for i in change["fixed"]] == ["a"]
    assert change["score_change"] == 5


def test_smaller_scan_does_not_pretend_issues_were_fixed():
    old = scan([issue(url=HOME + "deep")], pages=[HOME, HOME + "deep"])
    change = compare(old, scan(not_checked=[HOME + "deep"]))
    assert change["fixed"] == []
    assert len(change["not_rechecked"]) == 1


def test_page_that_now_fails_does_not_count_as_fixed():
    old = scan([issue(url=HOME + "a")], pages=[HOME, HOME + "a"], checked=[HOME, HOME + "a"])
    change = compare(old, scan(checked=[HOME, HOME + "a"]))
    assert change["fixed"] == []


def test_damaged_history_file_is_ignored(tmp_path):
    (tmp_path / "2.json").write_text("{broken")
    assert load_previous(tmp_path, HOME) is None


def test_report_escapes_text_from_the_scanned_site():
    attack = '<script>alert("x")</script>'
    html = html_report(scan([issue(message=attack, url=HOME + '?q="><b>')]), None)
    assert "<script>" not in html
    assert '"><b>' not in html


@pytest.fixture
def fake_crawl(monkeypatch):
    result = CrawlResult(HOME, pages={HOME: Page(HOME, 200, html="<p>Hi</p>")})

    async def crawl(self, url):
        return copy.deepcopy(result)

    monkeypatch.setattr(cli.Crawler, "crawl", crawl)


def test_command_saves_reports_and_compares_second_run(fake_crawl, tmp_path, capsys):
    assert cli.main(["site.test", "--output", str(tmp_path)]) == 0
    assert "Since" not in capsys.readouterr().out
    assert cli.main(["site.test", "--output", str(tmp_path)]) == 0
    assert "score +0, 0 new, 0 fixed" in capsys.readouterr().out
    assert len(list(tmp_path.glob("site.test/*.html"))) == 2


def test_fail_under_sets_the_exit_code(fake_crawl, tmp_path):
    args = ["site.test", "--output", str(tmp_path), "--fail-under"]
    assert cli.main([*args, "100"]) == 1
    assert cli.main([*args, "0"]) == 0


def test_bad_address_is_rejected(capsys):
    assert cli.main(["ftp://site.test"]) == 2
    assert "Error" in capsys.readouterr().err
