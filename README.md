# ErrorAtlas

ErrorAtlas is a research prototype for identifying **potential** gaps in Python exception documentation and ranking review candidates using repository-specific GitHub issue signals. It analyzes the current public default-branch snapshot, parses Python with `ast`, reads Markdown/RST and docstrings, and never imports or executes analyzed repository code.

## Run locally on Windows

From PowerShell in this folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run main.py
```

Open the local URL Streamlit prints, paste a repository root URL such as `https://github.com/psf/requests`, and select **Analyze repository**. Git must be installed and available on `PATH` for the shallow clone. A public `GITHUB_TOKEN` is optional; set it in `.env` to increase API quota. Never commit `.env`.

## What the workflow does

1. Validates the GitHub URL and fetches public repository metadata.
2. Shallow-clones the default branch into `data/repositories/{owner}__{repo}`.
3. Skips common build, cache, environment, and dependency directories; caps Python files at 2,500 and skips individual source files above 2 MiB.
4. Uses Python AST to collect raises, caught exception types, custom exception classes, locations, messages, and source lines.
5. Compares exception names and function context with Markdown/RST and Python docstrings.
6. Fetches up to 500 issues using REST pagination, excludes pull requests, and associates lexical matches with candidates. Matching terms and scores are displayed.
7. Ranks review candidates by demand-weighted score and supplies frequency and conservative severity baselines.
8. Exports CSV, JSON, and Markdown reports.

An existing checkout is reused. If a non-checkout directory already occupies that name, the app stops rather than deleting it; choose another data directory or move the conflicting directory yourself.

## Scoring methodology

The 0–100 score is the weighted sum of four normalized factors:

- **Recurrence (default 30%)**: `min(1, ln(1+n) / ln(11))` where `n` is the count of distinct matched issue records. No issue evidence contributes zero.
- **Recency (default 20%)**: mean exponential decay `2^(-age_days/180)` across matched issues with dates. Missing dates contribute no recency evidence.
- **Issue relevance (default 30%)**: mean lexical relevance from 0 to 1, derived from the exception, function, and message token overlap. It is a heuristic, not semantic proof.
- **Gap confidence (default 20%)**: high=1.0, medium=0.65, low=0.3 according to extraction/matching confidence.

Weights are configurable in the sidebar and normalized to sum to one. Repository stars/popularity are not a score factor. Severity is kept separate: the baseline uses explicit terms such as “critical”, “security”, or “data loss” found in extracted message evidence; no such evidence gives zero severity. The frequency baseline sorts by AST occurrence count. These baselines are comparison methods, not validated ground truth.

## Research evaluation plan

Use several public Python repositories and record their URLs, default branches, analysis dates, API availability, limits, and the scoring weights. Have reviewers label a sampled set of candidates as verified gap, documented, or uncertain, with source and documentation evidence. To estimate false negatives, manually inspect a documented sample of source exception sites not surfaced by the detector. Report precision/recall/F1 only for reviewed labels and state the sampling method. Compare rankings against reviewer relevance judgments using a declared ranking metric (for example NDCG@k), with confidence intervals or per-repository results. Preserve raw exports and methodology versions for reproducibility. Do not claim an improvement before collecting and analyzing those labels.

## Limitations and future scope

- Text matching can miss paraphrases and can mistake incidental mentions for documentation; every result needs review.
- Issues are not necessarily caused by an exception or documentation gap. Lexical overlap approximates attention, not severity or developer demand itself.
- Severity extraction is deliberately narrow and misses implicit impact descriptions.
- Only public REST issues and the latest default-branch snapshot are analyzed; Discussions, commit history, multi-language projects, cross-file type resolution, and semantic matching are out of scope.
- API rate limits and clone/network failures can prevent full analysis. Reports should be interpreted with their warnings and limits.
- This prototype supports research related to SDG 9 (software maintenance infrastructure); SDG 4 is a secondary, indirect educational relevance.

## Project layout

```text
main.py                         Streamlit dashboard
src/analysis.py                 End-to-end orchestration
src/analyzer/                   AST extraction and aggregation
src/documentation/              Documentation corpus and gap matching
src/github/                     URL, API, issue and clone modules
src/prioritization/             Frequency, severity and demand scores
src/reporting/                  CSV, JSON and Markdown exports
tests/                          Unit tests
```

## Tests

Run only this project's tests (rather than tests shipped inside cloned repositories):

```powershell
python -m pytest tests -q --basetemp=.pytest-tmp -p no:cacheprovider
```
