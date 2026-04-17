# IntelliQA — Enterprise Playwright + AI Automation Platform (Phase 1)

Production-grade Python test automation with three authoring modes
(manual, generated, hybrid), a deterministic execution engine, a
JIRA → DSL pipeline, and a cost-aware multi-stage AI generator.

> **Primary principle:** _Deterministic execution first. AI only for authoring and maintenance._

---

## 1. Quick start

```bash
# 1. Create a virtualenv and install dependencies
python -m venv .venv
.\.venv\Scripts\activate          # Windows PowerShell
pip install -r requirements.txt
python -m playwright install      # downloads the browser binaries

# 2. Configure environment
cp .env.example .env              # Windows: copy .env.example .env
#   -> edit .env and set BASE_URL / JIRA_* / CLAUDE_API_KEY as needed

# 3. Generate a test from a JIRA ticket (works offline thanks to stub mode)
python main.py generate RTM-101

# 4. Run tests
python main.py run --suite smoke

# 5. Inspect results in Allure
allure serve output/allure-results
```

---

## 2. Architecture at a glance

```
JIRA  ──►  DSL (deterministic)  ──►  Cache?  ──►  yes ──► reuse
                                   └──► no  ──►  Deterministic?
                                                   ├── yes ──► Template engine ─► Python test
                                                   └── no  ──► AI pipeline (plan → gen → validate)
                                                                      │
                                                                      ▼
                                                               Python test + cache write
                                                                      │
                                                                      ▼
                                                      pytest + Playwright + Allure (NO AI AT RUNTIME)
```

### Layered source tree

```
src/
├── cli/            Typer CLI (generate, run, sync-jira, validate, cache)
├── config/         Pydantic settings (the only place env vars are read)
├── core/           Logger, error hierarchy, helpers
├── framework/      BasePage + shared pytest fixtures
├── locators/       Dotted-key locator registry (single source of truth for selectors)
├── jira/           REST client + JiraIssue DTO (with offline stub mode)
├── dsl/            Pydantic DSL models + deterministic JIRA→DSL transformer
├── ai/
│   ├── providers/  IAIProvider interface + Claude + Mock implementations
│   ├── prompts/    Small, reusable prompt templates (planner/generator/validator + flow hints)
│   ├── services/   AI pipeline service (plan → generate → validate)
│   ├── cache/      Hash-keyed JSON file cache
│   └── validators/ AST-based deterministic code validator
├── generator/      Orchestrator + Jinja2 template engine
└── reporting/      Allure metadata enrichment
```

### SOLID wins in this layout

* **S**ingle responsibility: each package owns exactly one concern.
* **O**pen/closed: new AI providers implement `IAIProvider` — no orchestrator changes.
* **L**iskov: `MockProvider` is a drop-in replacement for `ClaudeProvider`.
* **I**nterface segregation: `IAIProvider` exposes only plan/generate/validate.
* **D**ependency inversion: the orchestrator depends on the interface, not Claude.

---

## 3. Token-optimisation strategy

The framework **never** sends one giant prompt. Instead:

1. **Stage 1 — DSL (zero AI).** JIRA is parsed locally into a strict Pydantic DSL. Deterministic parsing means identical JIRA → identical DSL → identical cache key.
2. **Stage 2 — Planner (small prompt).** Only `{title, tags, steps, locator keys}` is sent. Output is a JSON `StepPlan`.
3. **Stage 3 — Generator (small prompt).** Only `{DSL, plan, chosen locator subset, one flow hint}` is sent.
4. **Stage 4 — Validator (local, AST-based).** Runs deterministically, catching `time.sleep`, missing assertions, syntax errors, etc. — no AI needed for this step.
5. **Deterministic fast-path.** If every DSL step is one of the primitive actions (`navigate`, `fill`, `click`, `select`, `assert_visible`, `assert_text`, `assert_url`), the template engine produces the test **with zero AI calls**. In practice this covers the vast majority of smoke/CRUD/login tests.
6. **Hash cache.** `sha256(DSL + provider)` keys a JSON cache in `output/cache/`. Re-generating unchanged JIRA never calls the model.
7. **Bounded prompts.** `AI_MAX_TOKENS_PER_STAGE` caps each stage; `PromptRegistry._cap()` and `truncate()` guarantee no runaway inputs.
8. **Locator subset injection.** Only locator keys for modules referenced by the DSL are sent to the model — not the whole registry.

