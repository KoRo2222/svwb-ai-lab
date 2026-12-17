"""外部入力にだけ使う厳密なJSONスキーマ。"""

import json
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..engine.model import EffectKind, EffectTarget, Evolution, Keyword, Trigger

MAX_BYTES = 2 * 1024 * 1024
type Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
type Note = Annotated[str, Field(min_length=1, max_length=512, pattern=r"^[^\x00-\x1f\x7f-\x9f]+$")]
type Revision = Annotated[int, Field(gt=0, le=2**63 - 1)]
type Positive = Annotated[int, Field(gt=0)]
type Number = Annotated[int, Field(ge=0)]
type RuleId = Annotated[str, Field(pattern=r"^R[0-9]{2}\.[0-9]{2}$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Reference(StrictModel):
    id: Identifier
    revision: Revision
    token: bool


class Choice(StrictModel):
    minimum: Number
    maximum: Positive


class Operation(StrictModel):
    op: EffectKind
    target: EffectTarget
    amount: Positive
    selection: Choice | None = None
    card: Reference | None = None


class AbilitySpec(StrictModel):
    trigger: Trigger
    effects: tuple[Operation, ...] = Field(min_length=1, max_length=32)
    target_count: Positive = 1
    leader_health_at_most: Positive | None = None
    requires_evolution: Evolution | None = None


class Card(StrictModel):
    id: Identifier
    revision: Revision
    name: Note
    copy_group: Identifier
    class_id: Identifier
    cost: Number
    token: bool
    abilities: tuple[AbilitySpec, ...] = Field(default=(), max_length=16)
    required_mechanics: tuple[RuleId, ...] | None = Field(default=None, max_length=128)


class Follower(Card):
    type: Literal["follower"]
    attack: Number
    health: Positive
    keywords: tuple[Keyword, ...] = Field(default=(), max_length=16)
    direct_summon_turn: Positive | None = None


class Amulet(Card):
    type: Literal["amulet"]
    direct_summon_turn: Positive | None = None


class Spell(Card):
    type: Literal["spell"]
    abilities: tuple[AbilitySpec, ...] = Field(min_length=1, max_length=1)


type CardSpec = Annotated[Follower | Spell | Amulet, Field(discriminator="type")]


class Pack(StrictModel):
    schema_version: int = Field(ge=1, le=1)
    pack_id: Identifier
    pack_version: Revision
    ruleset_id: Identifier
    ruleset_revision: Annotated[str, Field(pattern=r"^[0-9]{8}-r[1-9][0-9]*$")]
    effective_date: date
    source_note: Note
    usage_terms: Note
    visibility: Literal["sample", "private"]
    cards: tuple[CardSpec, ...] = Field(min_length=1, max_length=2048)

    @model_validator(mode="after")
    def check_text(self) -> Self:
        if any(
            value.strip() != value
            for value in (self.source_note, self.usage_terms, *(card.name for card in self.cards))
        ):
            raise ValueError("名称・出典・利用条件の前後に空白を含めないでください")
        return self


def _unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSONのキーが重複しています")
        result[key] = value
    return result


def _reject_number(value: str) -> object:
    raise ValueError("小数・指数表記・非有限数は使えません")


def _integer(value: str) -> int:
    if len(value) > 20:
        raise ValueError("入力整数の桁数が検証上限を超えています")
    return int(value)


def _check_depth(value: object, level: int = 0) -> None:
    if level > 32:
        raise ValueError("JSONの階層が深すぎます")
    if isinstance(value, (list, dict)):
        for child in value.values() if isinstance(value, dict) else value:
            _check_depth(child, level + 1)


def canonical(value: object) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def parse_pack(raw: bytes) -> Pack:
    """重複キー・不正な文字列は型変換の前に拒否する。"""
    if len(raw) > MAX_BYTES:
        raise ValueError("入力は2 MiB以内にしてください")
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_reject_number,
            parse_float=_reject_number,
            parse_int=_integer,
        )
        _check_depth(data)
        return Pack.model_validate_json(canonical(data))
    except UnicodeError as error:
        raise ValueError("正しいUTF-8を指定してください") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"JSON構文エラー（{error.lineno}行{error.colno}列）") from error
    except RecursionError as error:
        raise ValueError("JSONの階層が深すぎます") from error
    except ValidationError as error:
        issue = error.errors(include_input=False, include_url=False)[0]
        path = (
            ".".join(
                str(key)
                if str(key).isascii() and str(key).isidentifier() or isinstance(key, int)
                else "?"
                for key in issue["loc"]
            )
            or "pack"
        )
        raise ValueError(
            f"スキーマ違反 {path}（{issue['type']}）。型・必須項目・対応値を確認してください"
        ) from error


def read_input(path: Path) -> bytes:
    if ".." in path.parts or str(path).startswith(("//", "\\\\")):
        raise ValueError("親ディレクトリやネットワークパスは指定できません")
    if not path.is_file():
        raise ValueError("入力にはローカルの通常ファイルを指定してください")
    with path.open("rb") as stream:
        return stream.read(MAX_BYTES + 1)


def read_pack(path: Path) -> Pack:
    return parse_pack(read_input(path))
