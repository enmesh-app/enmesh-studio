"""Local preflight on verified revision meshes. Sampling cannot prove a physical fit."""

from __future__ import annotations

import hashlib
import math
import re

from .cad_worker.solidcraft import _parse_stl_triangles


def _length(value, low=0, high=5000):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"Use a distance between {low} and {high} mm.")
    return value


def _label(value):
    if not isinstance(value, str) or not value.isprintable() or not 1 <= len(value.strip()) <= 120:
        raise ValueError("Enter a name of 1 to 120 characters.")
    return value.strip()


def _vector(value, low):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("Enter three coordinates.")
    return [_length(v, low) for v in value]


def _wall(triangles, low, high):
    """Pair boundary crossings along three sets of rays through the interior."""
    minimum = math.inf
    uncertain = False
    for axis in range(3):
        i, j = (axis+1) % 3, (axis+2) % 3
        # Stagger rays to avoid shared edges on triangulated rectangular faces.
        xs = [low[i]+(high[i]-low[i])*(n+.423)/9 for n in range(9)]
        ys = [low[j]+(high[j]-low[j])*(n+.617)/9 for n in range(9)]
        hits = {}
        for a, b, c in triangles:
            u, v = b[i]-a[i], b[j]-a[j]
            w, t = c[i]-a[i], c[j]-a[j]
            det = u*t-v*w
            if abs(det) < 1e-10:
                continue
            left, right = min(a[i], b[i], c[i]), max(a[i], b[i], c[i])
            bottom, top = min(a[j], b[j], c[j]), max(a[j], b[j], c[j])
            for x in xs:
                if not left <= x <= right:
                    continue
                for y in ys:
                    if not bottom <= y <= top:
                        continue
                    p = ((x-a[i])*t-(y-a[j])*w)/det
                    q = ((y-a[j])*u-(x-a[i])*v)/det
                    if p >= 0 and q >= 0 and p+q <= 1:
                        z = a[axis]+p*(b[axis]-a[axis])+q*(c[axis]-a[axis])
                        hits.setdefault((x,y), set()).add(round(z, 6))
        for row in hits.values():
            if len(row) % 2:
                uncertain = True
                continue
            depths = sorted(row)
            for start, end in zip(depths[::2], depths[1::2]):
                minimum = min(minimum, end-start)
    return (round(minimum, 4) if math.isfinite(minimum) else None), uncertain


def inspect_part(projects, spec, limits):
    if not isinstance(spec, dict) or set(spec) != {"project", "revision", "position"}:
        raise ValueError("Choose a saved revision and a position.")
    pid, rid = spec["project"], spec["revision"]
    revision, _ = projects.revision(pid, rid)
    projects.model_bytes(pid, rid)
    m = revision["measurements"]
    low, high = m.get("bbox_min_mm"), m.get("bbox_max_mm")
    if not low or not high or m.get("solid_count") != 1 or m.get("closed") is not True:
        raise ValueError("Rebuild this part to measure one closed solid.")
    position = _vector(spec["position"], -5000)
    issues = []
    if any(b-a > size for a,b,size in zip(low, high, limits["bed"])):
        issues.append("The part exceeds the build volume in this orientation.")
    mesh = projects.mesh_bytes(pid, rid)
    minimum = None
    if mesh and len(mesh) <= 5_000_000:
        try:
            triangles = _parse_stl_triangles(mesh, max_facets=40000)
        except RuntimeError:
            triangles = []
        minimum, uncertain = _wall(triangles, low, high)
        if uncertain:
            issues.append("Some wall samples were ambiguous.")
    if minimum is None:
        issues.append("No reliable wall sample. Measure the walls manually.")
    elif minimum < 2*limits["nozzle"]:
        issues.append("A sample spans less than two nozzle widths. Inspect the toolpath.")
    return {**spec, "position": position, "sha256": revision["source_sha256"],
            "name": revision.get("manual", {}).get("name") or revision.get("original_name") or "Part "+rid[:8],
            "variant": revision.get("manual", {}).get("variant"), "wall": minimum, "issues": issues,
            "min": [a+d for a,d in zip(low, position)], "max": [b+d for b,d in zip(high, position)]}


def inspect_pair(a, b, target):
    # Positive separation on any axis rules out contact. Overlapping bounds
    # cannot distinguish a collision from a cavity or a nested fit.
    gaps = [round(max(b["min"][i]-a["max"][i], a["min"][i]-b["max"][i]), 6) for i in range(3)]
    clearance = round(math.hypot(*(max(0, gap) for gap in gaps)), 6)
    finding = ("Possible interference. Inspect the mating faces." if max(gaps) < 0 else
               "The bounds leave less than the requested clearance." if clearance < target else
               "Bounds touch. Inspect the contact." if not clearance else "Bounds are separate.")
    return {"gaps": gaps, "clearance": clearance, "finding": finding}


def preflight(projects, request):
    parts = request.get("parts")
    if not isinstance(parts, list) or not 1 <= len(parts) <= 2:
        raise ValueError("Select one part or a pair of parts.")
    limits = dict(material=_label(request.get("material")), printer=_label(request.get("printer")),
                  nozzle=_length(request.get("nozzle"), 0.05, 5), bed=_vector(request.get("bed"), 1),
                  clearance=_length(request.get("clearance"), 0, 100))
    result = [inspect_part(projects, part, limits) for part in parts]
    pair = inspect_pair(*result, limits["clearance"]) if len(result) == 2 else None
    return {"limits": limits, "parts": result, "pair": pair}


def reviewed_slice(store, projects, request):
    job_id = request.get("job")
    decision = request.get("decision")
    if not isinstance(job_id, str) or not re.fullmatch("[0-9a-f]{32}", job_id) or decision not in ("reviewed", "revise"):
        raise ValueError("Choose a slice and record your review.")
    job = store.get(job_id)
    source = job.get("source_revision")
    if job.get("status") != "ready" or not source:
        raise ValueError("Select a ready slice of a saved revision.")
    pid, rid = source["project_id"], source["revision_id"]
    rev, _ = projects.revision(pid, rid)
    projects.model_bytes(pid, rid)
    report = job["review"]
    artifact = report["artifact"]
    path = store.job_path(job_id) / "output.gcode"
    if (rev["source_sha256"] != job.get("source_sha256") or path.is_symlink()
            or path.stat().st_size != artifact["size"] or hashlib.sha256(path.read_bytes()).hexdigest() != artifact["sha256"]):
        raise ValueError("The slice differs from its review. Prepare it again.")
    return {"format": "enmesh.studio.review.v1", "project": pid, "revision": rid,
            "name": rev.get("manual", {}).get("name") or rev.get("original_name") or "Part "+rid[:8],
            "variant": rev.get("manual", {}).get("variant"), "sha256": rev["source_sha256"],
            "job": job_id, "gcode": artifact["sha256"], "profile": job["profile_name"],
            "decision": decision, "findings": len(report["review"].get("findings", []))}
