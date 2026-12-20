"""Locally re-layout saved style-first run collages with the new editorial grid. No network."""
from pathlib import Path
import json
import server
from collage_layout import compose_editorial

ROOT = Path(__file__).resolve().parent
updated = 0
for run_path in sorted((ROOT / "runs").glob("*/run.json")):
    run = json.loads(run_path.read_text(encoding="utf-8"))
    if not run.get("styleAnalysis"):
        continue  # only the new style-first runs; historical runs remain as history
    refs = [server.BY_ID[i["id"]] for i in run["items"]]
    outdir = ROOT / "outputs" / run["runId"]
    outdir.mkdir(exist_ok=True)
    paths = [server.collage_subject_path(i, outdir) for i in refs]
    png, geometry = compose_editorial(refs, paths,
                                      server.get_settings().visualization_width,
                                      server.get_settings().visualization_height)
    (outdir / "collage.png").write_bytes(png)
    run["collageLayout"] = "editorial-style-first-v1"
    run["collageGeometry"] = geometry
    run["collageError"] = None
    run_path.write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    updated += 1
print(json.dumps({"updatedStyleFirstCollages": updated}, ensure_ascii=False))
