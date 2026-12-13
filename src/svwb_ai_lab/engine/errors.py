"""対戦処理を確定できない裁定。"""


class BattleUnsupportedError(ValueError):
    def __init__(self, rule_id: str, detail: str) -> None:
        self.rule_id = rule_id
        super().__init__(f"{rule_id} の分岐は未対応です（{detail}）")
