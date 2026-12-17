"""承認した版の保存と読込。入力から承認フラグやテスト結果は受け付けない。"""

import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path

from .checks import Check, check_cards
from .compiler import COMPILER_VERSION, CompiledPack, compile_pack, describe, normalize
from .schema import Pack, canonical, parse_pack

DEFAULT_DB = Path("data/local/catalog.sqlite3")


@dataclass(frozen=True, slots=True)
class Review:
    compiled: CompiledPack
    checks: tuple[Check, ...]
    review_hash: str

    @property
    def eligible(self) -> bool:
        return bool(self.checks) and all(item.status == "tested" for item in self.checks)


def review(pack: Pack) -> Review:
    compiled = compile_pack(pack)
    checks = check_cards(compiled)
    return Review(compiled, checks, sha256(_evidence(compiled, checks)).hexdigest())


def _evidence(compiled: CompiledPack, checks: tuple[Check, ...]) -> bytes:
    # 日本語の表示文言は承認ハッシュから外す。
    return canonical(
        {
            "compiler": COMPILER_VERSION,
            "content_hash": compiled.content_hash,
            "checks": [{k: v for k, v in asdict(item).items() if k != "reason"} for item in checks],
            "definitions": [describe(card) for card in compiled.definitions],
        }
    )


@dataclass(frozen=True, slots=True)
class Entry:
    pack_id: str
    pack_version: int
    content_hash: str
    review_hash: str
    reviewer: str
    approved_at: str
    active: bool


def _connect(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def catalogs(path: Path = DEFAULT_DB) -> list[Entry]:
    if not path.exists():
        return []
    with closing(_connect(path)) as db:
        rows = db.execute("""SELECT id,version,content,review,reviewer,approved,active
                           FROM catalogs ORDER BY id,version""")
        return [Entry(row[0], row[1], row[2], row[3], row[4], row[5], bool(row[6])) for row in rows]


def _verify(raw: bytes, content_hash: str, review_hash: str, evidence: bytes) -> Review:
    result = review(parse_pack(raw))
    if (
        not result.eligible
        or result.review_hash != review_hash
        or _evidence(result.compiled, result.checks) != evidence
        or result.compiled.content_hash != content_hash
    ):
        raise ValueError("承認内容と現在の再検証結果が不一致です")
    return result


def active(path: Path = DEFAULT_DB) -> Review | None:
    if not path.exists():
        return None
    with closing(_connect(path)) as db:
        row = db.execute(
            "SELECT raw,content,review,evidence,id,version FROM catalogs WHERE active=1"
        ).fetchone()
    if row is None:
        return None
    result = _verify(row[0], row[1], row[2], row[3])
    pack = result.compiled.pack
    if (pack.pack_id, pack.pack_version) != row[4:]:
        raise ValueError("有効カタログの版が一致しません")
    return result


def diff(pack: Pack, previous: Pack | None) -> dict[str, list[str]]:
    before = {card["id"]: card for card in normalize(previous)["cards"]} if previous else {}
    after = {card["id"]: card for card in normalize(pack)["cards"]}
    return {
        "added": sorted(after.keys() - before.keys()),
        "removed": sorted(before.keys() - after.keys()),
        "changed": sorted(key for key in after.keys() & before.keys() if before[key] != after[key]),
    }


def _check_history(db: sqlite3.Connection, result: Review) -> bool:
    pack = result.compiled.pack
    for card in normalize(pack)["cards"]:
        key = (pack.pack_id, card["id"], card["revision"])
        digest = sha256(canonical(card)).hexdigest()
        previous = db.execute(
            "SELECT digest FROM revisions WHERE id=? AND card=? AND revision=?", key
        ).fetchone()
        if previous and previous[0] != digest:
            raise ValueError("既存のカード版と内容が異なります。改版してください")
    saved = db.execute(
        "SELECT raw,content,review,evidence FROM catalogs WHERE id=? AND version=?",
        (pack.pack_id, pack.pack_version),
    ).fetchone()
    if saved is None:
        return False
    if saved[2] != result.review_hash:
        raise ValueError("承認済み版は上書きできません。新しいパック版を指定してください")
    _verify(*saved)
    return True


def dry_run(pack: Pack, path: Path = DEFAULT_DB) -> Review:
    result = review(pack)
    if path.exists():
        with closing(_connect(path)) as db:
            _check_history(db, result)
    return result


def approve(raw: bytes, expected_review: str, reviewer: str, path: Path = DEFAULT_DB) -> Review:
    """指定したハッシュを再計算し、全件成功時のみ有効版を切り替える。"""
    if not reviewer.strip() or not reviewer.isprintable() or len(reviewer) > 80:
        raise ValueError("承認者を指定してください")
    result = review(parse_pack(raw))
    if expected_review != result.review_hash:
        raise ValueError("承認対象が変更されています。再検証してください")
    if not result.eligible:
        raise ValueError("裁定またはテストが不足したカードを含むため一括承認できません")
    pack = result.compiled.pack
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS catalogs(
           id TEXT,version INTEGER,content TEXT,review TEXT,reviewer TEXT,approved TEXT,
           raw BLOB,evidence BLOB,active INTEGER,PRIMARY KEY(id,version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS revisions(
           id TEXT,card TEXT,revision INTEGER,digest TEXT,PRIMARY KEY(id,card,revision))""")
        saved = _check_history(db, result)
        for card in normalize(pack)["cards"]:
            key = (pack.pack_id, card["id"], card["revision"])
            digest = sha256(canonical(card)).hexdigest()
            db.execute("INSERT OR IGNORE INTO revisions VALUES(?,?,?,?)", (*key, digest))
        db.execute("UPDATE catalogs SET active=0 WHERE active=1")
        if saved:
            db.execute(
                "UPDATE catalogs SET active=1 WHERE id=? AND version=?",
                (pack.pack_id, pack.pack_version),
            )
        else:
            evidence = _evidence(result.compiled, result.checks)
            db.execute(
                "INSERT INTO catalogs VALUES(?,?,?,?,?,?,?,?,1)",
                (
                    pack.pack_id,
                    pack.pack_version,
                    result.compiled.content_hash,
                    result.review_hash,
                    reviewer,
                    datetime.now(UTC).isoformat(),
                    raw,
                    evidence,
                ),
            )
    return result
