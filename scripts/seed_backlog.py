"""Create missing GitHub issues via the user's authenticated gh CLI. Dry-run by default."""
import argparse
import json
import subprocess
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo", required=True, help="owner/repo")
    p.add_argument("--apply", action="store_true", help="Actually create issues")
    a = p.parse_args()
    rows = json.loads((Path(__file__).resolve().parents[1] / "management/backlog.json").read_text())
    if not a.apply:
        for r in rows:
            print(f"[{r['id']}] {r['title']}")
        return
    existing = json.loads(subprocess.check_output(["gh", "issue", "list", "--repo", a.repo, "--state", "all", "--limit", "1000", "--json", "title"], text=True))
    titles = {r["title"].split("]", 1)[0] + "]" for r in existing}
    for r in rows:
        prefix = f"[{r['id']}]"
        if prefix in titles:
            print("Skip", prefix)
            continue
        body = f"Приоритет: {r['priority']}\nПредлагаемая роль: {r['role']}\nКритерии защиты: {r['criteria']}\n\n## Приёмка\n{r['acceptance']}\n\n## Файлы\n{r['files']}\n\nСтатус: план; назначить реального ответственного."
        subprocess.run(["gh", "issue", "create", "--repo", a.repo, "--title", f"{prefix} {r['title']}", "--body", body], check=True)
        titles.add(prefix)


if __name__ == "__main__":
    main()
