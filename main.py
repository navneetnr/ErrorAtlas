"""Streamlit dashboard and compatibility entry point for the FastAPI service."""
from __future__ import annotations

# Re-export the real ASGI application so Render configurations using ``main:app``
# resolve correctly. The object and routes are defined only in backend.app.main.
from backend.app.main import app

def run_dashboard():
    import logging

    import pandas as pd
    import streamlit as st

    from src.analysis import analyze_repository
    from src.prioritization.developer_demand import DemandWeights
    from src.reporting.report_generator import to_csv_report, to_json_report, to_markdown_report

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    st.set_page_config(page_title="ErrorAtlas", page_icon="🧭", layout="wide")
    st.title("🧭 ErrorAtlas")
    st.caption("Find potential error documentation gaps and prioritize them with repository issue evidence.")

    with st.sidebar:
        st.header("Analyze a public repository")
        repo_url = st.text_input("GitHub repository URL", placeholder="https://github.com/psf/requests")
        max_issues = st.slider("Maximum issues to inspect", 50, 500, 300, step=50)
        st.caption("Demand score weights")
        w_recurrence = st.slider("Recurrence", 0.0, 1.0, 0.30, 0.05)
        w_recency = st.slider("Recency", 0.0, 1.0, 0.20, 0.05)
        w_relevance = st.slider("Issue relevance", 0.0, 1.0, 0.30, 0.05)
        w_confidence = st.slider("Gap confidence", 0.0, 1.0, 0.20, 0.05)
        run = st.button("Analyze repository", type="primary", use_container_width=True)

    if run:
        status = st.status("Starting analysis…", expanded=True)
        try:
            weights = DemandWeights(w_recurrence, w_recency, w_relevance, w_confidence)
            result = analyze_repository(repo_url, max_issues=max_issues, progress=status.write, weights=weights)
            st.session_state["analysis_result"] = result
            status.update(label="Analysis complete", state="complete", expanded=False)
        except Exception as exc:
            status.update(label="Analysis failed", state="error")
            st.error(str(exc))

    result = st.session_state.get("analysis_result")
    if not result:
        st.info("Enter a public GitHub repository URL and start an analysis. Repository code is parsed as text and is never executed.")
        st.stop()

    repo = result["repository"]
    gaps = result["potential_gaps"]
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Repository", repo.get("full_name", "Unknown"))
    c2.metric("Python files", result["python_files_analyzed"])
    c3.metric("Exception aggregates", len(result["exceptions"]))
    c4.metric("Potential gaps", len(gaps))
    c5.metric("Actual GitHub issues", result["issues_fetched"] if result["issues_fetched"] is not None else "Unavailable")
    st.caption(f"{repo.get('description') or 'No repository description'} · {repo.get('language') or 'Unknown language'} · ⭐ {repo.get('stars', 0):,}")
    for warning in result.get("warnings", []):
        st.warning(warning)

    overview, priority, issues_tab, detail, exports = st.tabs(["Overview", "Priority comparison", "Issue insights", "Gap details", "Downloads"])
    with overview:
        rows = [{"Exception": g.get("exception_name") or "Unknown", "Kind": g.get("type"),
                 "Status": g.get("documentation_status"), "Confidence": g.get("confidence"),
                 "Occurrences": g.get("occurrences"), "Files": ", ".join(g.get("files", [])),
                 "Functions": ", ".join(g.get("functions", []))} for g in result["gaps"]]
        st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True, alt="Detected exception and documentation status summary")
        stats = result.get("github_issue_stats", {})
        st.subheader("GitHub issue fetching")
        if stats.get("status") == "error":
            st.error(f"Issue API request failed: {stats.get('reason', 'No error detail returned.')}")
        elif stats.get("status") == "not_requested":
            st.info(stats.get("reason", "GitHub issue fetching was not requested."))
        else:
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("API records", stats.get("total_api_records", 0))
            m2.metric("Actual issues", stats.get("actual_issues", 0))
            m3.metric("Relevant issues", stats.get("relevant_issues", 0))
            m4.metric("Duplicates removed", stats.get("duplicates_removed", 0))
            m5.metric("Unrelated filtered", stats.get("unrelated_issues_filtered", 0))
            if stats.get("reason"):
                st.caption(stats["reason"])
            st.caption(f"Pages fetched: {stats.get('pages_fetched', 0)} · Pull requests excluded: {stats.get('pull_requests_excluded', 0)} · Rate limit remaining: {stats.get('rate_limit_remaining', 'unknown')}")
        st.caption("'Undocumented' means no textual match was found by the configured matcher; treat it as a review candidate, not proof of missing documentation.")
    with priority:
        if gaps:
            chart = pd.DataFrame([{"Exception": g.get("exception_name") or "Unknown",
                                   "Demand weighted": g.get("demand_score", 0),
                                   "Frequency rank": g.get("frequency_rank"),
                                   "Severity rank": g.get("severity_rank")} for g in gaps])
            st.dataframe(chart, width="stretch", hide_index=True, alt="Priority scores and independent frequency and severity rankings")
            st.bar_chart(chart.set_index("Exception")[["Demand weighted"]], alt="Demand-weighted scores for potential documentation gaps")
            selected = st.selectbox("Score breakdown", gaps, format_func=lambda g: f"{g.get('exception_name')} — {g.get('demand_score')}/100")
            st.json({"score": selected.get("demand_score"), "factors": selected.get("score_factors"),
                     "weighted points": selected.get("score_breakdown"), "weights": selected.get("scoring_weights")})
            st.caption(selected.get("demand_explanation", "Insufficient GitHub issue evidence for developer-demand scoring."))
            st.caption("Frequency ranks AST occurrence counts. Severity ranks explicit severity terms found in extracted exception messages. Neither is a validated measure of real-world impact.")
        else:
            st.success("No potential gaps were identified by the current matching rules.")
    with issues_tab:
        issue_rows = []
        for gap in gaps:
            for issue in gap.get("related_issues", []):
                issue_rows.append({"Gap": gap.get("exception_name"), "Issue": issue.get("title"), "Number": issue.get("number"),
                                   "Relevance": issue.get("relevance"), "Matched terms": ", ".join(issue.get("matched_terms", [])),
                                   "Updated": issue.get("updated_at"), "URL": issue.get("url")})
        if issue_rows:
            st.dataframe(pd.DataFrame(issue_rows), width="stretch", hide_index=True, alt="GitHub issues matched to detected error candidates", column_config={"URL": st.column_config.LinkColumn()})
        else:
            st.info("No issue evidence matched the detected exception names, functions, or messages.")
    with detail:
        options = gaps or result["gaps"]
        if options:
            selected = st.selectbox("Select an error candidate", options, format_func=lambda g: f"{g.get('exception_name') or 'Unknown'} ({g.get('documentation_status')})", key="detail_gap")
            st.subheader(selected.get("exception_name") or "Unknown exception")
            st.write(selected.get("reasoning"))
            st.write("**Source locations**")
            st.json(selected.get("locations", []))
            st.write("**Why it is considered undocumented**")
            st.write(selected.get("reasoning"))
            st.write("**Suggested documentation improvement**")
            st.write(selected.get("documentation_improvement_suggestion", "Document the error conditions and expected handling based on the source evidence."))
            st.write("**Documentation evidence**")
            st.json(selected.get("evidence", []))
            st.write("**Related issues**")
            st.json(selected.get("related_issues", []))
        else:
            st.info("No exception evidence was extracted.")
    with exports:
        st.download_button("Download gaps CSV", to_csv_report(result["gaps"]), "erroratlas-gaps.csv", "text/csv")
        st.download_button("Download full JSON", to_json_report(result), "erroratlas-analysis.json", "application/json")
        st.download_button("Download Markdown summary", to_markdown_report(result), "erroratlas-report.md", "text/markdown")
        with st.expander("Analysis limits"):
            st.json(result.get("analysis_limits", {}))
            st.write("Results reflect the default branch snapshot and public REST API data available at analysis time. Issue-text overlap is a heuristic demand signal; it does not establish severity, causation, or an undocumented defect.")

if __name__ == "__main__":
    run_dashboard()
