"""Builds a MatchSetup from the YAML files in data/."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from engine.player import (
    Attributes,
    Foot,
    Goalkeeping,
    Mental,
    Physical,
    Player,
    Technical,
)
from engine.setup import Lineup, LineupSlot, MatchSetup, Team
from engine.tactic import Formation, FormationSlot, Position, Tactic
from engine.vec import Vec2

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_formations(path: Path = DATA_DIR / "formations.yaml") -> dict[str, Formation]:
    return {
        name: Formation(
            name=name,
            slots=tuple(
                FormationSlot(
                    id=slot["id"],
                    position=Position(slot["position"]),
                    base_in_possession=Vec2(*map(float, slot["in_possession"])),
                    base_out_of_possession=Vec2(*map(float, slot["out_of_possession"])),
                )
                for slot in slots
            ),
        )
        for name, slots in _read(path).items()
    }


def load_setup(seed: int, path: Path = DATA_DIR / "sample_match.yaml") -> MatchSetup:
    formations = load_formations()
    raw = _read(path)
    home, home_lineup = _team(raw["home"], formations)
    away, away_lineup = _team(raw["away"], formations)
    return MatchSetup(home, away, home_lineup, away_lineup, seed)


def _team(raw: dict[str, Any], formations: dict[str, Formation]) -> tuple[Team, Lineup]:
    formation = formations[raw["formation"]]
    starters = tuple(
        LineupSlot(_player(s), formation.slot(s["slot"])) for s in raw["starters"]
    )
    bench = tuple(_player(b) for b in raw["bench"])
    squad = tuple(s.player for s in starters) + bench
    captain = next(p for p in squad if p.id == raw["captain"])
    tactic = Tactic(in_possession_shape=formation, out_of_possession_shape=formation)
    return Team(raw["name"], squad, tactic), Lineup(starters, bench, captain)


def _player(raw: dict[str, Any]) -> Player:
    return Player(
        id=raw["id"],
        name=raw["name"],
        match_fitness=raw["match_fitness"],
        height_cm=raw["height_cm"],
        preferred_foot=Foot(raw["preferred_foot"]),
        weak_foot=raw["weak_foot"],
        attributes=Attributes(
            technical=Technical(**raw["technical"]),
            mental=Mental(**raw["mental"]),
            physical=Physical(**raw["physical"]),
            goalkeeping=Goalkeeping(**raw.get("goalkeeping", {})),
        ),
    )


def _read(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8"))
