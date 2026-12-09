import pytest
from hypothesis import given
from hypothesis import strategies as st

from svwb_ai_lab.cli import main


@given(
    prefix=st.sampled_from(["", "--"]),
    suffix=st.from_regex("[a-z]{1,12}", fullmatch=True),
)
def test_unknown_commands_and_options_exit_with_usage_error(prefix: str, suffix: str) -> None:
    with pytest.raises(SystemExit) as error:
        main([f"{prefix}unknown-{suffix}"])

    assert error.value.code == 2
