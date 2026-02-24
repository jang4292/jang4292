"""
update_md.py

Fetches all repositories (and their branches) owned by GITHUB_USERNAME via
the GitHub API, then updates:
  - README.md  : inserts/replaces a "My Repositories" section
  - CAREER.md  : auto-calculates current employment duration at Crown Games
"""

import os
import re
import sys
from datetime import date

import requests

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
GITHUB_USERNAME = os.environ.get("GITHUB_USERNAME", "jang4292")

HEADERS = {
    "Authorization": f"token {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

README_PATH = os.path.join(REPO_DIR, "README.md")
CAREER_PATH = os.path.join(REPO_DIR, "CAREER.md")

REPOS_START = "<!-- REPOS_START -->"
REPOS_END = "<!-- REPOS_END -->"

# Crown Games start date (as written in CAREER.md)
CROWN_GAMES_START = date(2019, 7, 8)


# ---------------------------------------------------------------------------
# GitHub API helpers
# ---------------------------------------------------------------------------
def get_all_repos() -> list[dict]:
    """Return all public repositories for GITHUB_USERNAME, sorted by name."""
    repos = []
    page = 1
    while True:
        url = f"https://api.github.com/users/{GITHUB_USERNAME}/repos"
        resp = requests.get(
            url,
            headers=HEADERS,
            params={"per_page": 100, "page": page, "sort": "full_name"},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data:
            break
        repos.extend(data)
        page += 1
    return repos


def get_branches(repo_full_name: str) -> list[str]:
    """Return sorted list of branch names for the given repo."""
    branches = []
    page = 1
    while True:
        url = f"https://api.github.com/repos/{repo_full_name}/branches"
        resp = requests.get(
            url,
            headers=HEADERS,
            params={"per_page": 100, "page": page},
            timeout=30,
        )
        if resp.status_code == 404:
            break
        resp.raise_for_status()
        data = resp.json()
        if not data:
            break
        branches.extend(b["name"] for b in data)
        page += 1
    return sorted(branches)


# ---------------------------------------------------------------------------
# README.md update
# ---------------------------------------------------------------------------
def build_repos_section(repos: list[dict]) -> str:
    """Build a markdown section listing all repos and their branches."""
    today = date.today().strftime("%Y-%m-%d")
    lines = [
        REPOS_START,
        "",
        f"## My Repositories (updated {today})",
        "",
    ]

    for repo in sorted(repos, key=lambda r: r["name"].lower()):
        name = repo["name"]
        html_url = repo["html_url"]
        description = repo.get("description") or ""
        desc_text = f" — {description}" if description else ""
        lines.append(f"### [{name}]({html_url}){desc_text}")

        branches = get_branches(repo["full_name"])
        if branches:
            branch_links = ", ".join(
                f"[{b}]({html_url}/tree/{b})" for b in branches
            )
            lines.append(f"Branches: {branch_links}")
        lines.append("")

    lines.append(REPOS_END)
    return "\n".join(lines)


def update_readme(section: str) -> None:
    with open(README_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = re.compile(
        re.escape(REPOS_START) + r".*?" + re.escape(REPOS_END),
        re.DOTALL,
    )

    if pattern.search(content):
        new_content = pattern.sub(section, content)
    else:
        # Append section at the end of the file
        new_content = content.rstrip("\n") + "\n\n" + section + "\n"

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(f"Updated {README_PATH}")


# ---------------------------------------------------------------------------
# CAREER.md update — auto-calculate months at Crown Games
# ---------------------------------------------------------------------------
def months_between(start: date, end: date) -> int:
    return (end.year - start.year) * 12 + (end.month - start.month)


def update_career() -> None:
    with open(CAREER_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    today = date.today()
    elapsed = months_between(CROWN_GAMES_START, today)
    start_str = CROWN_GAMES_START.strftime("%Y.%m.%d")

    # Replace the first heading line that covers the Crown Games tenure.
    # Allow an optional trailing dot after each date component (e.g. "2019.07.08.").
    pattern = re.compile(
        r"(#\s*" + re.escape(start_str) + r"\.?\s*~\s*(?:current|\d{4}\.\d{2}\.\d{2}\.?))"
        r"(\s*\(\s*Over\s*\d+\s*months?\s*\))",
        re.IGNORECASE,
    )
    replacement = rf"\g<1> ( Over {elapsed} months )"
    new_content, count = pattern.subn(replacement, content)

    if count == 0:
        print("CAREER.md: Crown Games pattern not found — skipping duration update.")
        return

    with open(CAREER_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(f"Updated {CAREER_PATH} — Crown Games duration: {elapsed} months")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main() -> None:
    if not GITHUB_TOKEN:
        print("Warning: GITHUB_TOKEN is not set; API rate limits may apply.", file=sys.stderr)

    print(f"Fetching repositories for {GITHUB_USERNAME} …")
    repos = get_all_repos()
    print(f"Found {len(repos)} repository/repositories.")

    section = build_repos_section(repos)
    update_readme(section)
    update_career()

    print("Done.")


if __name__ == "__main__":
    main()
