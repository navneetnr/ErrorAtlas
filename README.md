# ErrorAtlas

ErrorAtlas is a static repository-analysis prototype that detects error-related constructs, compares them with repository documentation, and associates them with GitHub issue activity. It provides a React/Vite dashboard, a FastAPI service, a Streamlit interface, and a command-line interface.

Analyzed repository code is read as text and is never imported or executed. GitHub repositories are shallow-cloned into a local cache for read-only analysis.

## Features

- Analyzes Python with the Python AST and other supported languages with conservative source patterns.
- Scans Java, JavaScript, TypeScript, C, C++, Go, PHP, and Ruby candidates.
- Detects raises, throws, catch/handler blocks, assertions, panic/error returns, and custom error definitions.
- Matches findings against Markdown, RST, text, AsciiDoc, README content, and source comments/docstrings.
- Uses lexical matching and optional TF-IDF/cosine retrieval for documentation candidates.
- Fetches public GitHub issues, excludes pull requests, removes duplicates, and displays issue relevance.
- Produces frequency, explicit-severity, and explainable developer-demand rankings.
- Saves completed API analyses in SQLite and exposes saved results through the dashboard.
- Exports JSON and Markdown reports; the CLI also reports the generated paths.
- Provides GitHub connectivity and rate-limit diagnostics without exposing the configured token.

## Supported languages

| Language | Analysis method |
|---|---|
| Python | Python AST |
| Java | Conservative lexical patterns |
| JavaScript | Conservative lexical patterns |
| TypeScript | Conservative lexical patterns |
| C | Conservative lexical patterns |
| C++ | Conservative lexical patterns |
| Go | Conservative lexical patterns |
| PHP | Conservative lexical patterns |
| Ruby | Conservative lexical patterns |

Non-Python findings are review candidates, not compiler-confirmed findings. The static scanner does not provide complete control-flow, type resolution, macro expansion, or cross-file analysis.

## Requirements

- Windows PowerShell
- Python 3.10 or newer
- Git on `PATH`
- Node.js and npm
- Internet access for GitHub repository and issue analysis

## Setup

Open a PowerShell terminal in the project root.

### 1. Create and activate a Python environment

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 2. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Edit `.env` if needed:

```dotenv
GITHUB_TOKEN=
ERRORATLAS_DB_PATH=data/erroratlas.sqlite3
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```

`GITHUB_TOKEN` is optional for public repositories. It increases GitHub API quota and enables access to repositories that are accessible to the configured account. Never commit `.env`.

The backend loads `.env` from the project root, so relative database paths resolve consistently regardless of the terminal's working directory.

### 3. Install frontend dependencies

```powershell
Set-Location frontend
npm install
Set-Location ..
```

## Run the React and FastAPI application

Start the API:

```powershell
python -m uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Start the React dashboard in a second terminal:

```powershell
Set-Location frontend
npm run dev
```

Open:

- Dashboard: `http://127.0.0.1:5173`
- API health: `http://127.0.0.1:8000/api/health`
- Swagger documentation: `http://127.0.0.1:8000/docs`

## Deploy the API to Render

The repository includes a `render.yaml` Blueprint. Connect the repository to Render and create the service from that Blueprint. Its settings are:

- Root Directory: `.` (repository root)
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Python: `3.12.8`

Set `GITHUB_TOKEN` in Render for higher GitHub API limits; it is optional for public repositories. `ERRORATLAS_DB_PATH` and `CORS_ORIGINS` are set by the Blueprint. SQLite data on Render's ephemeral filesystem does not survive instance replacement; configure a persistent disk and point `ERRORATLAS_DB_PATH` into its mount path if saved analyses must persist across deploys.

The root `main.py` exports the same FastAPI object defined in `backend.app.main`, so both `main:app` and `backend.app.main:app` point to the real API. Streamlit-only imports and dashboard execution remain inside `run_dashboard()` and its `__main__` guard.

In the Vercel project, set `VITE_API_BASE_URL` to the actual Render service URL, without a trailing slash, then redeploy the frontend. The frontend uses same-origin requests when this variable is empty, which is useful with the local Vite development proxy. For local development, leave it unset.

## Run the Streamlit interface

```powershell
streamlit run main.py
```

Enter a public GitHub repository URL and select **Analyze repository**. This interface produces downloadable CSV, JSON, and Markdown exports.

## Run the command-line interface

Analyze a local checkout:

```powershell
python -m src.cli .\path\to\repository
```

Analyze a public GitHub repository:

```powershell
python -m src.cli https://github.com/psf/requests
```

The CLI writes `erroratlas-report.json` and `erroratlas-report.md` to `reports/` by default.

```powershell
python -m src.cli https://github.com/psf/requests --output reports\requests --max-issues 300
```

Available limits:

```text
--output                Report directory
--max-files             Maximum source/documentation files to inspect
--max-file-mb           Maximum size of an individual file
--max-repository-mb     Maximum repository size
--timeout               Analysis timeout in seconds
--max-issues            Maximum GitHub issues to inspect
```

## React dashboard pages

- **Overview**: saved repository totals, documentation-status counts, language coverage, and recent findings.
- **Analyze repository**: submit a public GitHub URL and persist a new analysis.
- **Error findings**: filter and sort source-grounded findings across saved analyses.
- **Undocumented errors**: open the same findings view pre-filtered to undocumented review candidates.
- **GitHub insights**: run connection diagnostics or inspect issue-fetch statistics independently.
- **Settings**: view GitHub, database, and ML/system status.
- **Repository analysis**: inspect a saved repository run and its findings.

