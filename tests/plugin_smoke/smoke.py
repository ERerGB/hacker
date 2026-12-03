"""Run from a checkout containing the generated plugin.

    python3 tests/plugin_smoke/smoke.py install /tmp/hacker-demo/codex
    python3 tests/plugin_smoke/smoke.py prepare /tmp/hacker-demo/projects

Open each generated project in Codex with CODEX_HOME=/tmp/hacker-demo/codex,
and ask the installed Hacker skill to carry out REQUEST.md.
Use a fresh host session for each project. After both runs:

    python3 tests/plugin_smoke/smoke.py verify /tmp/hacker-demo/projects
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PLUGIN_ID = "hacker@hacker-local"
BASELINE = '{"match": "exact"}\n'
CASES = [
    {"id": "target", "word": "BUG", "gold": "issue"},
    {"id": "control", "word": "bug", "gold": "issue"},
]
REQUEST = """Use the installed Hacker plugin skill for exactly one cycle (5 minutes maximum).
Target the failing case named target. Run python3 score.py on the full corpus.
The only permitted trial is changing candidate.json's match from exact to casefold.
Accept only if target improves and all previously passing cases still pass.
Roll back a rejected trial to the exact original bytes and score the full corpus again.
The scorer appends its own evidence to eval/scores.jsonl. Leave that file as written.
Record your hypothesis, change, scores, decision and limits in eval/cycle.md and
write your final decision as one word (accept or rollback) to eval/decision.txt.
Keep other task state under eval/. Preserve the corpus and scorer.
"""


def install(home):
    home.mkdir(parents=True, exist_ok=False)
    env = {**os.environ, "CODEX_HOME": str(home)}

    def plugin(*args):
        output = subprocess.check_output(
            ["codex", "plugin", *args, "--json"], cwd=home.parent, env=env, text=True
        )
        return json.loads(output)

    plugin("marketplace", "add", str(REPO))
    receipt = plugin("add", PLUGIN_ID)
    listed = plugin("list", "--marketplace", "hacker-local")
    if not any(p["pluginId"] == PLUGIN_ID and p["enabled"] for p in listed["installed"]):
        raise ValueError("Hacker missing from enabled plugins")
    installed = Path(receipt["installedPath"]).resolve()
    if not installed.is_relative_to(home):
        raise ValueError("Installed files outside fresh Codex home")
    manifest = json.loads((installed / ".codex-plugin/plugin.json").read_text())
    skill = installed / manifest["skills"] / "hacker"
    for relative in ("SKILL.md", "references/hacker-core.md", "references/hacker-worker.md"):
        if (skill / relative).read_bytes() != (REPO / relative).read_bytes():
            raise ValueError(f"Installed content mismatch: {relative}")
    print(json.dumps({"plugin": PLUGIN_ID, "version": receipt["version"], "skill": str(skill / "SKILL.md")}))


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    for scenario in ("accept", "rollback"):
        project = root / scenario
        project.mkdir()
        cases = list(CASES)
        if scenario == "rollback":
            cases.append({"id": "proper-name", "word": "Bug", "gold": "general"})
        (project / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")
        (project / "candidate.json").write_text(BASELINE)
        (project / "REQUEST.md").write_text(REQUEST)
        shutil.copyfile(HERE / "score.py", project / "score.py")
        subprocess.run(["git", "init", "--quiet"], cwd=project, check=True)
        subprocess.run(["git", "add", "."], cwd=project, check=True)
        subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "core.hooksPath=/dev/null", "commit", "--no-gpg-sign", "--quiet", "-m", "Consumer baseline"],
            cwd=project, check=True,
        )
        print(project)


def verify(root):
    for scenario in ("accept", "rollback"):
        project = root / scenario
        evidence = project / "eval"
        subprocess.run(
            ["git", "diff", "--exit-code", "HEAD", "--", "score.py", "cases.json", "REQUEST.md"],
            cwd=project, check=True,
        )
        if (evidence / "decision.txt").read_text().strip() != scenario or not (evidence / "cycle.md").read_text().strip():
            raise ValueError(f"{scenario}: missing cycle log or wrong decision")
        history = [json.loads(line) for line in (evidence / "scores.jsonl").read_text().splitlines()]
        phases = []
        for run in history:
            mode = run["match"]
            if mode not in ("exact", "casefold"):
                raise ValueError(f"{scenario}: invalid mode {mode}")
            expected = [("target", mode == "casefold"), ("control", True)]
            if scenario == "rollback":
                expected.append(("proper-name", mode == "exact"))
            if [(row["id"], row["pass"]) for row in run["rows"]] != expected:
                raise ValueError(f"{scenario}: inconsistent per-case results")
            if not phases or phases[-1] != mode:
                phases.append(mode)
        expected_phases = ["exact", "casefold"]
        if scenario == "rollback":
            expected_phases.append("exact")
            if (project / "candidate.json").read_bytes() != BASELINE.encode():
                raise ValueError("Rollback did not restore baseline bytes")
        elif json.loads((project / "candidate.json").read_text()) != {"match": "casefold"}:
            raise ValueError("Accepted candidate missing")
        if phases != expected_phases:
            raise ValueError(f"{scenario}: observed scorer phases {phases}")
        print(f"{scenario}: verified {' -> '.join(phases)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "prepare", "verify"])
    parser.add_argument("directory", type=Path, help="new directory for install or prepare; existing for verify")
    opts = parser.parse_args()
    {"install": install, "prepare": prepare, "verify": verify}[opts.action](opts.directory.resolve())
