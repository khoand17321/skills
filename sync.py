"""Mirror upstream main and propose validated snapshots for human review."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

FORK = "khoand17321/skills"
UPSTREAM = "mattpocock/skills"
PLUGIN = "mattpocock-skills"
MANUAL = set("grill-with-docs to-spec to-tickets implement-spec improve-codebase-architecture retro".split())
REQUIRED = MANUAL | set("tdd code-review prototype domain-modeling codebase-design diagnosing-bugs pr".split())
LOCAL = set("feature code-quality conventions design-patterns java-modern jpa-patterns logging-patterns spring-boot testing-patterns".split())


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def validate(repo, sha):
    """Inspect Git blobs as data. Do not execute or check out candidate files."""
    require(re.fullmatch(r"[0-9a-f]{40}", sha), "Expected full commit ID")
    paths = set()
    for line in git(repo, "ls-tree", "-r", sha).splitlines():
        meta, path = line.split("\t", 1)
        require(meta.startswith(("100644 blob ", "100755 blob ")), "Unexpected link or submodule")
        require(not path.startswith(("hooks/", "agents/", "commands/", ".mcp.json", ".lsp.json",
                                     ".codex-plugin/", ".agents/plugins/", "output-styles/")),
                "Unexpected plugin capability")
        paths.add(path)

    def read(path):
        require(path in paths, f"Missing {path}")
        return git(repo, "show", f"{sha}:{path}")

    manifest = json.loads(read(".claude-plugin/plugin.json"))
    allowed = {"name", "version", "description", "author", "homepage", "repository", "license", "keywords", "skills"}
    require(not (set(manifest) - allowed), f"Review new manifest fields {sorted(set(manifest) - allowed)}")
    require(manifest.get("name") == PLUGIN and manifest.get("version"), "Invalid plugin metadata")
    market = json.loads(read(".claude-plugin/marketplace.json"))
    entries = market.get("plugins", [])
    require(market.get("name") == "mattpocock" and len(entries) == 1, "Unexpected marketplace")
    entry = entries[0]
    require(entry.get("name") == PLUGIN and entry.get("source") == "./", "Unexpected plugin source")
    require(set(entry) <= {"name", "version", "source", "description", "category", "keywords"}, "Review marketplace fields")
    require(entry.get("version", manifest["version"]) == manifest["version"], "Version mismatch")
    seen = set()
    for folder in manifest["skills"]:
        match = re.fullmatch(r"\./skills/(engineering|productivity)/([a-z0-9-]+)", folder)
        require(match, "Expected a promoted skill path")
        name = match[2]
        require(name not in seen | LOCAL, f"Duplicate or reserved name {name}")
        seen.add(name)
        body = read(folder[2:] + "/SKILL.md")
        header = re.match(r"^---\n(.*?)\n---\n.+", body, re.S)
        require(header and f"name: {name}" in header[1].splitlines()
                and re.search(r"^description: \S", header[1], re.M), f"Invalid skill {name}")
        if name in REQUIRED:
            policy = read(folder[2:] + "/agents/openai.yaml")
            manual = "disable-model-invocation: true" in header[1].splitlines()
            explicit = bool(re.search(r"^\s*allow_implicit_invocation:\s*false\s*$", policy, re.M))
            require(manual == explicit == (name in MANUAL), f"Review invocation policy for {name}")
    require(REQUIRED <= seen, f"Missing skills {sorted(REQUIRED - seen)}")
    print(f"Validated {len(seen)} skills at {sha}")


def ancestor(repo, base, tip):
    result = subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", base, tip])
    require(result.returncode in (0, 1), "Cannot verify ancestry")
    return result.returncode == 0


def promote(repo, main, stable, head, api):
    require(ancestor(repo, main, head), "Fork main diverged. Review before synchronizing.")
    if main != head:
        api.advance_main(head)
    if ancestor(repo, head, stable):
        validate(repo, head)
        print("No pending upstream changes.")
        return
    try:
        validate(repo, head)
    except Exception:
        api.status(head, "failure")
        raise
    api.status(head, "success")
    if not api.pull_requests():
        api.create_pr()


class GitHub:
    def request(self, method, path, **fields):
        args = ["gh", "api", "--method", method, f"repos/{FORK}/{path}"]
        for key, value in fields.items():
            args.extend(["-f", f"{key}={value}"])
        return json.loads(subprocess.check_output(args, text=True))

    def advance_main(self, head):
        # GitHub's update ref endpoint defaults to force=false.
        result = self.request("PATCH", "git/refs/heads/main", sha=head)
        require(result["object"]["sha"] == head, "Unexpected mirror commit")
        print(f"Advanced main to {head}")

    def status(self, sha, state):
        url = f"https://github.com/{FORK}/actions/runs/{os.environ['GITHUB_RUN_ID']}"
        self.request("POST", "statuses/" + sha, state=state, context="asf/skills",
                     description="Skill manifest and invocation checks", target_url=url)

    def pull_requests(self):
        return self.request("GET", "pulls", head=FORK.split("/")[0] + ":main", base="stable", state="open")

    def create_pr(self):
        pr = self.request("POST", "pulls", head="main", base="stable",
                          title="Review Matt Pocock skills for stable",
                          body="Review the current head SHA, check asf/skills, and inspect workflow and skill changes. "
                               "Use a merge commit to retain upstream history. Roll out only after approval.")
        print(pr["html_url"])


def run():
    require(os.environ.get("GITHUB_REPOSITORY") == FORK and
            os.environ.get("GITHUB_REF") == "refs/heads/automation", "Unexpected workflow or branch")
    with tempfile.TemporaryDirectory() as repo:
        git(repo, "init", "-q")
        git(repo, "fetch", "--quiet", "--no-tags", f"https://github.com/{FORK}.git",
            "refs/heads/main:refs/heads/mirror", "refs/heads/stable:refs/heads/stable")
        git(repo, "fetch", "--quiet", "--no-tags", f"https://github.com/{UPSTREAM}.git",
            "refs/heads/main:refs/heads/source")
        commits = [git(repo, "rev-parse", "refs/heads/" + name) for name in ("mirror", "stable", "source")]
        promote(repo, *commits, GitHub())


if __name__ == "__main__":
    if len(sys.argv) == 3:
        validate(Path(sys.argv[1]), sys.argv[2])
    elif len(sys.argv) == 1:
        run()
    else:
        sys.exit("Usage: python3 sync.py [checkout commit-sha]")
