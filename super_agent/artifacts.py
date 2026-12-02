"""Task-level output contracts, validation, and safe artifact publication."""
from __future__ import annotations

import csv
import json
import os
import re
import shutil
import struct
import unicodedata
import zlib
import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

_EXTENSIONS = {
    "png": ".png", "jpg": ".jpg", "jpeg": ".jpeg", "gif": ".gif",
    "webp": ".webp", "svg": ".svg", "pdf": ".pdf", "csv": ".csv",
    "markdown": ".md", "md": ".md", "txt": ".txt", "text": ".txt",
    "json": ".json", "xlsx": ".xlsx", "zip": ".zip",
}
_FILE_PATH_RE = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)*[\w.-]+\.(?:png|jpe?g|gif|webp|svg|pdf|csv|md|txt|json|xlsx|zip)\b",
    re.I,
)
_DIMENSIONS_RE = re.compile(r"(?<!\d)(\d{1,5})\s*[x×]\s*(\d{1,5})(?!\d)")
_OUTPUT_INTENT_RE = re.compile(
    r"\b(?:create|generate|save|write|export|produce|make|deliver|attach|give|return|output|provide|"
    r"olu[sş]tur|uret|kaydet|yaz|hazirla|ver|teslim|cikar|"
    r"oluştur|üret|hazırla|çıkar)\b",
    re.I,
)
_TRANSIENT_CLEANUP_RE = re.compile(
    r"\b(?:then\s+(?:delete|remove)|afterwards?\s+delete|"
    r"sonra.{0,100}\b(?:sil|kaldir)\b|ardindan.{0,60}\bsil\b|temporary\s+folder.*delete)\b",
    re.I,
)
_IGNORED_DIRS = {
    ".git", ".venv", "venv", "node_modules", "__pycache__", "sessions", "runs",
    "build", "dist", ".pytest_cache", ".mypy_cache",
}
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


def _normalize(text: str) -> str:
    text = text.translate(str.maketrans({
        "İ": "i", "I": "ı", "ı": "i", "Ş": "s", "ş": "s",
        "Ğ": "g", "ğ": "g", "Ü": "u", "ü": "u", "Ö": "o", "ö": "o",
        "Ç": "c", "ç": "c",
    })).lower()
    return "".join(
        char for char in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(char)
    )


@dataclass(frozen=True)
class TaskContract:
    extensions: tuple[str, ...]
    requested_paths: tuple[str, ...] = ()
    dimensions: tuple[int, int] | None = None
    allow_empty_text: bool = False

    @classmethod
    def from_request(cls, request: str) -> TaskContract | None:
        normalized = _normalize(request or "")
        if (
            re.search(r"\b(?:temp|temporary|scratch|gecici)\b", normalized)
            and _TRANSIENT_CLEANUP_RE.search(normalized)
        ):
            return None
        ext_words = {
            _EXTENSIONS[word]
            for word in re.findall(r"\b(?:png|jpe?g|gif|webp|svg|pdf|csv|markdown|md|txt|text|json|xlsx|zip)\b", normalized)
            if word in _EXTENSIONS
        }
        if not ext_words or not _OUTPUT_INTENT_RE.search(normalized):
            return None

        paths = []
        for match in _FILE_PATH_RE.finditer(request or ""):
            path = match.group(0).strip(".,;:()[]{}")
            if Path(path).suffix.lower() in ext_words:
                paths.append(path)

        dimensions_match = _DIMENSIONS_RE.search(normalized)
        dimensions = None
        if dimensions_match:
            width, height = (int(value) for value in dimensions_match.groups())
            if 1 <= width <= 10000 and 1 <= height <= 10000:
                dimensions = (width, height)
        return cls(
            tuple(sorted(ext_words)),
            tuple(dict.fromkeys(paths)),
            dimensions,
            allow_empty_text=bool(".txt" in ext_words and re.search(r"\b(?:empty|bos)\b", normalized)),
        )

    def prompt(self, task_root: Path | None = None) -> str:
        formats = ", ".join(self.extensions)
        path = ", ".join(self.requested_paths) or "çalışma alanındaki artifact dizini"
        task_workspace = (
            f" Geçici, yazılabilir görev klasörü: {Path(task_root).resolve()}."
            if task_root else ""
        )
        dimensions = (
            f" Görsel ölçüsü tam olarak {self.dimensions[0]}x{self.dimensions[1]} olmalı."
            if self.dimensions else ""
        )
        return (
            "[NİHAİ ÇIKTI SÖZLEŞMESİ]\n"
            f"Kullanıcının istediği dosyanın kendisini üret ve teslim et ({formats}); "
            f"yalnızca üretim kodu yazmak yeterli değildir. Tercih edilen yol: {path}."
            f"{task_workspace}{dimensions} Üretim için gerekiyorsa yardımcı kodu yalnızca geçici görev klasöründe "
            "tut; çıktıyı çalıştır, doğrula ve dosyanın tam yolunu sonuçta belirt."
        )

    def to_dict(self) -> dict:
        return {
            "extensions": list(self.extensions),
            "requested_paths": list(self.requested_paths),
            "dimensions": list(self.dimensions) if self.dimensions else None,
            "allow_empty_text": self.allow_empty_text,
        }


