"""Portable agent instructions for Atlas. No local account data is exported."""
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED

RULES = """# Atlas AI Hub agent instructions

## Atlas discovery

Locate AI Atlas Hub using AI_ATLAS_HUB_ROOT or the project index entry
ai-hub-atlas. Run python <hub-root>/discovery.py --json for current paths
and capabilities. The optional local server exposes GET /api/discovery.
Verify the returned root before using an API. If unavailable, report it.

## Model preference
Use GPT-6 Luna Low for general coding and routine tasks when supported.
Use GPT-6 Astra Low for drawing and visual quality review when supported.
Keep the host conversation model unchanged. For drawing only, invoke
python drawing_runner.py --workspace <task-directory> --prompt-file <drawing-task.txt>
from the Atlas installation. It starts a separate Codex exec session with the
drawing profile. Do not send general coding or planning tasks to that runner.
If unavailable, report the limitation. Do not silently upgrade models.

## Work review
Read the user's actual request before work. Record its source, requirements,
forbidden methods, protected originals, work unit and intended output.
Inspect the source and verify the chosen method against the request.
For drawing, review enlarged original and pilot side by side for specific
edge, spill, detail and protected line defects. Record findings and evidence.
Require explicit user approval of that pilot and expansion scope before
expanding. Recheck the actual output against the request afterward.
Stroke counts and PSD reopening alone cannot establish visual quality.
Preserve originals and unrelated work. Do not resume paused work without
user authorization. Report unverified paths and approval limitations.

## Game design employment portfolios
For game design portfolios, prioritize readable professional design documentation.
Use an editable Google Docs document or DOCX as the source and export PDF from it.
Follow the hiring team's supplied format. Research real designer documents when
no format is supplied. Include rules, conditions, units, worked examples,
exceptions, source versions, and verified versus proposed status. Avoid
decorative layouts and unsupported claims. Inspect rendered pages for clipping
and verify calculations. Use slides when requested. Read the bundled
skills/game-design-portfolio/SKILL.md for the full workflow when available.

## BBS release queue

Read BBS.md for the local API and release queue. Inspect the current job and
its exact head/base SHAs before changing its state. Never approve a merge on
behalf of the user without explicit approval of the displayed full head SHA.
Pause, delay and resume through the documented API. A merged PR does not prove
deployment. Verify the deployment record and the actual service separately.

## Installation
Place AGENTS.md in the project root for Codex-compatible agents.
For Claude-compatible agents, place CLAUDE.md in the project root.
For Gemini-compatible agents, place GEMINI.md in the project root.
For ChatGPT, upload this file to the relevant project and add an instruction
to read it before work. Account memory and model selection depend on the
host product. Verify the host actually loaded these instructions.
"""

def pack():
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "CHATGPT.md"):
            z.writestr(name, RULES.encode("utf8"))
        from pathlib import Path
        root = Path(__file__).resolve().parent
        for name in ("BBS.md", "bbs-openapi.json"):
            z.write(root / name, name)
        skill = Path(__file__).resolve().parent / "skills/game-design-portfolio/SKILL.md"
        z.writestr("skills/game-design-portfolio/SKILL.md", skill.read_bytes())
        z.writestr("README.md", "# Atlas agent pack\n\n" + RULES)
    return buf.getvalue()
def hub_pack():
    """Source distribution containing only explicitly listed application files."""
    from pathlib import Path
    root = Path(__file__).resolve().parent
    buf = BytesIO()
    names = ("discovery.py", "atlas-manifest.json", "server.py", "coordination.py", "art_permission.py", "psd_contract.py",
             "psd_reader.py", "method_review.py", "paint_export.py", "stroke_psd.py", "drawing_runner.py",
             "index.html", "paint.html", "paint.js", "agent_pack.py",
             "launch_ai_hub_atlas.bat", "bbs_release.py", "bbs_api.py", "bbs.html",
             "BBS.md", "bbs-openapi.json", "browser_dual_runner.py", "browser_dual_trace.py")
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for name in names:
            z.write(root / name, name)
        for name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "CHATGPT.md"):
            z.writestr(name, RULES.encode("utf8"))
        z.write(root / "skills/game-design-portfolio/SKILL.md", "skills/game-design-portfolio/SKILL.md")
        z.writestr("README.md", "Install Python and dependencies listed in requirements.txt. Run launch_ai_hub_atlas.bat.\n\n" + RULES)
        z.writestr("requirements.txt", "Pillow\npsd-tools\n")
    return buf.getvalue()
