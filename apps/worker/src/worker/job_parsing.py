"""Získavanie a spracovanie pracovných ponúk zo zdrojov LinkedIn SK a jobs.cz.

Modulové importy sú zámerne len stdlib a pydantic, aby workflow modul prešiel
deterministickým sandboxom. ``httpx`` a ``beautifulsoup4`` sa importujú až vo vnútri
funkcií, teda len pri skutočnom výkone activity.
"""

import re

from pydantic import BaseModel, Field


class JobPosting(BaseModel):
    source: str
    title: str
    company: str = ""
    location: str = ""
    url: str
    posted: str = ""


class FetchResult(BaseModel):
    jobs: list[JobPosting] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class SelectedJob(BaseModel):
    url: str
    reason: str = ""


class ITSelection(BaseModel):
    jobs: list[SelectedJob] = Field(default_factory=list)


USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

SOURCES = (
    (
        "linkedin",
        "https://sk.linkedin.com/jobs/it-jobs",
        "linkedin",
    ),
    (
        "jobscz",
        "https://www.jobs.cz/prace/?q=IT",
        "jobscz",
    ),
)


def parse_linkedin_jobs(html: str) -> list[JobPosting]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    jobs: list[JobPosting] = []
    for card in soup.select("div.base-search-card"):
        title_el = card.select_one("h3.base-search-card__title")
        link_el = card.select_one('a[href*="/jobs/view/"]')
        if title_el is None or link_el is None:
            continue
        url = str(link_el.get("href", "")).split("?")[0]
        if not url.startswith("https://sk.linkedin.com/jobs/view/"):
            continue
        company_el = card.select_one("h4.base-search-card__subtitle")
        location_el = card.select_one(".job-search-card__location")
        date_el = card.select_one("time.job-search-card__listdate")
        jobs.append(
            JobPosting(
                source="linkedin",
                title=title_el.get_text(strip=True),
                company=company_el.get_text(strip=True) if company_el else "",
                location=location_el.get_text(strip=True) if location_el else "",
                url=url,
                posted=str(date_el.get("datetime", "")) if date_el else "",
            )
        )
    return jobs


def parse_jobs_cz_jobs(html: str) -> list[JobPosting]:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    jobs: list[JobPosting] = []
    for card in soup.select("article.SearchResultCard"):
        title_link = card.select_one("a.SearchResultCard__titleLink")
        if title_link is None:
            continue
        match = re.search(r"jobs\.cz/rpd/(\d+)", str(title_link.get("href", "")))
        if match is None:
            continue
        company_el = card.select_one('span[translate="no"]')
        location_el = card.select_one('[data-test="serp-locality"]')
        date_el = card.select_one(".SearchResultCard__status")
        jobs.append(
            JobPosting(
                source="jobscz",
                title=title_link.get_text(strip=True),
                company=company_el.get_text(strip=True) if company_el else "",
                location=location_el.get_text(strip=True) if location_el else "",
                url=f"https://www.jobs.cz/rpd/{match.group(1)}/",
                posted=date_el.get_text(strip=True) if date_el else "",
            )
        )
    return jobs


_PARSERS = {
    "linkedin": parse_linkedin_jobs,
    "jobscz": parse_jobs_cz_jobs,
}


async def fetch_source(url: str, parser_name: str) -> list[JobPosting]:
    import httpx

    async with httpx.AsyncClient(
        follow_redirects=True, timeout=30.0, headers={"User-Agent": USER_AGENT}
    ) as client:
        response = await client.get(url)
        response.raise_for_status()
    return _PARSERS[parser_name](response.text)


async def fetch_all_jobs() -> FetchResult:
    jobs: list[JobPosting] = []
    errors: list[str] = []
    for source_name, url, parser_name in SOURCES:
        try:
            jobs.extend(await fetch_source(url, parser_name))
        except Exception as exc:
            errors.append(f"{source_name}: {type(exc).__name__}: {exc}")
    unique: dict[str, JobPosting] = {}
    for job in jobs:
        unique.setdefault(job.url, job)
    return FetchResult(jobs=list(unique.values()), errors=errors)


def filter_valid_selections(
    selection: ITSelection, jobs: list[JobPosting]
) -> list[tuple[JobPosting, str]]:
    by_url = {job.url: job for job in jobs}
    selected: list[tuple[JobPosting, str]] = []
    seen: set[str] = set()
    for item in selection.jobs:
        url = item.url.strip()
        if url in by_url and url not in seen:
            seen.add(url)
            selected.append((by_url[url], item.reason.strip()))
    return selected


def render_digest(
    selected: list[tuple[JobPosting, str]], total_fetched: int, errors: list[str]
) -> str:
    lines = ["# Týždenný prehľad IT pracovných ponúk", ""]
    if selected:
        lines.append(
            f"Našli sme **{len(selected)}** relevantných IT ponúk "
            f"z {total_fetched} načítaných."
        )
        lines.append("")
        for index, (job, reason) in enumerate(selected, start=1):
            heading = f"{index}. **{job.title}**"
            if job.company:
                heading += f" — {job.company}"
            if job.location:
                heading += f" ({job.location})"
            lines.append(heading)
            detail = f"Zdroj: {job.source}"
            if reason:
                detail += f" | Dôvod: {reason}"
            lines.append(f"   - {detail}")
            lines.append(f"   - Odkaz: {job.url}")
            lines.append("")
    else:
        lines.append(
            f"V načítaných ponukách ({total_fetched}) sa nenašla žiadna "
            "relevantná IT ponuka. Skúste to znova o týždeň."
        )
        lines.append("")
    if errors:
        lines.append("## Poznámky")
        for error in errors:
            lines.append(f"- Zdroj sa nepodarilo načítať: {error}")
    return "\n".join(lines)
