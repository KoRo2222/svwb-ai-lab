"""候補の並びを保って一様に選ぶ。"""

import json
from dataclasses import dataclass
from hashlib import sha256
from random import Random

from ..engine.model import Action, ActionKind, Observation, Phase


def derive_seed(seed: int, match_id: str, stream: str) -> int:
    key = json.dumps(["svlab-v1", seed, match_id, stream], separators=(",", ":")).encode()
    return int.from_bytes(sha256(key).digest(), "big")


def candidates(view: Observation, *, allow_concede: bool = False) -> tuple[Action, ...]:
    if view.phase in (Phase.FINISHED, Phase.INTERRUPTED):
        return ()
    if view.blocked_actions:
        raise ValueError("未確認の候補があります。裁定を確認してください")
    return tuple(a for a in view.actions if allow_concede or a.kind != ActionKind.CONCEDE)


@dataclass(slots=True)
class RandomAgent:
    rng: Random
    allow_concede: bool = False

    def choose(self, view: Observation) -> Action | None:
        actions = candidates(view, allow_concede=self.allow_concede)
        return self.rng.choice(actions) if actions else None
