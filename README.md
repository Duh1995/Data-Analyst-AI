# InsightFlow

**From Data to Decisions.**

InsightFlow is a Streamlit business intelligence demo for owners and managers. It profiles CSV and Excel data, reports deterministic business metrics, and presents supported Retail/Sales analyses in business language. Deterministic calculations remain the source of numeric truth; the AI Assistant explains the available Business Knowledge.

## Current scope

The main areas are Overview, Sales, Profitability, Customers, and Products. Retail/Sales transactions are the primary supported use case. Dataset profiling and custom charts can help explore other files, but domain recommendations and the conversational business assistant are limited to registered business domains. Unsupported domains receive no fabricated domain-specific recommendations.

Free mode includes uploads, data quality, deterministic metrics, Business Health, supported insights, priorities, charts, the basic action plan, Executive Brief, and Mock AI. Pro mode is a demo configuration that enables configured real AI providers and Advanced Retail Intelligence. This repository does not implement authentication, billing, or account-level entitlements. Do not set the public deployment to Pro.

## Requirements and supported files

- Python 3.12 is the deployment target.
- Install the exact direct dependency versions listed in `requirements.txt`.
- Upload CSV or `.xlsx` files. Legacy `.xls` files are not supported.

CSV loading tries UTF-8, UTF-8 with BOM, Windows-1252, and Latin-1 encodings, and detects common delimiters. Excel workbooks are read with OpenPyXL. Empty files, unsupported file types, and duplicate headers are rejected with an actionable message.

## Local installation and launch

### Windows PowerShell

Install Python 3.12 first, then run from the repository root:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

If PowerShell blocks virtual-environment activation, use the interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

### Linux and macOS

Install Python 3.12, then run from the repository root:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

Open the local URL printed by Streamlit. The root entrypoint is `app.py`.

## Configuration

The application defaults to the Free plan, Mock AI, and developer mode off. These are application defaults; no API key or extra configuration is needed for the initial Free deployment.

| Variable | Purpose |
| --- | --- |
| `INSIGHTFLOW_PLAN` | `free` by default or `pro` for a controlled local/demo configuration |
| `INSIGHTFLOW_AI_PROVIDER` | `mock` by default; real provider choices are `openai`, `anthropic`, and `gemini` |
| `INSIGHTFLOW_DEVELOPER_MODE` | Enables the Developer Debug panel only when set to `true`, `yes`, or `1` |
| `INSIGHTFLOW_FREE_DATASET_LIMIT` | Optional per-session Free upload limit; unset means unlimited |
| `INSIGHTFLOW_FREE_AI_QUESTION_LIMIT` | Optional per-session Free question limit; unset means unlimited |
| `OPENAI_API_KEY` | OpenAI credential for Pro provider use |
| `OPENAI_MODEL` | Optional OpenAI model override; default is `gpt-4o-mini` |
| `ANTHROPIC_API_KEY` | Anthropic credential for Pro provider use |
| `ANTHROPIC_MODEL` | Optional Anthropic model override; default is `claude-opus-5` |
| `GEMINI_API_KEY` | Gemini credential for Pro provider use |
| `GEMINI_MODEL` | Optional Gemini model override; current code default is `gemini-3.7-flash` |

To use a real AI provider locally, set `INSIGHTFLOW_PLAN=pro`, set `INSIGHTFLOW_AI_PROVIDER` to one provider, and provide that provider's API key through the shell environment or an untracked local secrets file. Do not put credentials in source code or commit them. Check that the configured provider model ID is currently available before enabling Pro; in particular, the Gemini default may need an override. Provider SDKs are installed by `requirements.txt`, but this project setup has not verified live calls to OpenAI, Anthropic, or Gemini.

Free mode forces Mock AI through the application flow even if a real provider environment variable is present. Free usage limits, when configured, are per-session demo limits, not durable user quotas.

## Streamlit Community Cloud deployment

