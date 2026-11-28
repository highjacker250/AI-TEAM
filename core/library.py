from flask import Blueprint, request, jsonify
from pathlib import Path, PurePosixPath
from zipfile import ZipFile, BadZipFile
from werkzeug.utils import secure_filename
import uuid

library = Blueprint("library", __name__)

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "uploads"
STORE.mkdir(exist_ok=True)

ALLOWED = {
    ".pdf",".zip",".py",".txt",".md",".json",".html",".css",".js",
    ".xml",".yaml",".yml",".toml",".csv",".png",".jpg",".jpeg",
    ".webp",".docx",".sh"
}
MAX_FILE = 50 * 1024 * 1024
MAX_ZIP_FILES = 1000
MAX_EXTRACTED = 200 * 1024 * 1024

def project_dir(project):
    name = secure_filename(project) or "default"
    path = STORE / name
    path.mkdir(parents=True, exist_ok=True)
    return path

def safe_relative(filename):
    p = PurePosixPath(str(filename).replace("\\", "/"))
    if p.is_absolute() or any(x in ("..", "") for x in p.parts):
        return None
    parts = [secure_filename(x) for x in p.parts]
    if not parts or any(not x for x in parts):
        return None
    return Path(*parts)

def safe_extract_zip(zip_path, dest):
    dest = dest.resolve()
    extracted, total = [], 0

    with ZipFile(zip_path) as z:
        entries = [i for i in z.infolist() if not i.is_dir()]
        if len(entries) > MAX_ZIP_FILES:
            raise ValueError("ZIP contains too many files")

        for item in entries:
            rel = safe_relative(item.filename)
            if rel is None:
                continue

            total += item.file_size
            if total > MAX_EXTRACTED:
                raise ValueError("ZIP extraction limit exceeded")

            target = (dest / rel).resolve()
            if dest not in target.parents:
                continue

            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(item) as src, target.open("wb") as out:
                while True:
                    chunk = src.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)

            extracted.append(str(rel))
    return extracted

@library.get("/api/library")
def list_files():
    folder = project_dir(request.args.get("project", "MyProject"))
    items = []
    for p in folder.rglob("*"):
        if p.is_file():
            items.append({"name":str(p.relative_to(folder)),
                         "size":p.stat().st_size})
    return jsonify(items)

@library.post("/api/upload")
def upload():
    project = request.form.get("project", "MyProject")
    folder = project_dir(project)
    files = request.files.getlist("files")
    results = []

    for f in files:
        original = f.filename or "upload.bin"
        rel = safe_relative(original)
        if rel is None:
            results.append({"name":original,"error":"Invalid path"})
            continue

        if rel.suffix.lower() not in ALLOWED:
            results.append({"name":rel.name,"error":"File type not allowed"})
            continue

        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)

        # Avoid overwriting existing references
        if target.exists():
            target = target.with_name(
                target.stem + "_" + uuid.uuid4().hex[:6] + target.suffix
            )

        f.save(target)
        if target.stat().st_size > MAX_FILE:
            target.unlink(missing_ok=True)
            results.append({"name":rel.name,"error":"File exceeds 50 MB"})
            continue

        entry = {"name":rel.as_posix(),"status":"saved"}
        if target.suffix.lower() == ".zip":
            try:
                extracted_dir = target.parent / (target.stem + "_extracted")
                extracted_dir.mkdir(exist_ok=True)
                entry["extracted"] = safe_extract_zip(target, extracted_dir)
                entry["status"] = "saved and extracted"
            except (BadZipFile, ValueError, OSError) as e:
                entry["status"] = "saved; extraction failed: " + str(e)
        results.append(entry)

    return jsonify(ok=True, results=results)

@library.delete("/api/library/<path:filename>")
def delete_file(filename):
    folder = project_dir(request.args.get("project", "MyProject")).resolve()
    rel = safe_relative(filename)
    if rel is None:
        return jsonify(error="Invalid path"), 400

    target = (folder / rel).resolve()
    if folder not in target.parents or not target.is_file():
        return jsonify(error="File not found"), 404

    target.unlink()
    return jsonify(ok=True)
