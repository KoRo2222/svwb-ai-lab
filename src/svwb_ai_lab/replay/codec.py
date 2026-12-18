"""順序に意味のある列を保持し、集合とキーだけを整列する。"""

import json
import os
from dataclasses import fields, is_dataclass
from enum import Enum
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from ..cards.schema import canonical

MAX_BYTES = 8 * 1024 * 1024
type Document = dict[str, Any]


def plain(value: Any) -> Any:
    if value is None or type(value) in (int, str, bool, float):
        return value
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {field.name: plain(getattr(value, field.name)) for field in fields(value)}
    if isinstance(value, (tuple, list)):
        return [plain(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return sorted((plain(item) for item in value), key=canonical)
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    return value


def digest(value: object) -> str:
    return sha256(canonical(plain(value))).hexdigest()


def _unique(pairs: list[tuple[str, object]]) -> Document:
    result: Document = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("キーが重複しています")
        result[key] = value
    return result


def _invalid_number(value: str) -> None:
    raise ValueError("不正な数値です")


def _path(path: Path) -> Path:
    if path.suffix.lower() != ".json" or ".." in path.parts or str(path).startswith(("//", "\\\\")):
        raise ValueError("runs 配下のローカルJSONを指定してください")
    root = Path("runs").absolute()
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or resolved == root:
        raise ValueError("非公開リプレイの保存先は runs 配下に限定しています")
    return resolved


def save(path: Path, document: Document) -> int:
    target = _path(path)
    raw = canonical(document)
    if len(raw) > MAX_BYTES:
        raise ValueError("リプレイの容量上限を超えました")
    target.parent.mkdir(parents=True, exist_ok=True)
    stream = NamedTemporaryFile(dir=target.parent, delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    return len(raw)


def load(path: Path) -> Document:
    with _path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("リプレイは8 MiB以下にしてください")
    try:
        doc = json.loads(
            raw.decode("utf8"),
            object_pairs_hook=_unique,
            parse_constant=_invalid_number,
            parse_float=_invalid_number,
        )
        if not isinstance(doc, dict):
            raise ValueError
        canonical(doc)
    except (ValueError, RecursionError) as error:
        raise ValueError("リプレイのJSON形式、文字コード、または階層が不正です") from error
    return doc