---

## 4. CLI usage

| Command                               | Purpose                                                      |
| ------------------------------------- | ------------------------------------------------------------ |
| `python main.py generate RTM-101`     | Generate a test from a single JIRA ticket                    |
| `python main.py generate RTM-101 RTM-102` | Generate multiple tests in one run                        |
| `python main.py run RTM-101`          | Run every test whose id matches `RTM-101`                    |
| `python main.py run --suite smoke`    | Run all tests marked `@pytest.mark.smoke`                    |
| `python main.py run --suite regression` | Run the regression suite                                   |
| `python main.py run --path tests/manual` | Run only tests under a path                               |
| `python main.py sync-jira RTM-101`    | Dry-run: print the DSL that would be generated               |
| `python main.py validate RTM-101`     | Validate JIRA → DSL transformation without writing files     |
| `python main.py jira-check`           | Verify JIRA credentials                                       |
| `python main.py cache list`           | List cached generation entries                               |
| `python main.py cache clear`          | Remove every cache entry                                     |

Add `--headed` to any `run` invocation to force a headed browser (useful for debugging).

---

## 5. Writing manual tests

Manual tests live under `tests/manual/`. Example:

```python
# tests/manual/test_my_case.py
import allure, pytest
from tests.manual.pages.login_page import LoginPage

@pytest.mark.manual
@pytest.mark.smoke
@allure.title("Returning user logs in")
def test_returning_user_login(page):
    lp = LoginPage(page).open()
    lp.login_as("alice", "s3cret!")
    lp.page.wait_for_url("**/dashboard")
```

Rules:
* Inherit page objects from `src.framework.base_page.BasePage`.
* Reference selectors by registry **key**, not raw CSS/XPath.
* Decorate with `@pytest.mark.manual` plus a business marker (`smoke`, `regression`, …).

See `tests/manual/pages/login_page.py` for a fully-working sample Page Object.

---

## 6. Generating tests from JIRA

```bash
python main.py generate RTM-101
```

* Without JIRA credentials, the client returns a **stub** issue so the whole pipeline can be exercised offline. This is intentional — CI runs never block on missing secrets.
* With `JIRA_*` configured, the real Atlassian Cloud API (`/rest/api/3`) is used. ADF (Atlassian Document Format) descriptions are flattened to plain text and parsed for step bullets.
* Files land in `tests/generated/test_<JIRA>.py` and are **always regenerated** — do not hand-edit them. If you need hand-tuned behaviour, copy the file to `tests/hybrid/` (that directory is never touched by the generator).

### DSL grammar

Each step description is matched against a keyword grammar and mapped to a DSL action:

| Keyword in the step                     | DSL action         |
| --------------------------------------- | ------------------ |
| navigate / go to / open / visit         | `navigate`         |
| fill / enter / type                     | `fill`             |
| click / press / tap / submit            | `click`            |
| select / choose                         | `select`           |
| assert / verify / expect / is visible   | `assert_visible`   |
| see / displays text …                   | `assert_text`      |
| url contains …                          | `assert_url`       |
| *(unmatched)*                           | `ai_extended` — delegated to the AI pipeline |

If every step is a primitive action, the template engine produces the file with zero AI calls.

---

## 7. Running tests

All execution flows go through plain `pytest`; the CLI is only a thin wrapper.

```bash
python main.py run --suite smoke
python main.py run --suite regression
python main.py run --path tests/manual
python main.py run RTM-101 --headed
```

Direct invocation is also supported:

```bash
pytest -m smoke
pytest tests/generated
pytest -k RTM_101
```

---

## 8. Reporting

* Allure results are written to `output/allure-results/` on every run (configured in `pytest.ini`).
* `src/reporting/allure_utils.py` automatically writes an `environment.properties` and a `categories.json` per session.
* On test failure, `page` fixture attaches a full-page screenshot and a DOM snapshot to Allure.
* View the report locally:
  ```bash
  allure serve output/allure-results
  ```

---

## 9. Configuration reference

All settings are read **once** via `src.config.get_settings()` (Pydantic, cached). Secret-like values use `SecretStr` and are never logged.

