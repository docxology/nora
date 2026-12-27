#!/usr/bin/env python3
import json
import math
import os
import sys
import tempfile
from pathlib import Path


def trusted_roots():
    roots = []
    for var in ("NORA_LOCAL_LEARN_DIR", "NORA_STATE_DIR", "NORA_TRUSTED_ROOTS"):
        value = os.environ.get(var) or ""
        parts = value.split(os.pathsep) if var == "NORA_TRUSTED_ROOTS" else value.split(",")
        roots.extend(part.strip() for part in parts if part.strip())
    roots.append(os.path.join(tempfile.gettempdir(), "nora"))
    roots.append("/root/.picoclaw/workspace")
    return roots


def validate_destination(path):
    raw = str(path or "")
    if not raw or "\x00" in raw:
        raise ValueError("save_path is required")
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    if ".." in candidate.parts:
        raise ValueError("save_path must not contain '..'")
    if candidate.is_symlink():
        raise ValueError("save_path must not be a symlink")
    resolved = candidate.resolve(strict=False)
    legacy = {os.path.realpath("/tmp/local_learn_model.json")}
    if str(resolved) not in legacy:
        real_roots = [Path(root).resolve(strict=False) for root in trusted_roots()]
        if not any(resolved == root or root in resolved.parents for root in real_roots):
            raise ValueError("save_path is outside the allowed directory")
    if resolved.exists() and (resolved.is_symlink() or not resolved.is_file()):
        raise ValueError("save_path must be a regular file")
    parent = resolved.parent
    parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if parent.is_symlink() or not parent.is_dir():
        raise ValueError("save_path parent must be a real directory")
    return resolved


def centroid(vectors):
    n = len(vectors)
    if n == 0:
        return []
    width = len(vectors[0])
    return [sum(vec[i] for vec in vectors) / n for i in range(width)]


def main():
    try:
        text = sys.stdin.read()
        params = json.loads(text) if text.strip() else {}
        if not isinstance(params, dict):
            raise ValueError("parameters must be a JSON object")

        samples = params.get("samples") or []
        labels = params.get("labels") or []
        default_path = os.path.join(tempfile.gettempdir(), "nora", "local_learn_model.json")
        save_path_raw = params.get("save_path") or default_path
        save_path = validate_destination(save_path_raw)

        if len(samples) != len(labels) or not samples:
            raise ValueError("samples and labels must be non-empty lists of equal length")

        grouped = {}
        for sample, label in zip(samples, labels):
            try:
                vector = [float(x) for x in sample]
            except Exception:
                raise ValueError("sample contains non-numeric values")
            if not vector or any(not math.isfinite(x) for x in vector):
                raise ValueError("sample contains invalid numeric values")
            grouped.setdefault(str(label), []).append(vector)

        dims = {len(vec) for vecs in grouped.values() for vec in vecs}
        if len(dims) != 1:
            raise ValueError("all samples must have the same dimension")

        model = {
            "type": "nearest_centroid",
            "dimension": next(iter(dims)),
            "labels": sorted(grouped),
            "centroids": {label: centroid(vecs) for label, vecs in grouped.items()},
            "counts": {label: len(vecs) for label, vecs in grouped.items()},
        }

        fd, temporary = tempfile.mkstemp(
            prefix=f".{save_path.name}.", suffix=".tmp", dir=str(save_path.parent)
        )
        try:
            os.chmod(temporary, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(model, handle)
                handle.flush()
                os.fsync(handle.fileno())
            if save_path.is_symlink():
                raise ValueError("save_path must not be a symlink")
            os.replace(temporary, save_path)
            temporary = None
        finally:
            if temporary and os.path.exists(temporary):
                os.unlink(temporary)

        print(json.dumps({
            "status": "success",
            "model_path": str(save_path_raw),
            "model_type": model["type"],
            "labels": model["labels"],
            "dimension": model["dimension"],
            "sample_count": len(samples),
        }))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "error", "message": str(exc)}))
        return 1


if __name__ == "__main__":
    sys.exit(main())
