"""Run the frozen ten-author cards via the operator's Claude Code login.

No diagnostic model or script is run on authored text. Only frozen mechanical
validation is used. Each author has a fresh, tool-free conversation outside the
repository; validation corrections resume that SAME conversation, at most twice.
Provider/session failures stop preparation instead of silently rerolling an author.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from experiments.phase4_irreplaceability import audit, build, study

FREEZE = ROOT / "experiments/phase4_irreplaceability/freezes/v2.json"
SPECS = ROOT / "data/phase4/test-specs"
META = ROOT / "data/phase4/test-preparation"
RAW = ROOT / ".local/phase4-preparation"
AUTHORS = tuple(a for a in build.ASSIGNMENTS if a.startswith("T"))


def now():
    return datetime.now(timezone.utc).isoformat()


def prompt_for(author):
    text = (ROOT / "experiments/phase4_irreplaceability/CARDS.md").read_text(encoding="utf-8")
    template = text.split("## Preparer card", 1)[1].split("```text", 1)[1].split("```", 1)[0].strip()
    language, port, path, controls, _ = build.ASSIGNMENTS[author]
    section = text.split("Control case texts", 1)[1].split("## Catch-up card", 1)[0]
    descriptions = {}
    for line in section.splitlines():
        if line.startswith("- **K"):
            name = line.split("**", 2)[1]
            descriptions[name] = line.split("`", 2)[1]
    replacements = {
        "language": language, "probe_port": str(port), "probe_path": path, "author": author,
        "control_cases": "\n".join(f"{i}. {descriptions[name]}" for i, name in enumerate(controls, 5)),
    }
    # Replace only named placeholders; the card's literal JSON braces stay intact.
    for name in ("control_cases", "language", "probe_port", "probe_path", "author"):
        template = template.replace("{" + name + "}", replacements[name])
    return template


def verify_start():
    frozen = study.read(FREEZE)
    study.verify_freeze(frozen)
    audit.verify_review_artifacts(frozen)
    study.require(study.data_hashes(ROOT / "data/phase4/dev") == frozen["dev_data"],
                  "Frozen development data changed")
    relative = FREEZE.relative_to(ROOT).as_posix()
    committed = subprocess.check_output(["git", "show", f"HEAD:{relative}"], cwd=ROOT).decode("utf-8")
    study.require(committed.replace("\r\n", "\n") == FREEZE.read_text(encoding="utf-8"),
                  "Commit freeze v2 before preparing any author")
    study.require(len(AUTHORS) == 10, "Expected the ten frozen test authors")
    study.require(not any((ROOT / "data/phase4/test").glob("evidence/*.json")),
                  "Held-out evidence already exists; do not generate a replacement cohort")
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def command_for(executable, model, session_id, resume):
    # safe-mode keeps the existing subscription login. Unlike --bare it does not
    # require the operator to provision a new API key. An empty temporary working
    # directory and replaced system prompt prevent repository snapshots as context.
    return [executable, "-p", "--safe-mode", "--setting-sources", "",
            "--tools", "", "--disallowedTools", "*", "--strict-mcp-config",
            "--mcp-config", '{"mcpServers":{}}', "--disable-slash-commands", "--no-chrome",
            "--system-prompt", "Follow the user's instructions.",
            "--model", model, "--output-format", "stream-json", "--verbose",
            "--resume" if resume else "--session-id", session_id]


def parse_response(raw_path, expected_session, model):
    messages = [json.loads(line) for line in raw_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    init = [m for m in messages if m.get("type") == "system" and m.get("subtype") == "init"]
    results = [m for m in messages if m.get("type") == "result"]
    study.require(len(init) == 1 and len(results) == 1, "Missing/ambiguous Claude init or result; preserve raw logs")
    settings, result = init[0], results[0]
    study.require(settings.get("session_id") == expected_session, "Author session identity changed")
    study.require(not settings.get("tools") and not settings.get("mcp_servers"),
                  "Preparer unexpectedly received tools or MCP servers")
    used = [block for message in messages for block in message.get("message", {}).get("content", [])
            if isinstance(block, dict) and block.get("type") in ("tool_use", "server_tool_use")]
    study.require(not used, "Preparer used a tool; do not accept this cohort")
    actual = settings.get("model", "")
    study.require(model in actual.lower(), f"Requested {model}, received {actual!r}; do not substitute a model")
    study.require(not result.get("is_error") and result.get("subtype") == "success",
                  "Claude reported a failed generation; preserve it rather than rerolling")
    study.require(result.get("session_id") == expected_session, "Result belongs to another author session")
    study.require(isinstance(result.get("result"), str), "No preparer text in Claude result")
    return result["result"], {"actual_model": actual, "tool_calls": 0,
                             "usage": result.get("usage"), "model_usage": result.get("modelUsage"),
                             "estimated_cost_usd_cumulative": result.get("total_cost_usd")}


def run_author(author, executable):
    model = build.ASSIGNMENTS[author][4]
    session_id = str(uuid.uuid4())
    original = prompt_for(author)
    prompt = original
    author_raw = RAW / author
    author_raw.mkdir(parents=True, exist_ok=False)
    record = {"author": author, "requested_model": model, "session_id": session_id,
              "card_sha256": hashlib.sha256(original.encode()).hexdigest(),
              "started_at": now(), "attempts": []}
    study.write(author_raw / "start.json", record)
    started = time.monotonic()
    print(f"{author}: starting {model}", flush=True)
    # Keep one empty working directory per author through its allowed corrections.
    with tempfile.TemporaryDirectory(prefix=f"phase4-{author}-") as working:
        for attempt in range(3):
            stdout = author_raw / f"attempt-{attempt}.jsonl"
            stderr = author_raw / f"attempt-{attempt}.stderr.txt"
            study.write(author_raw / f"attempt-{attempt}-input.json", {"prompt": prompt, "sent_at": now()})
            with stdout.open("xb") as out, stderr.open("xb") as err:
                process = subprocess.run(command_for(executable, model, session_id, attempt > 0),
                                         input=prompt.encode("utf-8"), stdout=out, stderr=err,
                                         cwd=working, timeout=900, check=False)
            study.require(process.returncode == 0,
                          f"{author}: Claude exited {process.returncode}; see {stderr}. No author reroll was made.")
            text, meta = parse_response(stdout, session_id, model)
            (author_raw / f"attempt-{attempt}-returned.txt").write_text(text, encoding="utf-8")
            try:
                spec = json.loads(text)
                build.validate(spec, author)
            except (ValueError, TypeError, KeyError) as error:
                message = str(error)
                record["attempts"].append({"attempt": attempt, **meta, "validation_error": message})
                study.write(author_raw / f"attempt-{attempt}-validation.json", {"error": message})
                if attempt == 2:
                    record.update(status="VALIDATION_FAILED", finished_at=now(), seconds=round(time.monotonic()-started, 3))
                    study.write(META / f"{author}.json", record)
                    raise ValueError(f"{author}: exhausted the two allowed validation corrections")
                prompt = f"Your JSON failed validation: {message}. Reply with the corrected complete JSON object only."
                print(f"{author}: validator returned correction {attempt + 1}/2", flush=True)
                continue
            record["attempts"].append({"attempt": attempt, **meta, "validation_error": None})
            study.write(SPECS / f"{author}.json", spec)
            record.update(status="VALIDATED", validation_retries=attempt, finished_at=now(),
                          seconds=round(time.monotonic()-started, 3), tool_calls=0,
                          spec_sha256=study.text_hash(SPECS / f"{author}.json"))
            study.write(META / f"{author}.json", record)
            print(f"{author}: validated six cases ({record['seconds']} s)", flush=True)
            return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-preparer-calls", action="store_true", help="Use the operator's Claude Code access")
    parser.add_argument("--workers", type=int, default=3, choices=(1, 2, 3))
    parser.add_argument("--check", action="store_true", help="Verify freeze and display assignments; no model calls")
    args = parser.parse_args(argv)
    try:
        commit = verify_start()
        if args.check:
            print(json.dumps({"status": "READY", "commit": commit,
                              "assignments": {a: build.ASSIGNMENTS[a] for a in AUTHORS}}, indent=2))
            return 0
        study.require(args.allow_preparer_calls, "Pass --allow-preparer-calls to use Claude Code")
        executable = shutil.which("claude.exe") or shutil.which("claude")
        study.require(executable is not None, "Claude Code executable is not on PATH")
        study.require(not os.environ.get("CLAUDE_CODE_SKIP_PROMPT_HISTORY"),
                      "Session persistence must be available for same-author validation corrections")
        study.require(not any(p.exists() for p in (SPECS, META, RAW)),
                      "Preparation outputs already exist. Preserve them; do not silently reroll authors.")
        META.mkdir(parents=True)
        run = {"schema": 1, "started_at": now(), "commit_before_preparation": commit,
               "freeze_v2_sha256": study.text_hash(FREEZE), "runner_sha256": study.text_hash(__file__),
               "claude_version": subprocess.check_output([executable, "--version"], text=True).strip(),
               "workers": args.workers, "validation_retries_per_author": 2,
               "tools_enabled": False, "working_directory": "separate empty system temporary directory per author"}
        study.write(META / "run-start.json", run)
        failures = []
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            tasks = {pool.submit(run_author, author, executable): author for author in AUTHORS}
            for task in as_completed(tasks):
                try:
                    task.result()
                except Exception as error:
                    failures.append({"author": tasks[task], "error": str(error)})
                    print(f"{tasks[task]}: STOPPED — {error}", flush=True)
        study.write(META / "run-finish.json", {"finished_at": now(), "failures": failures,
                                               "validated_authors": len(list(SPECS.glob('*.json')))})
        study.require(not failures, "Preparation incomplete. Preserve all outputs and report the failures; no replacement cohort.")
        # The frozen builder runs A3 only on canonical twins, never on authored text.
        summary = study.build_command(SPECS, "held-out", ROOT / "data/phase4/test")
        study.require(summary["cases"] == 60 and summary["authors"] == 10 and summary["canaries_passed"] == 60,
                      "Built cohort is incomplete or a compatibility canary failed")
        print(json.dumps({"status": "PREPARED", **summary, "diagnostic_model_calls": 0}, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError, subprocess.SubprocessError) as error:
        print(f"Phase 4 preparation stopped: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