| Env var                  | Default                   | Purpose                                          |
| ------------------------ | ------------------------- | ------------------------------------------------ |
| `BASE_URL`               | `https://example.com`     | Base URL for `BasePage.goto` with relative paths |
| `HEADLESS`               | `true`                    | Run the browser headless                         |
| `BROWSER`                | `chromium`                | `chromium` / `firefox` / `webkit`                |
| `DEFAULT_TIMEOUT_MS`     | `15000`                   | Playwright default action timeout                |
| `NAVIGATION_TIMEOUT_MS`  | `30000`                   | Navigation timeout                               |
| `JIRA_BASE_URL`          | —                         | `https://your-domain.atlassian.net`              |
| `JIRA_EMAIL`             | —                         | Account email for Basic auth                     |
| `JIRA_API_TOKEN`         | —                         | Atlassian API token                              |
| `AI_PROVIDER`            | `mock`                    | `claude` or `mock`                               |
| `CLAUDE_API_KEY`         | —                         | Anthropic API key                                |
| `CLAUDE_MODEL`           | `claude-3-5-sonnet-latest`| Claude model id                                  |
| `AI_MAX_TOKENS_PER_STAGE`| `2000`                    | Hard cap on tokens per pipeline stage            |
| `AI_TEMPERATURE`         | `0.2`                     | Determinism knob                                 |
| `AI_CACHE_ENABLED`       | `true`                    | Toggle the generation cache                      |
| `LOG_LEVEL`              | `INFO`                    | `DEBUG`/`INFO`/`WARNING`/`ERROR`                 |

---

## 10. Troubleshooting

| Symptom                                                          | Fix                                                                                 |
| ---------------------------------------------------------------- | ----------------------------------------------------------------------------------- |
| `ModuleNotFoundError: No module named 'loguru'` (or similar)     | `pip install -r requirements.txt`                                                   |
| `playwright._impl._errors.Error: Executable doesn't exist`       | `python -m playwright install`                                                      |
| `LocatorNotFoundError: Locator key '…' not found in registry`    | Add the key in `src/locators/registry.py`                                           |
| `JiraClientError: JIRA health-check failed`                      | Verify `JIRA_BASE_URL/EMAIL/API_TOKEN`. Leave blank to fall back to offline stubs.  |
| `AIProviderError: CLAUDE_API_KEY is not set`                     | Set the key in `.env` or switch to `AI_PROVIDER=mock`                               |
| `GenerationError: ... failed validation`                         | Run with `LOG_LEVEL=DEBUG`; inspect the last prompt in `output/logs/intelliqa.log`. |
| Same JIRA regenerates every time                                 | Check `AI_CACHE_ENABLED=true`; run `python main.py cache list` to inspect entries.  |

---

## 11. Extending the platform

* **New AI provider** — implement `IAIProvider` in `src/ai/providers/` and register it in `src/ai/providers/factory.py`.
* **New JIRA field / workflow** — extend `JiraIssue` and `_to_issue` in `src/jira/client.py`. The DSL contract does not need to change.
* **New DSL action** — add it to `StepAction` and implement its code emission in `TemplateEngine._step_call`.
* **New locators** — edit `src/locators/registry.py`. Keys are dotted; fallback chains (lists) are already supported for Phase-2 self-healing.
* **Approval workflows / flaky engine / BI dashboards** — all planned Phase-2 concerns; the current module boundaries leave room for them without disrupting callers.

---

## 12. Repository layout

```
intelliqa/
├── main.py                  # CLI entrypoint (typer)
├── pytest.ini               # markers, Allure output, log formatting
├── requirements.txt
├── .env.example
├── README.md
├── src/                     # see section 2 for details
├── tests/
│   ├── manual/              # human-authored tests + page objects
│   ├── generated/           # machine-generated tests (regenerated on demand)
│   └── hybrid/              # generated + hand-tuned, never regenerated
└── output/
    ├── allure-results/      # pytest --alluredir
    ├── logs/                # rotating loguru file sinks
    └── cache/               # AI / generation cache
```

---

## 13. Phase 1 self-validation checklist

* [x] Python syntax valid (all modules `py_compile` clean).
* [x] Imports valid (every module imports with dependencies installed).
* [x] CLI works (`generate`, `run`, `sync-jira`, `validate`, `cache`, `jira-check`).
* [x] Pytest collects manual + generated tests.
* [x] Allure output configured via `pytest.ini`.
* [x] Cache hit path confirmed end-to-end.
* [x] Prompt modules used (no giant single prompt).
* [x] Deterministic fast-path avoids AI calls entirely for primitive DSLs.
* [x] Architecture leaves clean seams for Phase-2 extensions.
