import re
from pathlib import Path

import pytest

from leona_agent import agents


def test_roundtrip(team):
    a = agents.load_agent("pipoca")
    assert a.nick == "Pipoca" and a.papel == "time" and a.especialidade == "front"
    assert set(team) == {"pipoca", "biscoito"}
    assert agents.load_agent("mapa").papel == "lider"


def test_save_keeps_instructions_and_memory():
    a = agents.validate(dict(name="x", model="m", system="faça assim", memory=["a", " ", "b"], cat={"accessory": "hat"}))
    agents.save_agent(a)
    b = agents.load_agent("x")
    assert b.system == "faça assim" and b.memory == ["a", "b"] and b.cat["accessory"] == "hat"


@pytest.mark.parametrize("bad", [dict(name="Com Espaço", model="m"), dict(name="ok", model=""), dict(name="ok", model="m", papel="chefe"),
                                 dict(name="ok", model="m", especialidade="x"), dict(name="ok", model="m", cat={"shape": "triângulo"}),
                                 dict(name="../fora", model="m")])
def test_validate_rejects(bad):
    with pytest.raises(ValueError):
        agents.validate(bad)


def test_load_rejects_path_tricks():
    with pytest.raises(ValueError):
        agents.load_agent("../config")


def test_cat_options_exist_in_drawing():
    src = (Path(__file__).parents[1] / "web/src/components/Cat.tsx").read_text()
    for name, values in (("Shape", agents.CAT_SHAPES), ("Pattern", agents.CAT_PATTERNS), ("Accessory", agents.CAT_ACCESSORIES)):
        line = re.search(rf"export type {name} = (.+);", src)[1]
        assert set(re.findall(r'"(\w+)"', line)) == set(values)
