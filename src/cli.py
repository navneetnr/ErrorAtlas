"""Command-line interface for local and GitHub repository analysis."""
import argparse
from pathlib import Path

from src.analysis_engine import analyze_target

def main():
    parser=argparse.ArgumentParser(description="Analyze a local or public GitHub repository without executing its code.")
    parser.add_argument("target",help="Repository path or HTTPS GitHub repository URL")
    parser.add_argument("--output",type=Path,default=Path("reports"),help="Directory for JSON and Markdown reports")
    parser.add_argument("--max-files",type=int,default=10000)
    parser.add_argument("--max-file-mb",type=int,default=2)
    parser.add_argument("--max-repository-mb",type=int,default=512)
    parser.add_argument("--timeout",type=int,default=120)
    parser.add_argument("--max-issues",type=int,default=300)
    args=parser.parse_args()
    limits={"max_files":args.max_files,"max_file_bytes":args.max_file_mb*1024*1024,
            "max_repository_bytes":args.max_repository_mb*1024*1024,"timeout_seconds":args.timeout}
    report=analyze_target(args.target,output_dir=args.output,limits=limits,max_issues=args.max_issues)
    print(f"Analyzed {report['repository']['files_analyzed']} files across {len(report['supported_languages'])} language(s).")
    print(f"Errors: {report['error_count']} | undocumented: {report['documentation_status_counts']['undocumented']} | uncertain: {report['documentation_status_counts']['uncertain']}")
    issue_stats=report["github_issue_stats"]
    print(f"GitHub issues: status={issue_stats['status']} API records={issue_stats.get('total_api_records')} actual={issue_stats.get('actual_issues')} relevant={issue_stats.get('relevant_issues')} duplicates={issue_stats.get('duplicates_removed')} unrelated={issue_stats.get('unrelated_issues_filtered')}")
    if issue_stats.get("reason"):
        print(f"GitHub issue detail: {issue_stats['reason']}")
    print(f"Reports: {args.output / 'erroratlas-report.json'} and {args.output / 'erroratlas-report.md'}")
    print("Documentation improvement suggestions are included in the report; no separate docs were generated.")

if __name__=="__main__": main()
