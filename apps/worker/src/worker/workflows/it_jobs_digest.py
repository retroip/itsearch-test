"""Týždenný digest IT pracovných ponúk zo zdrojov LinkedIn SK a jobs.cz.

Beh: activity načíta ponuky z oboch zdrojov (každý zdroj zvlášť, aby jeden výpadok
nezlikvidoval celý beh), model vyberie IT-relevantné ponuky a workflow zostaví
deterministický Markdown digest. Výsledok je ``ChatAssistantWorkflowOutput``, takže
prehľad možno publikovať vo Vibe a je viditeľný aj v histórii executions v Studio.
"""

from datetime import timedelta

from pydantic import BaseModel, Field

import mistralai.workflows as workflows
import mistralai.workflows.plugins.mistralai as workflows_mistralai
from mistralai.workflows.plugins.mistralai import (
    ChatCompletionRequest,
    SystemMessage,
    UserMessage,
    chat_parse_to_model,
)
from worker import job_parsing
from worker.job_parsing import ITSelection, JobPosting

MODEL = "mistral-small-latest"

SELECTION_SYSTEM_PROMPT = """Si asistent pre sledovanie IT pracovného trhu na Slovensku a v Česku.
Z dodaného zoznamu pracovných ponúk vyber len tie, ktoré sú relevantné pre IT oblasť:
vývoj softvéru, programovanie, dáta a analytika, AI/ML, DevOps, cloud, kybernetická
bezpečnosť, sieťová a systémová správa, IT podpora a príbuzné technické pozície.
Nevyberaj ponuky mimo IT (čistý predaj, marketing, administratíva bez technického
zamerania a podobne).
Pre každú vybranú ponuku uveď presné URL z inputu – skopíruj ho doslovne, bez zmien –
a jeden stručný dôvod relevance po slovensky (jedna veta). Ak nie je v zozname žiadna
IT ponuka, vráť prázdny zoznam."""


class DigestInput(BaseModel):
    max_jobs: int = Field(default=100, ge=5, le=300)


@workflows.activity(
    start_to_close_timeout=timedelta(minutes=3),
    retry_policy_max_attempts=2,
)
async def fetch_job_postings() -> job_parsing.FetchResult:
    return await job_parsing.fetch_all_jobs()


def _jobs_prompt(jobs: list[JobPosting]) -> str:
    lines = ["Zoznam načítaných pracovných ponúk:", ""]
    for index, job in enumerate(jobs, start=1):
        lines.append(
            f"{index}. [{job.source}] {job.title} | {job.company} | {job.location}"
        )
        lines.append(f"   URL: {job.url}")
    lines.append("")
    lines.append("Vyber len ponuky relevantné pre IT a vráť ich URL doslovne z inputu.")
    return "\n".join(lines)


@workflows.workflow.define(name="it-jobs-digest")
class ITJobsDigestWorkflow:
    @workflows.workflow.entrypoint
    async def run(self, params: DigestInput) -> workflows_mistralai.ChatAssistantWorkflowOutput:
        fetched = await fetch_job_postings()
        jobs = fetched.jobs[: params.max_jobs]

        selected: list[tuple[JobPosting, str]] = []
        if jobs:
            request = ChatCompletionRequest(
                model=MODEL,
                messages=[
                    SystemMessage(content=SELECTION_SYSTEM_PROMPT),
                    UserMessage(content=_jobs_prompt(jobs)),
                ],
            )
            selection = await chat_parse_to_model(ITSelection, request)
            selected = job_parsing.filter_valid_selections(selection, jobs)

        digest = job_parsing.render_digest(selected, len(fetched.jobs), fetched.errors)
        return workflows_mistralai.ChatAssistantWorkflowOutput(
            content=[workflows_mistralai.TextOutput(text=digest)],
            structuredContent={
                "jobs": [job.model_dump() for job, _ in selected],
                "errors": fetched.errors,
            },
        )