def snapshot_outputs(root: Path, *, max_files: int = 50_000) -> dict[str, tuple[int, int]]:
    root = Path(root).resolve()
    snapshot: dict[str, tuple[int, int]] = {}
    visited = 0
    for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        dirs[:] = sorted(
            name for name in dirs
            if name not in _IGNORED_DIRS and not (current_path / name).is_symlink()
        )
        for name in files:
            path = current_path / name
            if path.is_symlink():
                continue
            visited += 1
            if visited > max_files:
                raise RuntimeError(f"Artifact snapshot exceeded {max_files} files under {root}")
            try:
                stat = path.stat()
            except OSError:
                continue
            snapshot[path.relative_to(root).as_posix()] = (stat.st_mtime_ns, stat.st_size)
    return snapshot


def _png_dimensions(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if len(data) < 33 or not data.startswith(_PNG_SIGNATURE):
        raise ValueError("PNG signature/header is invalid")
    cursor = len(_PNG_SIGNATURE)
    width = height = 0
    saw_header = saw_end = False
    while cursor + 12 <= len(data):
        length = struct.unpack(">I", data[cursor:cursor + 4])[0]
        end = cursor + 12 + length
        if end > len(data):
            raise ValueError("PNG chunk extends beyond end of file")
        kind = data[cursor + 4:cursor + 8]
        chunk_data = data[cursor + 8:cursor + 8 + length]
        expected_crc = struct.unpack(">I", data[cursor + 8 + length:end])[0]
        actual_crc = zlib.crc32(kind + chunk_data) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise ValueError("PNG chunk checksum is invalid")
        if not saw_header:
            if kind != b"IHDR" or length != 13:
                raise ValueError("PNG is missing a valid IHDR chunk")
            width, height = struct.unpack(">II", chunk_data[:8])
            saw_header = True
        if kind == b"IEND":
            if length != 0 or end != len(data):
                raise ValueError("PNG IEND chunk is invalid")
            saw_end = True
            break
        cursor = end
    if not saw_header or not saw_end or width <= 0 or height <= 0:
        raise ValueError("PNG is incomplete or has invalid dimensions")
    try:
        from PIL import Image
    except ImportError:
        pass
    else:
        with Image.open(path) as image:
            image.verify()
    return width, height


def _validate_file(
    path: Path,
    dimensions: tuple[int, int] | None = None,
    *,
    allow_empty_text: bool = False,
) -> dict:
    suffix = path.suffix.lower()
    size = path.stat().st_size
    if size <= 0 and not (suffix == ".txt" and allow_empty_text):
        raise ValueError("file is empty")
    if size > 128 * 1024 * 1024:
        raise ValueError("file exceeds the 128 MiB validation limit")
    info: dict = {"path": str(path), "extension": suffix, "size": size}
    if suffix == ".png":
        width, height = _png_dimensions(path)
        info["dimensions"] = [width, height]
        if dimensions and (width, height) != dimensions:
            raise ValueError(f"expected {dimensions[0]}x{dimensions[1]}, got {width}x{height}")
    elif suffix in {".jpg", ".jpeg"}:
        with path.open("rb") as stream:
            if stream.read(3) != b"\xff\xd8\xff":
                raise ValueError("JPEG signature is invalid")
    elif suffix == ".gif":
        with path.open("rb") as stream:
            if stream.read(6) not in {b"GIF87a", b"GIF89a"}:
                raise ValueError("GIF signature is invalid")
    elif suffix == ".webp":
        with path.open("rb") as stream:
            header = stream.read(12)
            if len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WEBP":
                raise ValueError("WebP signature is invalid")
    elif suffix == ".pdf":
        with path.open("rb") as stream:
            if not stream.read(5).startswith(b"%PDF-"):
                raise ValueError("PDF header is invalid")
    elif suffix == ".svg":
        if b"<!DOCTYPE" in path.read_bytes()[:4096].upper():
            raise ValueError("SVG document types are not accepted")
        root = ElementTree.parse(path).getroot()
        if root.tag.rsplit("}", 1)[-1].lower() != "svg":
            raise ValueError("SVG root element is missing")
    elif suffix == ".json":
        json.loads(path.read_text(encoding="utf-8"))
    elif suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            if not next(csv.reader(stream), None):
                raise ValueError("CSV has no header/row")
    elif suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            if len(archive.infolist()) > 10_000 or sum(item.file_size for item in archive.infolist()) > 128 * 1024 * 1024:
                raise ValueError("ZIP exceeds validation limits")
            if archive.testzip() is not None:
                raise ValueError("ZIP contains a corrupt member")
    elif suffix in {".md", ".txt"}:
        if not path.read_text(encoding="utf-8").strip() and not (suffix == ".txt" and allow_empty_text):
            raise ValueError("text file is empty")
    return info


def validate_outputs(
    contract: TaskContract,
    root: Path,
    before: dict[str, tuple[int, int]],
    *,
    task_root: Path | None = None,
) -> dict:
    root = Path(root).resolve()
    task_root = Path(task_root).resolve() if task_root else None
    explicit = []
    for raw in contract.requested_paths:
        candidate = Path(raw).expanduser()
        candidate = candidate if candidate.is_absolute() else root / candidate
        resolved = candidate.resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            return {"basarili": False, "artifacts": [], "hatalar": [f"İstenen çıktı workspace dışında: {raw}"]}
        if resolved.is_file() and not resolved.is_symlink():
            stat = resolved.stat()
            rel = resolved.relative_to(root).as_posix()
            if before.get(rel) != (stat.st_mtime_ns, stat.st_size):
                explicit.append(resolved)

    candidates: list[Path] = []
    if explicit:
        candidates = [p for p in explicit if p.is_file() and not p.is_symlink()]
    else:
        for current, dirs, files in os.walk(root, topdown=True, followlinks=False):
            current_path = Path(current)
            dirs[:] = sorted(
                name for name in dirs
                if name not in _IGNORED_DIRS and not (current_path / name).is_symlink()
            )
            for name in files:
                path = current_path / name
                if path.is_symlink() or path.suffix.lower() not in contract.extensions:
                    continue
                try:
                    path.resolve().relative_to(root)
                    stat = path.stat()
                except (OSError, ValueError):
                    continue
                rel = path.relative_to(root).as_posix()
                changed = before.get(rel) != (stat.st_mtime_ns, stat.st_size)
                in_task_root = bool(task_root and path.resolve().is_relative_to(task_root))
                if changed or in_task_root:
                    candidates.append(path)
    candidates.sort(
        key=lambda p: (
            0 if task_root and p.resolve().is_relative_to(task_root) else 1,
            -p.stat().st_mtime_ns,
            str(p),
        )
    )

    artifacts = []
    errors = []
    used: set[Path] = set()
    for extension in contract.extensions:
        path = next((p for p in candidates if p.suffix.lower() == extension and p not in used), None)
        if path is None:
            errors.append(f"İstenen {extension} çıktısı üretilmedi veya güncellenmedi.")
            continue
        used.add(path)
        try:
            artifacts.append(_validate_file(
                path,
                contract.dimensions if extension == ".png" else None,
                allow_empty_text=contract.allow_empty_text,
            ))
        except (OSError, ValueError, json.JSONDecodeError, ElementTree.ParseError, zipfile.BadZipFile, csv.Error) as exc:
            errors.append(f"{path}: {exc}")
    return {"basarili": not errors, "artifacts": artifacts, "hatalar": errors}


def publish_outputs(
    validation: dict,
    contract: TaskContract,
    workspace: Path,
    run_id: str,
) -> dict:
    if not validation.get("basarili"):
        return validation
    root = Path(workspace).resolve()
    published = []
    explicit = list(contract.requested_paths)
    for index, artifact in enumerate(validation["artifacts"]):
        source = Path(artifact["path"]).resolve()
        explicit_path = next(
            (value for value in explicit if Path(value).suffix.lower() == source.suffix.lower()),
            None,
        )
        if explicit_path:
            target = Path(explicit_path).expanduser()
            target = target if target.is_absolute() else root / target
            target = target.resolve()
        else:
            target = root / "artifacts" / source.name
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.parent.is_symlink() or target.parent.resolve().parent != root:
                return {"basarili": False, "artifacts": published, "hatalar": ["Artifact dizini workspace dışına yönleniyor."]}
            if target.exists() and target != source:
                target = target.with_name(f"{target.stem}-{run_id[:8]}{target.suffix}")
        try:
            target.relative_to(root)
        except ValueError:
            return {"basarili": False, "artifacts": published, "hatalar": [f"Çıktı workspace dışında: {target}"]}
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            target.parent.resolve().relative_to(root)
        except ValueError:
            return {"basarili": False, "artifacts": published, "hatalar": [f"Çıktı klasörü workspace dışında: {target.parent}"]}
        if target.parent.is_symlink():
            return {"basarili": False, "artifacts": published, "hatalar": [f"Çıktı klasörü symlink olamaz: {target.parent}"]}
        if target != source:
            if target.exists() or target.is_symlink():
                return {"basarili": False, "artifacts": published, "hatalar": [f"Mevcut dosyanın üzerine yazılmadı: {target}"]}
            temporary = target.with_name(f".{target.name}.{run_id[:8]}.tmp")
            shutil.copy2(source, temporary)
            os.replace(temporary, target)
        try:
            published.append(_validate_file(
                target,
                contract.dimensions if target.suffix.lower() == ".png" else None,
                allow_empty_text=contract.allow_empty_text,
            ))
        except (OSError, ValueError, json.JSONDecodeError, ElementTree.ParseError, zipfile.BadZipFile, csv.Error) as exc:
            return {"basarili": False, "artifacts": published, "hatalar": [f"Teslim kopyası doğrulanamadı: {exc}"]}
    return {"basarili": True, "artifacts": published, "hatalar": []}
