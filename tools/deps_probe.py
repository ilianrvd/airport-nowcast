"""Weekly dependency probe.

Compares the newest installed versions (installed without upper bounds) with the
bounds in requirements.txt. Writes a Markdown report and prints the number of
packages whose newest version is outside the bounds.

Usage: python tools/deps_probe.py REQUIREMENTS REPORT_MD TESTS_OUTCOME
"""
import sys
from importlib.metadata import PackageNotFoundError, version

from packaging.requirements import Requirement


def read_requirements(path):
    reqs = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                reqs.append(Requirement(line))
    return reqs


def main():
    req_path, report_path, tests_outcome = sys.argv[1:4]
    rows, outside = [], []
    for req in read_requirements(req_path):
        try:
            v = version(req.name)
        except PackageNotFoundError:
            v = "—"
        ok = v != "—" and req.specifier.contains(v, prereleases=False)
        rows.append(f"| {req.name} | `{req.specifier}` | {v} | {'да' if ok else '**не**'} |")
        if not ok:
            outside.append(req.name)

    tests_ok = tests_outcome == "success"
    lines = [
        "Седмична проба на зависимостите: инсталирани са най-новите версии без горните граници от `requirements.txt`.",
        "",
        f"Тестове с най-новите версии: {'минават' if tests_ok else '**падат**'}.",
        "",
        "| Пакет | Граница | Най-нова | В границата |",
        "|---|---|---|---|",
        *rows,
        "",
    ]
    if outside and tests_ok:
        lines.append("Тестовете минават. Границата може да се вдигне с отделен PR.")
    elif outside:
        lines.append("Тестовете падат с новата версия. Границата остава, докато кодът не се поправи.")
    elif not tests_ok:
        lines.append("Всички версии са в границите, но тестовете падат. Вероятно е косвена зависимост.")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(len(outside) + (0 if tests_ok else 1))


if __name__ == "__main__":
    main()
