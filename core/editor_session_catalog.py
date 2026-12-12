"""Saved editor job discovery shared by the native editor and WebUI."""

import os
import json
import time
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .editor_paths import editor_session_context_label, related_edit_session_paths
from .editor_batch_progress import read_editor_batches


# Keep one complete scan. A fixed-size LRU misses every page on sequential
# refreshes once a library grows just beyond its capacity.
_last_scan = {}


@lru_cache(maxsize=128)
def _read_editor_session_summary(path: Path, modified_ns: int, size: int) -> Dict[str, Any]:
    """Small cache for the recent list and individual history lookups."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("invalid session")
    summary = {
        key: data.get(key)
        for key in (
            "source_display_path", "translated_image_path", "source_image_path", "overwrite_target_path",
            "editor_session_group", "editor_character_profile_name",
            "editor_source_folder_name",
        )
    }
    summary["region_count"] = len(data.get("regions") or [])
    return summary


def scan_session_files(repo_root):
    files = {}
    for folder in ("editor_sessions", "editor_imports"):
        root = repo_root / folder
        if not root.is_dir() or getattr(root.lstat(), "st_file_attributes", 0) & 0x400 or root.is_symlink():
            continue
        pending = [root]
        while pending:
            directory = pending.pop()
            try:
                with os.scandir(directory) as entries:
                    for entry in entries:
                        if entry.is_dir(follow_symlinks=False):
                            if entry.name.startswith("ai_sfx_") or entry.name == "batch_download_zips":
                                continue
                            if not getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0) & 0x400:
                                pending.append(Path(entry.path))
                        elif entry.name.lower().endswith("edit_session.json") and entry.is_file(follow_symlinks=False):
                            path = Path(entry.path)
                            files[str(path).casefold()] = (path, entry.stat())
            except (FileNotFoundError, PermissionError):
                continue
    return files


def discover_existing_editor_sessions(
    repo_root: Optional[Path] = None,
    *, include_members: bool = False, recent_files: Optional[int] = None,
    include_active: bool = False, files=None,
) -> tuple[List[Tuple[str, str]], int] | tuple[List[Tuple[str, str]], int, List[Dict[str, Any]]]:
    repo_root = (repo_root or Path(__file__).resolve().parents[1]).resolve()
    if files is None:
        files = scan_session_files(repo_root)
    session_paths = {key: value[0] for key, value in files.items()}

    batches = sorted(read_editor_batches(repo_root), key=lambda batch: -batch["modified"])
    managed = {
        str(path).casefold()
        for batch in batches
        for path in (batch["expected"] if batch["active"] else batch["paths"])
    }
    sessions: Dict[str, tuple[Path, Dict[str, Any], float, str]] = {}
    invalid_count = 0
    known_members = (
        {_group_member_key(path) for path in session_paths.values()}
        if recent_files is not None else set()
    )
    paths = [path for key, path in session_paths.items() if key not in managed]
    if recent_files is not None:
        paths = sorted(paths, key=lambda p: files[str(p).casefold()][1].st_mtime_ns, reverse=True)[:recent_files]
    global _last_scan
    previous = _last_scan
    summaries = {}
    for path in paths:
        try:
            stat = files[str(path).casefold()][1]
            revision = (path, stat.st_mtime_ns, stat.st_size)
            data = previous.get(revision) or _read_editor_session_summary(*revision)
            summaries[revision] = data
            display_name = str(data.get("source_display_path") or "").strip()
            if not display_name:
                source = str(
                    data.get("translated_image_path")
                    or data.get("source_image_path")
                    or ""
                ).strip()
                display_name = Path(source).name if source else path.stem
            modified = stat.st_mtime
            sessions[str(path).casefold()] = (path, data, modified, display_name)
        except Exception:
            invalid_count += 1

    if recent_files is None:
        _last_scan = summaries
    by_path = {path: data for (path, _, _), data in summaries.items()}
    groups: Dict[tuple[str, ...], List[Path]] = {}
    group_positions: Dict[tuple[str, ...], Dict[str, int]] = {}
    related_cache: Dict[tuple[str, ...], List[Path]] = {}
    legacy_counts: Dict[tuple[str, ...], int] = {}
    for path, data, _modified, _display_name in sessions.values():
        stored_group = tuple(
            _group_member_key(value)
            for value in data.get("editor_session_group", []) or []
        )
        if stored_group:
            groups.setdefault(stored_group, []).append(path)
            if stored_group not in group_positions:
                group_positions[stored_group] = {member: index for index, member in enumerate(stored_group)}
            continue
        # Legacy imports share one directory; discovering it per page rereads
        # every member for sorting, turning a large import into quadratic I/O.
        collection = path.parent if path.parent.name.startswith("imported_") else path
        cache_key = (str(collection).casefold(),)
        if cache_key in related_cache:
            continue
        candidates = related_edit_session_paths(
            path, data, include_batch=False, summaries=by_path
        )
        related_cache[cache_key] = [
            candidate
            for candidate in candidates
            if str(candidate).casefold() in sessions
        ]
        related = related_cache[cache_key]
        key = tuple(str(candidate).casefold() for candidate in related) or (
            str(path).casefold(),
        )
        groups.setdefault(key, related or [path])
        legacy_counts[key] = sum(str(candidate).casefold() in session_paths for candidate in candidates)

    choices: List[Tuple[float, str, str]] = []
    cleanup_records = {}
    for key, paths in groups.items():
        positions = group_positions.get(key)
        if positions:
            paths = sorted(
                paths,
                key=lambda item: positions.get(_group_member_key(item), len(positions)),
            )
        records = [sessions[str(path).casefold()] for path in paths]
        modified = max(record[2] for record in records)
        modified_text = time.strftime("%Y-%m-%d %H:%M", time.localtime(modified))
        if recent_files is not None and positions and len(positions) > 1:
            label = f"{records[0][3]}  ·  여러 장  ·  {modified_text}"
        elif len(records) > 1:
            first_name = records[0][3]
            last_name = records[-1][3]
            range_text = (
                first_name
                if first_name == last_name
                else f"{first_name} → {last_name}"
            )
            label = f"{range_text}  ·  묶음 {len(records)}장  ·  {modified_text}"
        else:
            path, data, _modified, display_name = records[0]
            label = (
                f"{display_name}  ·  영역 {data['region_count']}개"
                f"  ·  {modified_text}"
            )
        context = next(
            (
                value
                for record in records
                if (value := editor_session_context_label(record[1]))
            ),
            "",
        )
        if context:
            label += f"  ·  〔{context}〕"
        choices.append((modified, label, str(paths[0])))
        if include_members:
            cleanup_records[str(paths[0])] = dict(
                id=str(paths[0]), label=label,
                paths=[str(path) for path in paths], modified=modified,
                title=context or records[0][3],
                group_key=key if positions else None,
                page_count=(
                    max(len(records), len(positions.keys() & known_members))
                    if recent_files is not None and positions
                    else max(len(records), legacy_counts.get(key, 0))
                    if recent_files is not None else len(records)
                ),
            )

    active_ids = set()
    claimed = set()
    for batch in batches:
        pages = [path for path in batch["paths"] if path not in claimed]
        claimed.update(batch["expected"] if batch["active"] else pages)
        if (batch["active"] and not include_active) or (not batch["active"] and not pages):
            continue
        key = str(pages[0]) if pages else batch["key"]
        total = len(batch["expected"])
        title = batch["title"] or Path(batch["output_dir"]).name
        label = f"{title}  ·  {len(pages)}장"
        if batch["active"]:
            active_ids.add(key)
        choices.append((batch["modified"], label, key))
        if include_members:
            cleanup_records[key] = dict(
                id=key, label=label, title=title, modified=batch["modified"],
                paths=[str(path) for path in pages],
                group_key=batch["key"], page_count=len(pages), total_pages=total,
                translating=batch["active"], output_dir=batch["output_dir"],
            )

    choices.sort(key=lambda item: (item[2] not in active_ids, -item[0], item[1].casefold()))
    result = [(label, path) for _modified, label, path in choices]
    if include_members:
        return result, invalid_count, [cleanup_records[path] for _label, path in result]
    return result, invalid_count


@lru_cache(maxsize=32768)
def _group_member_key(value: Any) -> str:
    parts = Path(str(value)).parts
    for index, part in enumerate(parts):
        if part.casefold() in {"editor_sessions", "editor_imports"}:
            parts = parts[index:]
            break
    return "/".join(part.casefold() for part in parts)
