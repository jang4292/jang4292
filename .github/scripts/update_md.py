"""
update_md.py
============

[EN] Automated Markdown updater for the GitHub profile repository.
     Fetches all repositories (and their branches) owned by GITHUB_USERNAME
     via the GitHub REST API and refreshes the following files:

       - README.md  : inserts/replaces a "My Repositories / 내 저장소 목록" section
                      listing every repo with clickable branch links.
       - CAREER.md  : auto-calculates the current employment duration at
                      Crown Games so the "Over X months" figure stays accurate.

[KO] GitHub 프로필 저장소용 자동 마크다운 업데이트 스크립트.
     GitHub REST API를 통해 GITHUB_USERNAME이 보유한 모든 저장소와
     하위 브랜치를 조회하여 아래 파일들을 최신 상태로 갱신합니다.

       - README.md  : 모든 저장소와 브랜치 목록을 담은 섹션을 삽입/교체합니다.
                      (HTML 주석 마커 <!-- REPOS_START --> ~ <!-- REPOS_END --> 사용)
       - CAREER.md  : 크라운게임즈 재직 기간(개월 수)을 현재 날짜 기준으로
                      자동 재계산하여 업데이트합니다.

[실행 방법 / How to run]
  환경 변수(Environment variables):
    GITHUB_TOKEN    : GitHub Personal Access Token (선택 / optional, 없으면 API 제한)
    GITHUB_USERNAME : 대상 GitHub 사용자명 (기본값: jang4292)

  직접 실행 (Direct execution):
    python .github/scripts/update_md.py
"""

import os
import re
import sys
from datetime import date

import requests

# ---------------------------------------------------------------------------
# 설정 / Configuration
# ---------------------------------------------------------------------------

# GitHub API 인증 토큰 (GitHub Actions에서는 secrets.GITHUB_TOKEN으로 자동 주입됨)
# GitHub API authentication token (auto-injected by GitHub Actions via secrets.GITHUB_TOKEN)
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")

# 업데이트 대상 GitHub 사용자명 / Target GitHub username to update
GITHUB_USERNAME = os.environ.get("GITHUB_USERNAME", "jang4292")

# GitHub REST API 요청 헤더 / Request headers for the GitHub REST API
HEADERS = {
    "Authorization": f"token {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
}

# 스크립트가 위치한 .github/scripts/에서 두 단계 위가 저장소 루트
# The repository root is two levels above .github/scripts/
REPO_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

README_PATH = os.path.join(REPO_DIR, "README.md")
CAREER_PATH = os.path.join(REPO_DIR, "CAREER.md")

# README.md 내에서 저장소 목록 섹션의 시작/끝을 나타내는 HTML 마커
# HTML comment markers that delimit the repositories section inside README.md
REPOS_START = "<!-- REPOS_START -->"
REPOS_END = "<!-- REPOS_END -->"

# CAREER.md에 기록된 크라운게임즈 입사일 / Crown Games employment start date as in CAREER.md
CROWN_GAMES_START = date(2019, 7, 8)


# ---------------------------------------------------------------------------
# GitHub API 헬퍼 함수 / GitHub API helper functions
# ---------------------------------------------------------------------------

def get_all_repos() -> list[dict]:
    """
    [EN] Fetch all public repositories for GITHUB_USERNAME from the GitHub API.
         Uses pagination (100 repos per page) to ensure every repository is
         returned regardless of how many the account has.
         Results are returned in full_name alphabetical order.

    [KO] GitHub API를 통해 GITHUB_USERNAME의 모든 공개 저장소를 가져옵니다.
         페이지당 100개씩 페이지네이션 처리하므로, 저장소 수에 관계없이
         모든 저장소가 빠짐없이 반환됩니다.
         결과는 full_name(소문자) 기준 알파벳 순으로 정렬됩니다.
    """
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
    """
    [EN] Return a sorted list of all branch names for the given repository.
         Uses pagination (100 branches per page) to handle repos with many
         branches. Returns an empty list if the repo is not found (404).

    [KO] 지정한 저장소의 모든 브랜치 이름을 정렬된 리스트로 반환합니다.
         페이지당 100개씩 페이지네이션 처리하므로 브랜치가 아무리 많아도
         전부 반환됩니다. 저장소가 존재하지 않으면(404) 빈 리스트를 반환합니다.

    Args / 인자:
        repo_full_name (str): "owner/repo" 형식의 저장소 전체 이름
                              Repository full name in "owner/repo" format.
    """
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
# README.md 업데이트 / README.md update
# ---------------------------------------------------------------------------

