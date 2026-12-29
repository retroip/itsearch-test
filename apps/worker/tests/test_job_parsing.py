"""Unit testy parsovania zdrojov, filtrácie AI výberu a renderingu digestu.

HTML fixture súbory sú skutočné úryvky zo LinkedIn SK (kategória IT) a jobs.cz
(fulltextové hľadanie "IT"), nie syntetické vzory.
"""

from pathlib import Path

import pytest

from worker import job_parsing
from worker.job_parsing import ITSelection, JobPosting, SelectedJob

FIXTURES = Path(__file__).parent / "fixtures"


def _read(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def _jobs() -> list[JobPosting]:
    return [
        JobPosting(source="linkedin", title="A", url="https://sk.linkedin.com/jobs/view/a"),
        JobPosting(source="jobscz", title="B", url="https://www.jobs.cz/rpd/2/"),
    ]


def test_parse_linkedin_jobs() -> None:
    jobs = job_parsing.parse_linkedin_jobs(_read("linkedin_it.html"))
    assert len(jobs) >= 55
    first = jobs[0]
    assert first.source == "linkedin"
    assert "VMware" in first.title
    assert first.company == "Deutsche Telekom IT Solutions Slovakia"
    assert first.location
    assert first.url.startswith("https://sk.linkedin.com/jobs/view/")
    assert "?" not in first.url
    assert all(job.url.startswith("https://sk.linkedin.com/jobs/view/") for job in jobs)


def test_parse_jobs_cz_jobs() -> None:
    jobs = job_parsing.parse_jobs_cz_jobs(_read("jobs_cz_search.html"))
    assert len(jobs) == 30
    first = jobs[0]
    assert first.source == "jobscz"
    assert first.title == "Principal Python Engineer for Agentic AI"
    assert first.company == "Deutsche Telekom Services Europe Czech Republic s.r.o."
    assert first.url == "https://www.jobs.cz/rpd/2001594605/"
    assert all(job.url.startswith("https://www.jobs.cz/rpd/") for job in jobs)


def test_parse_empty_html() -> None:
    assert job_parsing.parse_linkedin_jobs("<html></html>") == []
    assert job_parsing.parse_jobs_cz_jobs("<html></html>") == []


def test_filter_valid_selections_drops_invented_and_duplicate_urls() -> None:
    selection = ITSelection(
        jobs=[
            SelectedJob(url="https://sk.linkedin.com/jobs/view/a", reason="Python vývoj"),
            SelectedJob(url="https://example.com/vymyslene", reason="halucinovaný odkaz"),
            SelectedJob(url="https://sk.linkedin.com/jobs/view/a", reason="duplikát"),
        ]
    )
    selected = job_parsing.filter_valid_selections(selection, _jobs())
    assert len(selected) == 1
    assert selected[0][0].title == "A"
    assert selected[0][1] == "Python vývoj"


def test_render_digest_with_jobs() -> None:
    text = job_parsing.render_digest(
        [(_jobs()[0], "Python vývoj")], total_fetched=2, errors=[]
    )
    assert text.startswith("# Týždenný prehľad IT pracovných ponúk")
    assert "**A**" in text
    assert "Python vývoj" in text
    assert "https://sk.linkedin.com/jobs/view/a" in text


def test_render_digest_empty_with_errors() -> None:
    text = job_parsing.render_digest([], total_fetched=0, errors=["linkedin: HTTPError: 403"])
    assert "žiadna" in text
    assert "403" in text


async def test_fetch_all_jobs_isolates_source_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_fetch(url: str, parser_name: str) -> list[JobPosting]:
        if "linkedin" in url:
            raise RuntimeError("blocked")
        return _jobs()

    monkeypatch.setattr(job_parsing, "fetch_source", fake_fetch)
    result = await job_parsing.fetch_all_jobs()
    assert len(result.jobs) == 2
    assert len(result.errors) == 1
    assert "linkedin" in result.errors[0]


def test_workflow_is_discoverable() -> None:
    import mistralai.workflows as workflows

    from worker.workflows import it_jobs_digest  # noqa: F401

    classes = workflows.discover_all_workflows_in_package("worker.workflows")
    names = [workflows.get_workflow_definition(wf).name for wf in classes]
    assert "it-jobs-digest" in names
