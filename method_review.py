"""Local operator ledger. Only the user may run approve at a terminal."""
from PIL import Image
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path.home() / ".atlas-method-review"


def require(condition):
    if not condition:
        raise ValueError("Atlas method review missing, inconsistent or unapproved")


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def write(path, data):
    with path.open("x", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def folder(case):
    require(isinstance(case, str) and re.fullmatch("[a-zA-Z0-9_-]{1,64}", case))
    return ROOT / case


def fields(data, names):
    for key in names.split():
        require(isinstance(data.get(key), str) and data[key].strip())


def evidence(directory):
    pilot = read(directory / "pilot.json")
    review = read(directory / "review.json")
    require(pilot["artifact"] == digest(pilot["output"]))
    require(review["pilot"] == digest(directory / "pilot.json"))
    fields(review, "reviewer region edges spill detail requirement_findings")
    require(review["zoom"] >= 2 and review["decision"] == "pass"
            and review["open_defects"] == [])
    x, y, w, h = review["crop"]
    require(all(type(n) is int and n >= 0 for n in review["crop"]) and w*h > 0)
    plan = read(directory / "plan.json")
    require(digest(plan["original"]) == plan["original_sha256"])
    for source in (plan["original"], pilot["output"]):
        with Image.open(source) as im:
            require(x+w <= im.width and y+h <= im.height)
    for key in ("original_zoom", "pilot_zoom"):
        with Image.open(review[key]) as im:
            require(im.format == "PNG" and im.size == (w*review["zoom"], h*review["zoom"]))
            im.load()
        require(digest(review[key]) == review[key+"_sha256"])
    require(review["original_zoom_sha256"] != review["pilot_zoom_sha256"])
    require(pilot["plan"] == digest(directory / "plan.json"))
    return {"pilot": review["pilot"], "review": digest(directory / "review.json"),
            "expansion": digest(directory / "expand.json"), "actor": "user"}


def approve(case):
    directory = folder(case)
    require(sys.stdin.isatty())
    record = evidence(directory)
    for name in ("plan", "pilot", "review", "expand"):
        print(read(directory / (name+".json")))
    phrase = "APPROVE " + record["pilot"]
    require(input("User only. Type "+phrase+" to authorize expansion: ") == phrase)
    require(record == evidence(directory))
    write(directory / "approval.json", record)


def gate(case, stage, method, source, inputs, protection, tools, output):
    directory = folder(case)
    require(stage in ("pilot", "expand"))
    plan = read(directory / "plan.json")
    fields(plan, "request_ref request_text requirements unit original")
    require(plan["method"] == method and plan["protection"] == protection)
    require(plan["original_sha256"] == digest(plan["original"]) == digest(source))
    require(set(plan["forbidden"]) >= {"generate","enhance","composite"})
    require(not (set(plan["forbidden"]) & ({method} | tools)))
    require(tools <= set(plan["allowed_tools"]))
    spec = plan if stage == "pilot" else read(directory / "expand.json")
    fields(spec, "unit output")
    require(Path(spec["output"]).resolve() == Path(output).resolve())
    require(spec["inputs"] == {k:digest(v) for k,v in inputs.items()})
    if stage == "expand":
        require(spec["unit"] != plan["unit"])
        require(read(directory / "approval.json") == evidence(directory))
    receipt = directory / (stage+".json" if stage == "pilot" else "expanded.json")
    require(not receipt.exists())
    scope = directory / ("expand.json" if stage == "expand" else "plan.json")
    baseline = digest(directory / "plan.json"), digest(scope)
    def finish():
        require(baseline == (digest(directory / "plan.json"), digest(scope)))
        require(spec["inputs"] == {k:digest(v) for k,v in inputs.items()})
        require(plan["original_sha256"] == digest(source))
        if stage == "expand":
            require(read(directory / "approval.json") == evidence(directory))
        write(receipt, dict(plan=baseline[0], scope=baseline[1], output=str(Path(output).resolve()),
                            artifact=digest(output), status="awaiting_visual_review"))
    return finish


if __name__ == "__main__":
    approve(sys.argv[1])
