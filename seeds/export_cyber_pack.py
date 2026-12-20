# ruff: noqa: E501
"""Write the CyberSecurity agents as a catalog pack for the platform's Agent catalog.

    python seeds/export_cyber_pack.py ~/agentic-platform/backend/app/catalog/packs/cyber

The agents, prompts and tools come from seeds/cyber.py (tools generated from
services/cyber_api.py); the skills are skills/cyber-*.md, copied byte for byte.
Change those, then run this again: the pack is never edited by hand.

Tool addresses are written as paths. The platform joins them to the API address
given when an agent is added, so the same pack reads the demo estate here and a
client's own security API (or an integration layer) built to the same paths.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "seeds"))
sys.path.insert(0, str(ROOT / "services"))
sys.path.insert(0, str(ROOT))

import cyber  # noqa: E402 — after the path is set


def main(out: Path) -> None:
    base = cyber.CYBER_API
    tools = []
    for t in cyber.TOOLS:
        url = t["url_template"]
        if not url.startswith(base):
            raise SystemExit(f"{t['name']}: {url} is not under {base}")
        tools.append({
            "name": t["name"], "description": t["description"], "method": t["method"], "path": url[len(base):],
            "param_locations": t["param_locations"], "input_schema": t["input_schema"],
            **({"impact": cyber.impact(t["name"])} if cyber.impact(t["name"]) else {}),
        })
    family_of = {k: fam for fam, keys in cyber.FAMILIES.items() for k in keys}
    agents, skills = [], set()
    for key, name, tier, slugs, tool_names, prompt in cyber.AGENTS:
        if key not in cyber.LISTING or key not in family_of:
            raise SystemExit(f"Agent '{key}' has no listing or family.")
        missing = [x for x in tool_names if x not in cyber.TOOL_NAMES]
        if missing:
            raise SystemExit(f"{name}: unknown tools {missing}")
        for slug in slugs:
            path = ROOT / "skills" / f"{slug}.md"
            if not path.is_file():
                raise SystemExit(f"{name}: no skill file {path}")
        summary, about = cyber.LISTING[key]
        agents.append({"key": key, "name": name, "tier": tier, "family": family_of[key], "skills": list(slugs), "tools": list(tool_names),
                       "prompt": prompt, "summary": summary, "about": about,
                       **({"advocate": cyber.ADVOCATE[key]} if cyber.ADVOCATE.get(key) else {})})
        skills.update(slugs)

    by_key = {a["key"]: a for a in agents}
    methods = {t["name"]: t["method"] for t in tools}
    for key, adv in cyber.ADVOCATE.items():
        other = by_key.get(adv["agent"])
        if other is None:
            raise SystemExit(f"{key}: advocate agent '{adv['agent']}' is not in the pack")
        if not set(other["tools"]) <= set(by_key[key]["tools"]) or any(methods[n] != "GET" for n in other["tools"]):
            raise SystemExit(f"{adv['agent']}: tools must be {key}'s own reads")
        for tool, g in adv["gated_tools"].items():
            if tool not in by_key[key]["tools"] or methods[tool] != "POST":
                raise SystemExit(f"{key}: gated tool {tool} must be one of its writes")
            for rung in g["ladder"]:
                if rung != "NO_ACTION" and rung not in by_key[key]["tools"]:
                    raise SystemExit(f"{tool}: ladder rung {rung} is not one of {key}'s tools")

    (out / "skills").mkdir(parents=True, exist_ok=True)
    for old in (out / "skills").glob("*.md"):
        if old.stem not in skills:
            old.unlink()
    for slug in sorted(skills):
        shutil.copyfile(ROOT / "skills" / f"{slug}.md", out / "skills" / f"{slug}.md")
    pack = {
        "id": "cyber", "title": "CyberSecurity", "api_path": "/cyber",
        "industries": ["bank", "nbfc", "fintech", "insurance", "utility", "telecom", "other"],
        "families": list(cyber.FAMILIES),
        "source": "indicus-ai-mcp-tools: seeds/export_cyber_pack.py — do not edit by hand",
        "tools": tools, "agents": agents,
    }
    (out / "pack.json").write_text(json.dumps(pack, indent=1, ensure_ascii=False) + "\n")
    print(f"{len(agents)} agents, {len(skills)} skills, {len(tools)} tools → {out}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(Path(sys.argv[1]).expanduser().resolve())