def build_repos_section(repos: list[dict]) -> str:
    """
    [EN] Build the complete markdown block that will be injected into README.md.
         Each repository is rendered as a level-3 heading with a hyperlink,
         an optional description, and a comma-separated list of branch links.
         The block is wrapped in HTML comment markers so subsequent runs can
         locate and replace it idempotently.

    [KO] README.md에 삽입할 마크다운 블록을 생성합니다.
         저장소마다 이름(링크), 설명(있을 경우), 브랜치 링크 목록을
         H3 제목 형태로 렌더링합니다.
         블록은 HTML 주석 마커로 감싸져 있어, 다음 실행 시 동일 위치를
         찾아 덮어쓸 수 있습니다(멱등성 보장).

    Args / 인자:
        repos (list[dict]): get_all_repos()에서 반환된 저장소 목록
                            List of repository objects from get_all_repos().
    """
    today = date.today().strftime("%Y-%m-%d")
    lines = [
        REPOS_START,
        "",
        f"## My Repositories / 내 저장소 목록 (updated {today})",
        "",
        "> 이 섹션은 매일 자동으로 갱신됩니다. "
        "/ This section is automatically refreshed every day.",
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
            # 브랜치 목록 / Branch list
            lines.append(f"브랜치 / Branches: {branch_links}")
        lines.append("")

    lines.append(REPOS_END)
    return "\n".join(lines)


def update_readme(section: str) -> None:
    """
    [EN] Write the repositories section into README.md.
         If the REPOS_START/REPOS_END markers already exist the content between
         them is replaced. If they do not exist the section is appended to the
         end of the file.

    [KO] 저장소 목록 섹션을 README.md에 기록합니다.
         REPOS_START/REPOS_END 마커가 이미 존재하면 그 사이 내용을 교체하고,
         마커가 없으면 파일 끝에 섹션을 추가합니다.
    """
    with open(README_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    pattern = re.compile(
        re.escape(REPOS_START) + r".*?" + re.escape(REPOS_END),
        re.DOTALL,
    )

    if pattern.search(content):
        # 기존 섹션 교체 / Replace existing section
        new_content = pattern.sub(section, content)
    else:
        # 파일 끝에 섹션 추가 / Append section at the end of the file
        new_content = content.rstrip("\n") + "\n\n" + section + "\n"

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(f"[완료/Done] README.md 업데이트 완료 → {README_PATH}")


# ---------------------------------------------------------------------------
# CAREER.md 업데이트 / CAREER.md update
# ---------------------------------------------------------------------------

def months_between(start: date, end: date) -> int:
    """
    [EN] Calculate the number of complete calendar months between two dates.
         Day-of-month differences are intentionally ignored so that the figure
         matches the coarse "Over X months" phrasing already used in CAREER.md.

    [KO] 두 날짜 사이의 월 수를 계산합니다.
         일(day) 단위 차이는 무시하며, CAREER.md에서 이미 사용 중인
         "Over X months" 표현의 정밀도에 맞춥니다.
    """
    return (end.year - start.year) * 12 + (end.month - start.month)


def update_career() -> None:
    """
    [EN] Update the Crown Games employment duration in CAREER.md.
         Finds the heading line that starts with the Crown Games start date
         (e.g. "# 2019.07.08. ~ current ( Over 60 months )") and replaces the
         month count with the value calculated from today's date.
         Handles an optional trailing dot after each date segment as found in
         the original file (e.g. "2019.07.08." vs "2019.07.08").

    [KO] CAREER.md에서 크라운게임즈 재직 기간(개월 수)을 오늘 날짜 기준으로
         자동 갱신합니다.
         입사일로 시작하는 헤딩 라인(예: "# 2019.07.08. ~ current ( Over 60 months )")을
         찾아 괄호 안의 개월 수를 현재 기준으로 교체합니다.
         원본 파일에 날짜 뒤 점(.)이 붙어 있는 경우(예: "2019.07.08.")도
         정상 처리합니다.
    """
    with open(CAREER_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    today = date.today()
    elapsed = months_between(CROWN_GAMES_START, today)
    start_str = CROWN_GAMES_START.strftime("%Y.%m.%d")

    # 크라운게임즈 입사일로 시작하는 헤딩 라인을 탐지합니다.
    # 날짜 뒤 선택적 점(.)과 "current" 또는 종료 날짜를 모두 허용합니다.
    # Detects the heading line starting with the Crown Games start date.
    # Allows an optional trailing dot (e.g. "2019.07.08.") and both
    # "current" and an explicit end date.
    pattern = re.compile(
        r"(#\s*" + re.escape(start_str) + r"\.?\s*~\s*(?:current|\d{4}\.\d{2}\.\d{2}\.?))"
        r"(\s*\(\s*Over\s*\d+\s*months?\s*\))",
        re.IGNORECASE,
    )
    replacement = rf"\g<1> ( Over {elapsed} months )"
    new_content, count = pattern.subn(replacement, content)

    if count == 0:
        print(
            "CAREER.md: 크라운게임즈 패턴을 찾을 수 없습니다 — 재직 기간 업데이트를 건너뜁니다.\n"
            "CAREER.md: Crown Games pattern not found — skipping duration update."
        )
        return

    with open(CAREER_PATH, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(
        f"[완료/Done] CAREER.md 업데이트 완료 — 크라운게임즈 재직 기간: {elapsed}개월\n"
        f"           Updated {CAREER_PATH} — Crown Games duration: {elapsed} months"
    )


# ---------------------------------------------------------------------------
# 진입점 / Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    """
    [EN] Orchestrate the full update pipeline:
           1. Validate that a GitHub token is available (warn if missing).
           2. Fetch all repositories for GITHUB_USERNAME (paginated).
           3. For each repository, fetch all branches (paginated).
           4. Build the repositories markdown section and write it to README.md.
           5. Recalculate Crown Games tenure and write it to CAREER.md.

    [KO] 전체 업데이트 파이프라인을 순서대로 실행합니다:
           1. GitHub 토큰 유무를 확인합니다(없으면 경고만 출력).
           2. GITHUB_USERNAME의 모든 저장소를 페이지네이션으로 가져옵니다.
           3. 각 저장소의 모든 브랜치를 페이지네이션으로 가져옵니다.
           4. 저장소 목록 마크다운 섹션을 생성하여 README.md에 기록합니다.
           5. 크라운게임즈 재직 기간을 재계산하여 CAREER.md에 기록합니다.
    """
    if not GITHUB_TOKEN:
        print(
            "경고: GITHUB_TOKEN이 설정되지 않았습니다. API 요청 한도 제한이 적용될 수 있습니다.\n"
            "Warning: GITHUB_TOKEN is not set; API rate limits may apply.",
            file=sys.stderr,
        )

    print(f"[시작/Start] {GITHUB_USERNAME}의 저장소 목록을 가져오는 중 …")
    print(f"            Fetching repositories for {GITHUB_USERNAME} …")
    repos = get_all_repos()
    print(f"[확인/Found] 저장소 {len(repos)}개 발견 / Found {len(repos)} repository/repositories.")

    section = build_repos_section(repos)
    update_readme(section)
    update_career()

    print("[완료/Done] 모든 작업이 완료되었습니다. / All tasks completed.")


if __name__ == "__main__":
    main()
