import pytest
from astrbot_plugin_image_generation.core.commands.parser import parse_command


def test_grammar():
    a = parse_command(
        "生图 --edit --model anime --ratio 16:9 --count 2 --resolution 2K -- 设计 2026"
    )
    b = parse_command(
        "生图:anime --count 2 --ratio 16:9 --resolution 2K --edit -- 设计 2026"
    )
    assert a == b and a.options.prompt == "设计 2026"
    assert parse_command('生图 --preset "a b" --persona c -- 夜景 gif').templates == (
        ("preset", "a b"),
        ("persona", "c"),
    )
    assert parse_command("生图 猫 2 1216x832") == parse_command("生图 猫 1216x832 2")


@pytest.mark.parametrize(
    "s",
    [
        "--unknown",
        "--size 512x512 --ratio 1:1",
        "--preset --model a",
        "--count 0",
        "--edit --model",
        "--model a --model b",
    ],
)
def test_invalid(s):
    with pytest.raises(ValueError):
        parse_command("生图 " + s)