1. Push the intended application files to the GitHub repository and branch to deploy. Cloud deploys the GitHub branch, not uncommitted files from a local working tree.
2. In Streamlit Community Cloud, create an app and select the repository and branch.
3. Set the entrypoint to the root `app.py`.
4. In Advanced settings, choose **Python 3.12**.
5. Cloud installs dependencies from the root `requirements.txt`.
6. Leave Secrets empty for the initial Free/Mock deployment. If setting explicit defaults, use:

   ```toml
   INSIGHTFLOW_PLAN = "free"
   INSIGHTFLOW_AI_PROVIDER = "mock"
   INSIGHTFLOW_DEVELOPER_MODE = "false"
   ```

7. Deploy and verify the app starts, accepts representative CSV and `.xlsx` uploads, and renders the Free experience.

Do not enable Pro on a public app: this repository has no authentication, billing, or account-level provider quotas. A globally configured Pro provider would allow visitors to make requests using the deployment's shared API credential. Store any eventual credentials in Cloud's Secrets settings, never in Git. Real provider behavior must be tested separately with valid credentials; it is not verified by a successful Free deployment.

## Data handling and privacy

- `Local/` contains local/private data and is ignored by Git. `Local/sales.xlsx` is not bundled into the deployed app; users must upload the file they want analyzed.
- Uploads are read into application memory. The app does not write uploads to its own persistent database or storage. Treat uploads and conversations as session data; users may need to upload again after a new session or app restart.
- The Free/Mock configuration does not call an external AI provider. With a real provider configured, derived Business Knowledge and the user's question are sent to that provider; do not upload sensitive data unless its use is approved for that provider.
- The uploader currently uses Streamlit's default 200 MB per-file limit. Large files can consume significant memory and processing time.
- Do not commit `.env` files, `.streamlit/secrets.toml`, credentials, or private datasets.

## Analytics and interpretation

Metric selection is deterministic and shared by KPIs and supported analyses. Explicit Revenue/Sales and monetary Profit fields are preferred over generic fields. A lone generic `Amount` field is provisional and requires confirmation. If several fields match, InsightFlow selects one according to its documented priority and records alternatives rather than adding them together.

Margin is derived from Profit divided by Revenue over rows containing both values. It is unavailable when the matching Revenue total is zero or negative. Currency units are not inferred from values; confirm that uploaded monetary fields use compatible units. Distinct Orders and Customers exclude missing and blank identifiers. Duplicate rows are reported in data quality and are not silently removed from totals.

Category charts show up to eleven leading values and combine the remainder as “Other categories”. Date charts use monthly aggregation when the date span exceeds 90 days. Dense discount charts summarize average profit by discount level; the comparison is observational and does not establish causation.

## Tests and checks

Run from the repository root:

```bash
python -m unittest discover -s tests -v
python -m compileall -q app.py src tests
python -m pip check
```

On Windows PowerShell, use the same commands after activating `.venv`, or prefix each with `.\.venv\Scripts\python.exe`. Tests use synthetic data; they do not verify historical workbook figures or live AI provider calls.

## Project structure

```text
app.py                         Streamlit pages, KPI cards, and application flow
src/profiler.py                Dataset profile and deterministic pipeline
src/column_semantics.py        Numeric, categorical, identifier, and date classification
src/business_metrics.py        Canonical metric selection and aggregation
src/analysis_resolver.py       Supported analysis and column resolution
src/business_insights.py       Evidence-based deterministic findings
src/advanced_retail_insights.py Advanced Retail/Sales analyses
src/executive_action_planner.py Action plan generation and plan visibility
src/business_knowledge.py      Curated deterministic context for the assistant
src/ai/                        Context, prompts, conversation, and provider adapters
src/data_loader.py             CSV and Excel ingestion and validation
src/charts.py                  Shared chart aggregation and rendering
tests/                         Unit and trust-boundary regression tests
```