## FastAPI endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/health` | Service health check |
| GET | `/api/github/test` | GitHub connectivity and authentication summary |
| GET | `/api/github/diagnostics` | Detailed DNS, HTTP, token, quota, and latency diagnostics |
| POST | `/api/github/issues` | Fetch repository issues and fetch statistics |
| POST | `/api/repositories/analyze` | Analyze and persist a repository |
| GET | `/api/repositories` | List saved analyses |
| GET | `/api/repositories/{repository_id}` | Get a saved analysis |
| GET | `/api/errors` | Filter saved error findings |
| GET | `/api/errors/undocumented` | Return undocumented findings |
| GET | `/api/errors/{error_id}` | Get a finding by ID |
| GET | `/api/languages` | Summarize languages found in saved analyses |
| GET | `/api/dashboard/overview` | Dashboard summary |
| GET | `/api/ml/status` | TF-IDF and supervised-model status |

Example repository analysis request:

```json
{
  "repository_url": "https://github.com/psf/requests",
  "max_issues": 300
}
```

## Analysis workflow

1. Parse and validate the repository URL.
2. Fetch public repository metadata and the default branch.
3. Prepare a clean, shallow Git checkout in `data/repositories/{owner}__{repo}`.
4. Reject unsafe checkout states, symlinks, and files that escape the checkout.
5. Skip caches, virtual environments, build directories, dependencies, and common generated directories.
6. Scan supported source files within repository, file-count, file-size, and timeout limits.
7. Aggregate repeated constructs into evidence-backed findings.
8. Compare names and source context with repository documentation and comments.
9. Fetch and match public GitHub issues.
10. Calculate frequency, explicit-severity, and developer-demand rankings.
11. Write JSON and Markdown reports and, in the web API, persist the analysis in SQLite.

Existing checkouts are reused only when their clean HEAD matches the remote default-branch revision. Dirty checkouts and non-Git directories are not silently overwritten.

## Scoring methodology

Developer demand is an explainable weighted score from 0 to 100:

- **Recurrence (30%)**: normalized unique matched issue count.
- **Recency (20%)**: mean exponential age decay across issue matches.
- **Issue relevance (30%)**: mean lexical relevance of exception, function, and message context.
- **Gap confidence (20%)**: high `1.0`, medium `0.65`, low `0.3`.

The Streamlit interface allows these weights to be adjusted. The API and CLI use the default weights.

Severity is separate from developer demand and uses explicit severity terms in extracted evidence. Frequency ranks raw detected occurrence counts. Neither ranking is a validated measure of real-world impact.

## Documentation matching and ML status

Documentation status is derived from repository text:

- **Documented**: strong evidence found.
- **Uncertain**: potentially related evidence needs manual review.
- **Undocumented**: no relevant textual evidence found.

TF-IDF/cosine similarity is an unsupervised candidate-retrieval signal when scikit-learn is installed. It is not a trained classifier.

No verified labeled dataset is shipped, and the supervised classifier remains untrained. A guarded training helper accepts caller-provided verified labels, but only trains when the supplied records meet minimum class and sample requirements.

## Project layout

```text
main.py                         Streamlit entry point
backend/app/main.py             FastAPI application
backend/app/database.py         SQLite persistence
backend/app/schemas.py          API request models
frontend/src/                   React dashboard
src/analysis.py                 Legacy Streamlit orchestration
src/analysis_engine.py          Universal repository pipeline
src/cli.py                      Command-line interface
src/analyzer/                  Language analysis and AST patterns
src/core/                       Repository scanning and limits
src/documentation/              Documentation parsing and matching
src/github/                     URL parsing, clone, API, and issue logic
src/ml/                         TF-IDF and guarded training/evaluation helpers
src/prioritization/             Frequency, severity, and demand scoring
src/reporting/                  JSON, CSV, and Markdown export
tests/                          Project test suite
data/erroratlas.sqlite3         Saved API analyses
data/repositories/              Shallow repository checkouts
reports/                        Generated analysis reports
```

## Tests

Run the project test suite directly:

```powershell
python -m pytest tests -q --basetemp=.pytest-tmp -p no:cacheprovider
```

Run the frontend build:

```powershell
Set-Location frontend
npm run build
```

## Limitations

- Text matching can miss paraphrases and can mistake incidental mentions for documentation.
- GitHub issue overlap approximates attention and relevance; it does not prove an issue is caused by an exception or a documentation gap.
- Severity extraction is deliberately narrow and misses implicit impact descriptions.
- Non-Python detectors use source patterns and may produce false positives or miss constructs.
- Public repositories are the primary supported workflow; private repository behavior depends on cloning and GitHub access configuration.
- API rate limits, network failures, clone failures, repository size limits, file limits, and timeout limits can reduce coverage.
- The tool is an assistive research prototype; every finding should be manually reviewed.
- It analyzes the latest default-branch snapshot and public REST issue data available at analysis time.

## Example report outputs

Analysis reports are generated under `reports/`:

```text
reports/erroratlas-report.json
reports/erroratlas-report.md
```

The API persists completed runs in `data/erroratlas.sqlite3` by default. Report contents include source locations, documentation evidence, issue matches, ranking details, warnings, provenance, and analysis limits.
