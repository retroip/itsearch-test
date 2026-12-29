# it-jobs-digest

Týždenný prehľad IT pracovných ponúk bežiaci ako managed workflow v Mistral Studio.

Workflow pravidelne (týždenný schedule) zbiera verejné pracovné ponuky zo zdrojov
**LinkedIn SK** (kategória IT) a **jobs.cz** (fulltextové hľadanie „IT"), AI model
vyberie ponuky relevantné pre IT oblasť a workflow vráti deterministicky zostavený
slovenský Markdown digest. Výsledok je `ChatAssistantWorkflowOutput`, takže ho možno
publikovať vo Vibe a je viditeľný v histórii executions v Studio.

> Poznámka: profesia.sk blokuje automatizované požiadavky (CloudFront 403), preto nie je
> medzi zdrojmi. Architektúra umožní pridať ďalšie zdroje – každý zdroj sa načítava
> izolovane, výpadok jedného neznemožní beh.

## Ako to funguje

1. Activity `fetch_job_postings` stiahne listingy oboch zdrojov a sparsuje karty ponúk
   (`worker/job_parsing.py`). Zlyhanie jedného zdroja sa zaznamená do `errors`.
2. Model (`mistral-small-latest` cez `chat_parse_to_model`) vyberie IT-relevantné ponuky
   a pre každú vráti presné URL z inputu plus stručný dôvod po slovensky.
3. `filter_valid_selections` zahodí akékoľvek URL, ktoré neexistuje v načítaných dátach –
   digest preto nemôže obsahovať vymyslené odkazy.
4. `render_digest` zostaví finálny Markdown; výstup je
   `ChatAssistantWorkflowOutput` s digestom a strojovo čitateľným zoznamom ponúk.

## Vývoj

```bash
bun run install-all          # inštalácia JS + Python závislostí
bunx nx run worker:typecheck # ty typová kontrola
bunx nx run worker:semgrep   # pravidlá workflow sandboxu
bunx nx run worker:test      # pytest (unit testy s reálnymi HTML fixture)
```

Testovacie fixture v `apps/worker/tests/fixtures/` sú skutočné HTML úryvky z oboch zdrojov.

## Deploy a schedule

```bash
git push origin <branch>     # najprv commit a push
mistral apps deploy          # postaví managed deployment z pushnutého commitu
```

Deployment vyžaduje na organizácii pay-as-you-go alebo Enterprise a nainštalovanú
Mistral GitHub App na tomto repozitári. Týždenný schedule sa vytvára API volaním
`client.workflows.schedules.schedule_workflow_async` (cron napr. `0 9 * * 1` – pondelok 9:00 UTC)
alebo v Studio; nie je deklarovaný v kóde workflow.
