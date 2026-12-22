# Soccer match engine

A Football Manager–style soccer match simulation engine in Python. Players are agents that decide and move every tick; the ball follows physics; a referee enforces the Laws of the Game. The engine produces a result, stats and an event log, and a Pygame renderer can watch it live.

## The spec

`docs/match-engine-design.md` is the spec (currently v31). Read the relevant section before working on any part of the engine.

- Class names, fields and relationships come from its diagrams. Don't invent parallel structures.
- Every number in it (weights, curves, thresholds) is a **placeholder** to be tuned during calibration. Put them in named constants or config, never inline magic numbers.
- If code and spec disagree, stop and ask. If we agree to change the design, update the spec in the same commit, including the version history table.
- The "Still to design" section (perception model, fast background simulator) is out of scope. Don't build it.

## Stack

- Python 3.12, standard library first.
- `pytest` for tests.
- `pygame` only inside `view/`.
- `PyYAML` for data files (roles, teams).
- No other dependencies without asking.

## Layout

```
engine/   simulation core (never imports pygame)
view/     Pygame renderer, reads state snapshots only
data/     roles.yaml, sample teams and tactics
tests/    pytest tests, one file per area
tools/    headless batch runner and calibration scripts
docs/     the design spec
```

## Rules that must always hold

1. **Determinism.** Same seed + same setup + same manager commands = byte-identical event log.
   - All randomness comes from the match's single `SeededRng`. Never use the global `random` module, `time`, or anything else non-deterministic in `engine/`.
   - Iterate players in a stable order (sorted by id). Never rely on set or dict ordering of objects.
   - Manager commands are applied only at the start of a tick.
2. **The simulation never imports Pygame.** `view/` reads snapshots; it never changes state.
3. **Fixed timestep.** Decisions at about 4 Hz, physics substeps inside each tick. Never pass frame time into the simulation.
4. **One owner per concern.** `Physics` decides where things are, resolvers decide whether an action works, `Referee` decides what it means under the rules.
5. **Only `AttributeModel` reads raw attributes.** Everything else asks it for effective values.
6. **Behaviour reads `EffectiveSettings`,** never the tactic, role or player instructions directly. `InstructionResolver` builds them (team → role → player).
7. **Decisions use one scoring pattern:** chance it works × value − chance it fails × cost, then weighted random choice with temperature from `AttributeModel.optionTemperature()`.
8. **Stats come from the `EventLog`** (plus position samples). Never keep separate counters.

## Workflow

- **One milestone at a time.** Don't write code for later milestones, even "while you're there".
- **Plan before code.** For each milestone, list the classes and the checklist tests that prove it, and wait for approval.
- **Small steps.** Build a piece, test it, then move on. Prefer several small commits over one large one.
- **Done means:** all tests pass (including the determinism test), something can be run or printed to show it working, and the spec is updated if anything changed.
- **Ask, don't guess,** when the spec is ambiguous.

### Milestones

1. Core: `Vec2`/`Vec3`, `MatchState`, `TeamInMatch`, fixed tick loop, `SeededRng`, `MatchClock` and periods, `Lineup.validate()`, players walking to formation spots (first version of `Formation`), event log, determinism test, minimal Pygame viewer, seconds per match reported from here on.
2. Movement and ball physics: steering, ball height, bounce, drag, `contactWindow`, `solveLaunch`, `ConditionModel` with sprint energy, first version of `AttributeModel`.
3. Possession basics: passing, interceptions, `ContestResolver`, `Referee` out of play and restarts (throw-ins, goal kicks, corners), first kick-off, basic `PossessionTracker`. A throwaway `DecisionMaker` drives matches until milestone 5.
4. Shooting, keepers and goals: `KickResolver`, `KeeperResolver`, `XgModel`, kick-offs after goals, offside, small batch runner in `tools/`.
5. Decisions, using neutral `EffectiveSettings` until milestone 6:
   - 5a on the ball: utility scoring, `PitchControl`, `ThreatModel`.
   - 5b off the ball: `SpaceEvaluator`, runs.
   - 5c team: `TeamCoordinator`, pressing.
6. Tactics, roles, instructions and attributes: `Formation`, `Role` from `roles.yaml`, `InstructionResolver`, `AttributeModel`.
7. Match events and management:
   - 7a fouls, cards, `MatchContext` (a penalty is a plain shot until 8c).
   - 7b fatigue, lapses, injuries.
   - 7c substitutions, `ManagerAI`.
   - 7d key highlights in the viewer (`view/` only): pick goals, shots off the post, big chances, red cards from the event log, then replay the same seed, skipping to about 10 seconds before each one. Penalties join in 8c.
8. Special situations:
   - 8a set pieces.
   - 8b transitions, counter-attacks, keeper distribution.
   - 8c penalties and shootouts, handball.
9. Calibration: full `tools/` batch runner for 1,000+ headless matches compared with the spec's calibration targets.

### Ownership

This is a portfolio project. For milestones 5 and 6 (the AI and tactics), **don't write the decision logic unless asked**: scaffold the classes and tests, explain options, and review the code I write. For all other milestones, implement normally.

## Testing

- Every scenario in the spec's checklist becomes at least one test with a fixed seed and a hand-built starting state.
- Keep `tests/test_determinism.py` passing at all times: run a full match twice with the same seed and compare event logs.
- Test the outcome, not the implementation (e.g. "the press triggers on a poor touch", not "method X was called").
- Statistical behaviour (e.g. conversion rates) is tested over many seeded runs with tolerance bands, in `tools/` or marked `@pytest.mark.slow`.

## Commands

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest                      # fast tests
pytest -m slow              # statistical tests
python -m view.run          # watch a match
python -m tools.batch -n 1000 --seed 1   # headless batch and stats
```

## Style

- Type hints everywhere; `dataclass` for data-only classes; `Enum` for enumerations from the spec.
- Small, pure functions where possible; side effects only in the tick loop and resolvers.
- Names match the spec (snake_case versions of its camelCase names).
- Docstrings say which spec section a class implements.
