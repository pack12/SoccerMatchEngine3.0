# Soccer match engine design (v31)

> **Purpose:** The match engine takes two teams, their lineups, their tactics and a seed. It simulates 90 minutes tick by tick, with players deciding and moving and the ball following physics. It produces a result, stats and an event log, and a renderer can watch it live.

**Design rules**

- The simulation core never imports Pygame. Renderers only read state.
- Fixed timestep: decisions at about 4 Hz, physics substeps inside each tick.
- All randomness comes from one `SeededRng` per match. Players are processed in a stable order (sorted by id). Same seed + same inputs = identical match.
- Nothing reads a raw attribute except `AttributeModel`.
- Nothing reads the tactic, role or player instructions directly for behaviour: `InstructionResolver` merges them (team → role → player) into each player's `EffectiveSettings`.
- In-match changes (instructions, substitutions, tactic changes) arrive as `ManagerCommand`s applied at the start of a tick, so seed + commands = identical replay. The AI manager sends the same commands through the same queue and rules as a human.
- Each concern has one owner: `Physics` (where things are), resolvers (whether an action works), `Referee` (what it means under the rules).
- Every choice is scored the same way: chance it works × value − chance it fails × cost. The cost of losing the ball comes from the opponent's xT at that spot.
- Stats are computed from the `EventLog`, never tracked separately.

**Version history**

| Version | Scenario that drove it | Main additions |
|---|---|---|
| v1 | The purpose sentence | First classes from nouns and verbs |
| v2 | Player moves to open space | `PlayerInMatch`, `Action`, `SpaceEvaluator`, `Steering` |
| v3 | Pass is intercepted | Possession, `ActionResolver`, `predictBall` |
| v4 | Shot is saved | `Pitch`, `Referee`, restarts, keeper decisions |
| v5 | Player caught offside | Referee event hooks, `OffsideSnapshot`, free kicks |
| v6 | 1v1 take-on | Body state, defensive actions, duels, fouls, fatigue |
| v7 | Cross headed at goal | Crosses, headers, aerial contests, resolver split |
| v8 | How attributes affect decisions | `Attributes`, `AttributeModel`, traits, match form |
| v9 | Kick-off | `Lineup`, `MatchClock`, periods, set-piece takers |
| v10 | How formations affect play | `Formation`, `Role`, anchor pipeline, `TeamCoordinator` |
| v11 | Defender wins an aerial ball | Aerial assignments, contact windows, jump timing, box-outs |
| v12 | Striker attempts a volley | Shot techniques, `Control` action, weak foot, strike difficulty |
| v13 | Defender decides to press or back off | Press triggers, line of engagement, shared line height, `PitchControl`, `Press` and `Retreat` |
| v14 | Individual player instructions | `PlayerInstructions`, `InstructionResolver`, `EffectiveSettings`, `InstructionValidator`, `ManagerCommand` queue |
| v15 | Box-to-box midfielder's runs | `receptionValue`, attacking jobs, rest defence, `MakeRun` with commitment, Work Rate and Teamwork, heatmaps, role catalogue |
| v16 | Tiredness affects a player | `sprintEnergy`, drain by intensity and recovery, per-group fatigue curves, Concentration and lapses, distance and sprint stats |
| v16.1 | Kick-off re-run on v16 | `KICK_OFF`, `PERIOD_START`, `PERIOD_END` and `RESTART_TIMEOUT` events, restart wait timeout, `Lineup.validate()` |
| v17 | Last-ditch slide tackle and red card | `MatchContext`, `ProfessionalFoul`, tackle approach angle, foul severity, `Referee.judgeFoul()` with DOGSO, advantage, cards, playing with 10, Aggression and Dirtiness, penalties |
| v18 | Substitution | `TeamInMatch`, `ManagerCommand` types (instruction, substitution, tactic change), `SubstitutionRules`, subs held until a dead ball, `ManagerAI`, ordered set-piece takers, minutes played |
| v19 | Player gets injured | `InjuryModel`, `Injury`, player status and treatment, injury impairment, `DROP_BALL`, `stopForInjury`, sub reasons and concussion subs, `injuryProneness`, injuries in `MatchResult` |
| v20 | Handball | Arm pose and `PoseModel`, `ARM` body part and `bodyContactPart`, `Ball.lastPlayType`, `Referee.judgeHandball()` with `HandballContext`, memory of accidental attacker handballs, back-pass rule, handball as a professional foul |
| v21 | Penalty kick | Penalty mini-game (`PenaltyAim`, `PenaltyDive`), `resolvePenalty()`, situational pressure, Penalty Taking, infringements and retakes, `CompetitionRules`, extra time, shootouts |
| v22 | Corners, free kicks, throw-ins, goal kicks | `SetPiecePlan` with jobs, delivery and defensive scheme, restart phases and quick restarts, `WallBuilder`, restart-specific referee rules, `ThrowIn`, cross swing, `FREE_KICK`, Corners, Free Kick Taking and Long Throws, goal-kick style, set-piece tagging |
| v23 | Counter-attack | Transition instructions (on win, on loss), `TransitionState`, `TransitionEvaluator`, transition jobs, decision urgency, `PossessionTracker` and `Possession`, counter-attack stats |
| v24 | Keeper distribution | Ball-in-hands state and the 8-second rule, keeper protection and double handling, Kicking and Throwing, keeper distribution instructions, `chooseDistribution()`, throw and kick styles, `DropToFeet`, distribution plan, pass types |
| v25 | Milestone 1 build | `MatchState.players()` is derived from both teams' `onPitch` (sorted by id), not stored; `Tactic.anchorFor` takes the player, since it needs his settings |
| v26 | Milestone 2 build | 10 physics substeps per tick, with contacts checked along the ball's path; `predictBall` takes the ball; attributes on a 1-20 scale; `PlayerInMatch.desiredVelocity`, `MoveTo.intensity`, and top speed, acceleration, braking, drain and recovery on `AttributeModel` |
| v27 | Milestone 3 build | `RESTART` event; `PASS` logged once its outcome is known; `GROUND` delivery and `Pass.delivery`; a touch partway through a tick takes effect at that point; `MatchState.tick` and `Restart.taker`; the clock waits for each half's kick-off; `Physics.predictPath` |
| v28 | Milestone 4 build | `ShotOutcome`, with `SHOT` logged once it's known; `SaveOutcome` returned by `KeeperResolver`; own goals; `weakFoot` on the 1-20 scale; a deflection doesn't cancel offside |
| v29 | Milestone 5a build | `Clear` action; Marking in `Technical`; `ActionType` as a list of scoring categories; when duels happen within a tick; `Pass.target` for balls into space |
| v30 | Milestone 5b build | `MakeRun.intensity`; when players look for space; avoiding teammates' spots until `TeamCoordinator` exists; a neutral freedom radius until roles |
| v31 | Milestone 5c build | Neutral `Tactic` defaults; `Zone`; when `PRESSURE` is logged; how often jobs are assigned; `TeamInMatch.assignments`; `Jockey` and `Retreat` carry the spot to hold; zones are reserved through each player's current target; `MatchEvent.minute`; `desiredVelocity` takes the ball, so a player about to receive it adjusts his run to meet it |

---

## 1. Overview

```mermaid
flowchart TB
  subgraph Setup["Setup (inputs)"]
    MS["MatchSetup: 2 teams, 2 lineups, seed"]
    TA["Tactics: formations, roles, shape"]
  end
  subgraph Core["Core"]
    E["MatchEngine: simulate, tick"]
    ST["MatchState: clock, ball, 22 players, score"]
    PI["Pitch: lines, goals, boxes"]
  end
  subgraph AI["Decisions"]
    TC["TeamCoordinator: assignments"]
    DM["DecisionMakers: outfield, keeper"]
  end
  subgraph Res["Resolution"]
    AR["ActionResolver: kick, contest, keeper"]
    MV["Steering + Physics"]
    RF["Referee: rules, restarts, offside"]
    CM["ConditionModel: fatigue"]
  end
  subgraph Shared["Shared"]
    AM["AttributeModel"]
    TM["PitchControl, ThreatModel, XgModel, MatchContext"]
    RNG["SeededRng"]
  end
  subgraph Out["Outputs"]
    LOG["EventLog"]
    RES["MatchResult + MatchStats"]
    REN["Renderer: Pygame or headless"]
  end
  MS --> E
  TA --> TC
  E --> ST
  E --> PI
  E --> TC
  TC --> DM
  DM --> AR
  AR --> MV
  MV --> RF
  RF --> LOG
  E --> CM
  LOG --> RES
  E -.-> REN
  AM -.-> DM
  AM -.-> AR
  TM -.-> DM
  TM -.-> AR
  RNG -.-> DM
  RNG -.-> AR
```

---

## 2. State and rules

```mermaid
classDiagram
direction TB
class MatchSetup {
  +home: Team
  +away: Team
  +homeLineup: Lineup
  +awayLineup: Lineup
  +rules: CompetitionRules
  +seed: int
}
class CompetitionRules {
  +allowDraw: bool
  +extraTime: bool
  +shootout: bool
  +concussionSubsAllowed: int
}
class Team {
  +name: str
  +squad: List~Player~
  +tactic: Tactic
}
class Lineup {
  +starters: List~LineupSlot~
  +bench: List~Player~
  +captain: Player
  +validate() List~ValidationIssue~
}
class LineupSlot {
  +player: Player
  +formationSlot: FormationSlot
  +role: Role
  +instructions: PlayerInstructions
}
class PlayerInMatch {
  +player: Player
  +slot: LineupSlot
  +settings: EffectiveSettings
  +isGoalkeeper: bool
  +position: Vec2
  +velocity: Vec2
  +desiredVelocity: Vec2
  +facing: float
  +armPose: ArmPose
  +jumpStartTick: int?
  +recoveringUntil: int
  +condition: float
  +sprintEnergy: float
  +lapsedUntil: int
  +status: PlayerStatus
  +injury: Injury?
  +treatmentUntil: int
  +holdingSince: int?
  +isHoldingBall() bool
  +matchForm: float
  +bookings: int
  +sentOff: bool
  +intent: Action
  +canAct(tick) bool
  +isLapsed(tick) bool
  +heightAt(tick) float
  +reach() float
}
class MatchEngine {
  -state: MatchState
  -rng: SeededRng
  -log: EventLog
  -renderers: List~Renderer~
  -commandQueue: List~ManagerCommand~
  -sampler: PositionSampler
  -possessions: PossessionTracker
  +simulate() MatchResult
  +submit(command)
  -applyCommands(tick)
  -startPeriod(period)
  -rollFormAtKickOff()
  -rollLapses(state, rng)
  -tick()
}
class MatchState {
  +tick: int
  +clock: MatchClock
  +attackingDirection: Map~Team, int~
  +kickOffTeam: Team
  +status: PlayStatus
  +restart: Restart?
  +ball: Ball
  +players() List~PlayerInMatch~
  +teams: Map~Team, TeamInMatch~
  +ballOwner: PlayerInMatch?
  +teamInPossession: Team?
  +phase: Map~Team, Phase~
  +score
  +offsideLine(team) float
}
class MatchContext {
  +minutesRemaining: float
  +scoreDiff(team) int
  +activePlayers(team) int
  +costOfManDown(team) float
  +valueOfGoal(team) float
}
class MatchClock {
  +period: Period
  +elapsedSeconds: float
  +addedTime: float
  +advance(dt)
  +periodOver() bool
  +matchMinute() int
}
class Period {
  <<enumeration>>
  PRE_MATCH
  FIRST_HALF
  HALF_TIME
  SECOND_HALF
  EXTRA_TIME_FIRST
  EXTRA_TIME_SECOND
  PENALTY_SHOOTOUT
  FULL_TIME
}
class PlayStatus {
  <<enumeration>>
  IN_PLAY
  DEAD_BALL
}
class Phase {
  <<enumeration>>
  ATTACKING
  DEFENDING
  TRANSITION
}
class Restart {
  +type: RestartType
  +team: Team
  +taker: PlayerInMatch
  +position: Vec2
  +phase: RestartPhase
  +quickAllowed: bool
}
class RestartPhase {
  <<enumeration>>
  PREPARING
  READY
  RUN_UP
  TAKEN
}
class RestartType {
  <<enumeration>>
  KICK_OFF
  CORNER
  GOAL_KICK
  THROW_IN
  INDIRECT_FREE_KICK
  DIRECT_FREE_KICK
  PENALTY
  DROP_BALL
}
class Ball {
  +position: Vec3
  +velocity: Vec3
  +lastTouchedBy: PlayerInMatch?
  +lastPlayType: PlayType
}
class Pitch {
  +length: float
  +width: float
  +centreSpot: Vec2
  +centreCircleRadius: float
  +penaltySpot: Map~Team, Vec2~
  +penaltyArc
  +cornerArcs
  +goalAreas
  +halfwayLine: float
  +goals
  +penaltyAreas
  +isInOwnBox(p) bool
  +crossedGoalLine(ball) bool
}
class Physics {
  +step(state, dt) List~Vec3~
  +predictBall(ball, t) Vec3
  +predictPath(ball, seconds) List~Vec3~
  +solveLaunch(from, target, delivery) Vec3
  +contactWindow(ball, minHeight, maxHeight) ContactWindow
  +bodyContactPart(ball, p) BodyPart
}
class Referee {
  +accuracy: float
  -pendingOffside: OffsideSnapshot?
  -restartTaker: PlayerInMatch?
  -restartSetAtTick: int
  +maxRestartWaitTicks: int
  +coinToss(rng) Team
  +isRestartReady(state) bool
  -snapStragglers(state, log)
  +stopForInjury(p, state) bool
  +awardDropBall(state)
  +permitReturn(p, state)
  +judgeHandball(ctx: HandballContext) RefereeDecision
  -recentAttackerHandball: HandballMemory?
  +checkPenaltyInfringements(state, outcome) PenaltyRuling
  -indirectPending: bool
  +allowQuickRestart(state) bool
  +enforceDistances(state)
  +judgeThrowIn(throw) bool
  +goalCounts(state) bool
  +handlingLimitSeconds: float
  -doubleHandleWatch: PlayerInMatch?
  +checkHandlingTime(state, log)
  +onKeeperRelease(gk)
  +isChallengeOnKeeperFoul(state) bool
  +addStoppage(seconds)
  +onBallPlayed(p, playType, state, rng)
  +onTouch(p, state, rng)
  +onChallenge(offender, victim, severity, state, rng)
  +judgeFoul(ctx: FoulContext) RefereeDecision
  +playAdvantage(state) bool
  -pendingCards: List~PendingCard~
  +issuePendingCards(state, log)
  -pendingSubs: List~Substitution~
  +queueSubstitution(sub)
  +performPendingSubs(state, log)
  +check(state, log)
}
class FoulContext {
  +foul: FoulInfo
  +inPenaltyArea: bool
  +dogso: DogsoFactors
}
class DogsoFactors {
  +distanceToGoal: float
  +headingToGoal: bool
  +likelyControl: bool
  +defendersBetween: int
  +isClearChance() bool
}
class RefereeDecision {
  +restart: RestartType
  +card: CardType
  +reason: str
}
class CardType {
  <<enumeration>>
  NONE
  YELLOW
  RED
}
class PendingCard {
  +player: PlayerInMatch
  +card: CardType
}
class TeamInMatch {
  +team: Team
  +tactic: Tactic
  +onPitch: List~PlayerInMatch~
  +bench: List~Player~
  +subbedOff: Set~Player~
  +sentOff: Set~Player~
  +subsUsed: int
  +windowsUsed: int
  +transition: TransitionState?
  +assignments: Assignments
  +activeCount() int
}
class OffsideSnapshot {
  +tick: int
  +attackingTeam: Team
  +offenders: List~PlayerInMatch~
  +positions: Map~PlayerInMatch, Vec2~
}
class SeededRng {
  +random() float
  +gauss(mu, sigma) float
}
class Renderer {
  <<interface>>
  +onTick(state)
}
class EventLog {
  +events: List~MatchEvent~
  +append(event)
}
class MatchEvent {
  +tick: int
  +minute: int
  +type: EventType
  +playerId
  +targetId
  +outcome
  +position: Vec2
  +bodyPart: BodyPart
  +technique: ShotTechnique?
  +firstTime: bool
  +xg: float?
  +card: CardType?
  +reason: str?
  +fromSetPiece: RestartType?
  +possessionId: int
  +passType: PassType?
}
class EventType {
  <<enumeration>>
  PASS
  SHOT
  TACKLE
  INTERCEPTION
  PRESSURE
  AERIAL_DUEL
  FOUL
  CARD
  OFFSIDE
  GOAL
  KICK_OFF
  RESTART
  PERIOD_START
  PERIOD_END
  RESTART_TIMEOUT
  SUBSTITUTION
  TACTIC_CHANGED
  INSTRUCTION_CHANGED
  INJURY
  HANDBALL
  PLAYER_RETURNED
}
class MatchResult {
  +score
  +stats: MatchStats
  +log: EventLog
  +injuries: List~InjuryRecord~
  +shootout: ShootoutResult?
}
class ShootoutState {
  +order: Map~Team, List~Player~~
  +kicksTaken: Map~Team, int~
  +scored: Map~Team, int~
  +suddenDeath: bool
  +nextKick() Tuple~Team, Player~
  +isDecided() bool
}
class PlayerStatus {
  <<enumeration>>
  ON_PITCH
  OFF_FOR_TREATMENT
  SUBBED_OFF
  SENT_OFF
}
class ArmPose {
  <<enumeration>>
  TUCKED
  NATURAL
  RAISED
  EXTENDED
  SUPPORTING
}
class PlayType {
  <<enumeration>>
  DELIBERATE_KICK
  THROW_IN
  HEADER
  DEFLECTION
}
class HandballContext {
  +player: PlayerInMatch
  +armPose: ArmPose
  +deliberate: bool
  +deflectedOffOwnBody: bool
  +reactionTime: float
  +isKeeperInOwnBox: bool
  +ballLastPlayType: PlayType
  +inPenaltyArea: bool
  +dogso: DogsoFactors
}
class HandballMemory {
  +player: PlayerInMatch
  +team: Team
  +tick: int
}
class MatchStats {
  +heatmaps: Map~Player, Grid~
  +averagePositions: Map~Player, Vec2~
  +distanceCovered: Map~Player, float~
  +sprints: Map~Player, int~
  +minutesPlayed: Map~Player, float~
  +counterAttackGoals: Map~Team, int~
  +fastBreaks: Map~Team, int~
  +highTurnovers: Map~Team, int~
  +distributionCompletion: Map~Player, float~
  +fromEvents(log, samples)$ MatchStats
}
class PossessionTracker {
  +current: Possession
  +onPossessionChange(state, cause)
}
class Possession {
  +id: int
  +team: Team
  +startTick: int
  +startType: PossessionStart
  +passes: int
  +endReason: str
}
class PossessionStart {
  <<enumeration>>
  BUILD_UP
  COUNTER_ATTACK
  SET_PIECE
  HIGH_TURNOVER
}
class TransitionState {
  +type: TransitionType
  +startedTick: int
  +maxTicks: int
  +isOver(state) bool
}
class TransitionType {
  <<enumeration>>
  COUNTER_ATTACK
  COUNTER_PRESS
  REGROUP
}
class PassType {
  <<enumeration>>
  SHORT
  LONG
  THROUGH
  CROSS
  THROW
  PUNT
}
class PositionSampler {
  +intervalTicks: int
  +sample(state)
}
class ActionResolver
class DecisionMaker {
  <<interface>>
}
class TeamCoordinator
class Steering
class ConditionModel

MatchSetup o-- "2" Team
MatchSetup *-- "2" Lineup
Lineup *-- "11" LineupSlot
MatchEngine ..> MatchSetup : takes
MatchEngine *-- MatchState
MatchEngine *-- Pitch
MatchEngine *-- SeededRng
MatchEngine *-- EventLog
MatchEngine --> TeamCoordinator
MatchEngine --> DecisionMaker
MatchEngine --> ActionResolver
MatchEngine --> Steering
MatchEngine --> Physics
MatchEngine --> Referee
MatchEngine --> ConditionModel
MatchEngine o-- "0..*" Renderer : notifies
MatchEngine ..> MatchResult : produces
MatchState *-- MatchClock
MatchClock --> Period
MatchState --> PlayStatus
MatchState --> Phase
MatchState *-- Ball
MatchState ..> PlayerInMatch : players() from both onPitch lists, sorted by id
MatchState *-- "0..1" Restart
Restart --> RestartType
Restart --> RestartPhase
PlayerInMatch --> LineupSlot
ActionResolver ..> Referee : onBallPlayed, onTouch, onChallenge
Referee *-- "0..1" OffsideSnapshot
Referee ..> FoulContext : judges
Referee ..> RefereeDecision : returns
RefereeDecision --> CardType
Referee *-- "0..*" PendingCard : advantage played
Referee ..> PlayerInMatch : bookings, sentOff
MatchState *-- "2" TeamInMatch
TeamInMatch o-- PlayerInMatch : on pitch, sent-off and subbed players removed
Referee ..> MatchEngine : applySubstitution at dead ball
MatchEngine *-- MatchContext
MatchContext ..> MatchState : clock, score, active players
Referee ..> MatchState : status, restart, score
Referee ..> MatchClock : stoppage
Referee ..> Pitch : lines
Referee ..> EventLog : appends
Physics ..> Pitch : bounds, posts
MatchResult *-- MatchStats
MatchResult o-- EventLog
MatchStats ..> EventLog : computed from
MatchEngine *-- PositionSampler
PositionSampler ..> MatchStats : heatmaps, average positions
EventLog *-- "0..*" MatchEvent
MatchEvent --> EventType
PlayerInMatch --> PlayerStatus
PlayerInMatch --> ArmPose
MatchEvent --> PassType
MatchEngine *-- PossessionTracker
PossessionTracker *-- "0..*" Possession
Possession --> PossessionStart
TeamInMatch *-- "0..1" TransitionState
TransitionState --> TransitionType
MatchEvent ..> Possession : possessionId
MatchSetup *-- CompetitionRules
MatchState *-- "0..1" ShootoutState
Ball --> PlayType
Referee ..> HandballContext : judges
Referee *-- "0..1" HandballMemory : disallow goal straight after
```

---

## 3. Decisions and actions

```mermaid
classDiagram
direction TB
class DecisionMaker {
  <<interface>>
  +decide(p, state, rng) Action
}
class OutfieldDecisionMaker {
  -space: SpaceEvaluator
  -applyRoleWeights(p, options)
  -applyTraitBiases(p, options)
  -firstTimeOptions(p, window, state)
  -scorePress(p, target, state) float
  -scoreRetreat(p, state) float
  -riskModifiers(p, state) float
  -offBallOptions(p, state) List~Action~
  -runTrigger(p, carrier, state) RunType?
  -keepCommittedRun(p, state) bool
  -scoreLastDitch(p, attacker, state) Map~Action, float~
  -urgencyFactor(option, state) float
  +choosePenaltyAim(taker, gk, context, rng) PenaltyAim
}
class MatchContext {
  +costOfManDown(team) float
}
class GoalkeeperDecisionMaker {
  +positionOnAngle(state) Vec2
  +shouldClaim(ball, state) bool
  -canHandle(ball, state) bool
  +positionForWall(wall, restart) Vec2
  +chooseDistribution(gk, state, rng) Action
  +choosePenaltyDive(gk, taker, context, rng) PenaltyDive
}
class PoseModel {
  +armPoseFor(p, action, state, rng) ArmPose
}
class SpaceEvaluator {
  +score(spot, team, state) float
  +receptionValue(spot, receiver, carrier, state) float
  -withinFreedom(p, spot) bool
}
class ThreatModel {
  +xT(team, spot) float
}
class PitchControl {
  +arrivalTime(p, spot) float
  +control(team, spot) float
  +spaceBehind(p, state) float
  +interceptionRisk(from, to, state) float
}
class ContactWindow {
  +startTime: float
  +endTime: float
  +bestPoint: Vec3
  +incomingDirection: Vec3
}
class Assignments
class Action {
  <<abstract>>
}
class MoveTo {
  +target: Vec2
  +intensity: Intensity
}
class MakeRun {
  +target: Vec2
  +runType: RunType
  +intensity: Intensity
  +startedTick: int
}
class RunType {
  <<enumeration>>
  SHOW_FOR_BALL
  RUN_IN_BEHIND
  LATE_BOX_RUN
  OVERLAP
  UNDERLAP
  THIRD_MAN
  RECOVERY
}
class Pass {
  +receiver
  +delivery: Delivery
  +target: Vec2?
}
class Cross {
  +targetZone: Vec2
  +delivery: Delivery
  +swing: Swing
}
class Swing {
  <<enumeration>>
  INSWING
  OUTSWING
}
class ThrowIn {
  +target: Vec2
  +long: bool
}
class Shoot {
  +target: Vec3
  +technique: ShotTechnique
  +foot: Foot
}
class Header {
  +target: Vec3
  +kind: HeaderKind
}
class Control {
  +bodyPart: BodyPart
  +nextDirection: Vec2
}
class Dribble {
  +direction: Vec2
  +move: DribbleMove
}
class Jockey {
  +spot: Vec2
  +showSide
}
class Tackle {
  +kind: TackleKind
  +approachAngle: float
}
class ProfessionalFoul {
  +target: PlayerInMatch
  +method: FoulMethod
}
class FoulMethod {
  <<enumeration>>
  PULL_BACK
  TRIP
  BODY_CHECK
  HANDBALL
}
class Block
class Clear {
  +target: Vec2
}
class Press {
  +target: PlayerInMatch
  +approachSide: Side
}
class Retreat {
  +spot: Vec2
}
class BoxOut {
  +opponent: PlayerInMatch
}
class Dive {
  +target: Vec3
}
class Claim
class Punch {
  +direction: Vec2
}
class Throw {
  +target: Vec2
  +style: ThrowStyle
}
class ThrowStyle {
  <<enumeration>>
  ROLL
  OVERARM
}
class Kick {
  +target: Vec2
  +style: KickStyle
}
class KickStyle {
  <<enumeration>>
  PUNT
  DROP_KICK
  FROM_FEET
}
class DropToFeet
class Delivery {
  <<enumeration>>
  GROUND
  FLOATED
  WHIPPED
  DRIVEN
}
class ShotTechnique {
  <<enumeration>>
  STANDARD
  FIRST_TIME
  VOLLEY
  HALF_VOLLEY
  PENALTY
  FREE_KICK
}
class HeaderKind {
  <<enumeration>>
  ON_GOAL
  CLEARANCE
  FLICK_ON
  PASS
}
class BodyPart {
  <<enumeration>>
  FOOT
  THIGH
  CHEST
  HEAD
  ARM
}
class DribbleMove {
  <<enumeration>>
  CARRY
  TAKE_ON
  SKILL_MOVE
}
class TackleKind {
  <<enumeration>>
  STANDING
  SLIDING
}
class ActionResolver {
  +dispatch(action, p, state, rng)
}
class KickResolver {
  +execute(kickAction, p, state, rng) KickOutcome
  +executeDribbleTouch(p, ball, rng)
  +strikeDifficulty(p, ball, shoot) float
}
class KickOutcome {
  <<enumeration>>
  CLEAN
  MISHIT
  AIR_SHOT
}
class ContestResolver {
  +resolveDuel(att, def, state, rng) DuelOutcome
  +resolveAerialContest(contenders, ball, state, rng) AerialOutcome
  +resolveLooseBall(contenders, ball, state, rng)
  +resolveTouch(p, ball, control, state, rng)
  -buildContender(p, ball, state) Contender
  -buildHandballContext(p, ball, state) HandballContext
}
class KeeperResolver {
  +resolveSave(gk, ball, rng) SaveOutcome
  +resolveClaim(gk, ball, rng) SaveOutcome
  +resolvePunch(gk, ball, rng)
  +resolvePenalty(taker, gk, aim, dive, context, rng) PenaltyOutcome
}
class SaveOutcome {
  <<enumeration>>
  CAUGHT
  PARRIED
  BEATEN
}
class ShotOutcome {
  <<enumeration>>
  GOAL
  SAVED
  BLOCKED
  OFF_TARGET
  POST
}
class DuelOutcome {
  <<enumeration>>
  ATTACKER_WINS
  DEFENDER_WINS_BALL
  BALL_LOOSE
  FOUL
}
class Contender {
  +player: PlayerInMatch
  +heightAtContact: float
  +positionAdvantage: float
  +strengthEdge: float
}
class AerialOutcome {
  +winner: PlayerInMatch?
  +contactQuality: float
  +foul: FoulInfo?
}
class FoulInfo {
  +offender: PlayerInMatch
  +victim: PlayerInMatch
  +kind: FoulKind
  +severity: Severity
  +attemptedToPlayBall: bool
  +location: Vec2
}
class Severity {
  <<enumeration>>
  CARELESS
  RECKLESS
  EXCESSIVE_FORCE
}
class FoulKind {
  <<enumeration>>
  PUSH
  CLIMB
  ELBOW
  TRIP
  HIGH_FOOT
  PULL
  PROFESSIONAL
  HANDBALL
}
class XgModel {
  +predict(shot: ShotFeatures) float
}
class ShotFeatures {
  +position: Vec2
  +bodyPart: BodyPart
  +technique: ShotTechnique
  +firstTime: bool
  +ballHeight: float
}
class Steering {
  +desiredVelocity(p, ball) Vec2
  +timeToReach(p, point) float
  -pursueAngled(p, target, side) Vec2
}
class ConditionModel {
  +initialise(p)
  +update(p, dt, state)
  +onAction(p, action)
  +halfTimeRecovery(p)
  -intensityOf(p) Intensity
  -drain(p, intensity, dt)
  -recover(p, dt)
}
class Intensity {
  <<enumeration>>
  WALK
  JOG
  RUN
  SPRINT
}
class InjuryModel {
  +checkNonContact(p, intensity, state, rng) Injury?
  +checkContact(foul, state, rng) Injury?
  +checkAerialClash(contenders, state, rng) Injury?
}
class PlayerInMatch {
  +intent: Action
}

DecisionMaker <|.. OutfieldDecisionMaker
DecisionMaker <|.. GoalkeeperDecisionMaker
OutfieldDecisionMaker --> SpaceEvaluator
SpaceEvaluator --> ThreatModel
SpaceEvaluator --> PitchControl
PitchControl ..> Steering : timeToReach
OutfieldDecisionMaker ..> ThreatModel : cost of losing the ball
OutfieldDecisionMaker ..> PitchControl : spaceBehind
OutfieldDecisionMaker ..> ContactWindow : volley, chest or header band
DecisionMaker ..> Assignments : reads
DecisionMaker ..> Action : creates
PlayerInMatch --> Action : intent, runs stay committed
Action <|-- MoveTo
Action <|-- MakeRun
MakeRun --> RunType
Action <|-- Pass
Action <|-- Cross
Action <|-- Shoot
Action <|-- Header
Action <|-- Control
Action <|-- Dribble
Action <|-- Jockey
Action <|-- Tackle
Action <|-- ProfessionalFoul
ProfessionalFoul --> FoulMethod
OutfieldDecisionMaker ..> MatchContext : cost of a red now
Action <|-- Block
Action <|-- Clear
Action <|-- Press
Action <|-- Retreat
Action <|-- BoxOut
Action <|-- Dive
Action <|-- Claim
Action <|-- Punch
Action <|-- Throw
Action <|-- ThrowIn
Cross --> Swing
Action <|-- Kick
Action <|-- DropToFeet
Throw --> ThrowStyle
Kick --> KickStyle
Cross --> Delivery
Shoot --> ShotTechnique
Header --> HeaderKind
Control --> BodyPart
Dribble --> DribbleMove
Tackle --> TackleKind
ActionResolver *-- KickResolver
ActionResolver *-- ContestResolver
ActionResolver *-- KeeperResolver
KeeperResolver ..> SaveOutcome : returns
KickResolver ..> KickOutcome : returns
KickResolver --> XgModel : on Shoot
ContestResolver --> XgModel : on Header
XgModel ..> ShotFeatures
ContestResolver ..> DuelOutcome
ContestResolver *-- Contender : builds per player
ContestResolver ..> AerialOutcome
AerialOutcome *-- "0..1" FoulInfo
FoulInfo --> FoulKind
FoulInfo --> Severity
Steering ..> PlayerInMatch : intent, facing, condition
PoseModel ..> PlayerInMatch : sets armPose from action
ConditionModel ..> PlayerInMatch : condition, sprintEnergy
ConditionModel ..> Intensity
ConditionModel ..> Action : action costs
ConditionModel ..> InjuryModel : hard sprints when tired
ContestResolver ..> InjuryModel : fouls, aerial clashes
DecisionMaker ..> PlayerInMatch : slower reactions when lapsed
```

---

## 4. Attributes

```mermaid
classDiagram
direction TB
class Player {
  +id: int
  +name: str
  +heightCm: int
  +age: int
  +matchFitness: float
  +preferredFoot: Foot
  +weakFoot: int
  +attributes: Attributes
  +traits: List~Trait~
  +positionRatings: Map~Position, int~
}
class Foot {
  <<enumeration>>
  LEFT
  RIGHT
}
class Attributes {
  +technical: Technical
  +mental: Mental
  +physical: Physical
  +goalkeeping: Goalkeeping
  +hidden: Hidden
  +get(name) int
}
class Technical {
  +passing
  +crossing
  +finishing
  +dribbling
  +firstTouch
  +heading
  +tackling
  +marking
  +technique
  +penaltyTaking
  +corners
  +freeKickTaking
  +longThrows
}
class Mental {
  +decisions
  +vision
  +anticipation
  +composure
  +offTheBall
  +positioning
  +bravery
  +flair
  +aggression
  +concentration
  +teamwork
  +workRate
}
class Physical {
  +pace
  +acceleration
  +agility
  +balance
  +strength
  +stamina
  +jumpingReach
  +naturalFitness
}
class Goalkeeping {
  +reflexes
  +handling
  +oneOnOnes
  +aerialReach
  +kicking
  +throwing
}
class Hidden {
  +consistency
  +importantMatches
  +dirtiness
  +injuryProneness
}
class ActionType {
  <<enumeration>>
  SHORT_PASS
  PROGRESSIVE_PASS
  LONG_PASS
  THROUGH_BALL
  CROSS
  SHOOT
  DRIBBLE
  CLEAR
  HOLD
}
class Trait {
  +name: str
  +biases: Map~ActionType, float~
}
class AttributeModel {
  +effective(p, attr, state) float
  +fatigueFactor(p, group) float
  +topSpeed(p) float
  +acceleration(p) float
  +braking(p) float
  +drainFactor(p) float
  +recoveryFactor(p) float
  +lapseChance(p, state) float
  +successShift(value) float
  +errorSpread(value) float
  +optionTemperature(p, state) float
  +reactionTime(p, state) float
  +jumpTimingError(p, state) float
  +runWillingness(p, state) float
  +jobAdherence(p, state) float
  +rollMatchForm(p, rng) float
  -pressureOn(p, state) float
  -familiarity(p) float
  -injuryFactor(p, group) float
  +armDiscipline(p, state) float
  +situationalPressure(p, context) float
}
class AttributeGroup {
  <<enumeration>>
  PHYSICAL
  TECHNICAL
  MENTAL
}
class PlayerInMatch {
  +condition: float
  +sprintEnergy: float
  +matchForm: float
  +lapsedUntil: int
}
class OutfieldDecisionMaker
class GoalkeeperDecisionMaker
class KickResolver
class ContestResolver
class KeeperResolver
class Steering
class ConditionModel

Player --> Foot
Player *-- Attributes
Player o-- "0..*" Trait
Trait --> ActionType
Attributes *-- Technical
Attributes *-- Mental
Attributes *-- Physical
Attributes *-- Goalkeeping
Attributes *-- Hidden
PlayerInMatch --> Player
AttributeModel ..> Attributes : base values
AttributeModel ..> PlayerInMatch : condition, sprintEnergy, form
AttributeModel ..> AttributeGroup : one fatigue curve per group
AttributeModel ..> Player : positionRatings
OutfieldDecisionMaker ..> AttributeModel : vision, temperature
OutfieldDecisionMaker ..> Trait : score biases
GoalkeeperDecisionMaker ..> AttributeModel
KickResolver ..> AttributeModel : errorSpread
KickResolver ..> Player : weak foot
ContestResolver ..> AttributeModel : successShift, jump timing
KeeperResolver ..> AttributeModel : successShift
Steering ..> AttributeModel : pace, acceleration
ConditionModel ..> AttributeModel : stamina
```

**Scale:** every attribute, and `weakFoot`, is a whole number from 1 (worst) to 20 (best).

**Which attributes affect which step**

| Step | Attributes | What they change |
|---|---|---|
| Which options he sees | Vision, Anticipation | How many options are generated, how far ahead he reads play |
| Which option he picks | Decisions, Composure, Flair | How reliably he picks the best score; Flair biases toward risk |
| Off-ball positioning | Off the Ball, Positioning, Anticipation | Quality of the spot, how early he moves |
| Willingness and discipline | Work Rate, Teamwork | How often he makes demanding runs (especially when tired), how reliably he takes his assigned job |
| Kick accuracy | Passing, Crossing, Finishing, Technique, weak foot | Size of random error, multiplied by strike difficulty |
| Ball control | First Touch, Technique | Whether `Control` keeps the ball, given ball speed and pressure |
| Ground duels | Dribbling, Agility, Balance vs Tackling, Marking, Anticipation | Who wins `resolveDuel()` |
| Aerial contests | Height, Jumping Reach, Heading, Strength, Bravery, Anticipation | Height at contact, jump timing, win chance |
| Movement | Pace, Acceleration, Agility | Top speed and how fast he gets there |
| Fatigue | Stamina, Natural Fitness | How fast condition and sprint energy drop and recover |
| Concentration | Concentration (with condition and match minute) | Chance of a lapse: late reactions, lost marker, line stepping late |
| Fouling | Aggression, Dirtiness, Tackling, Decisions | Willingness to slide in or commit a professional foul, and how often tackles become fouls |
| Injury risk | Injury Proneness, Natural Fitness, age (with condition) | Chance of an injury on hard sprints, fouls and aerial clashes |
| Arm discipline | Decisions, Positioning | Chance of keeping arms tucked when blocking, so fewer handballs |
| Penalties | Penalty Taking, Technique, Composure, Important Matches; keeper Reflexes | Shot error from the spot under situational pressure, and save chance when the keeper guesses right |
| Set pieces | Corners, Free Kick Taking, Long Throws, Technique | Delivery accuracy from corners and wide free kicks, direct free-kick error, throw-in range |
| Keeper distribution | Kicking, Throwing, Passing, Decisions | Range and accuracy of throws, punts and kicks, and choosing the right target |
| Keeper actions | Reflexes, Handling, One on Ones, Aerial Reach | Save, catch or parry chances |
| Everything | Consistency, Important Matches | Today's form and big-game modifier |

**Fatigue curves by attribute group** (`AttributeModel.fatigueFactor`)

| Group | Follows | Shape |
|---|---|---|
| Physical | `min(condition, sprintEnergy)` | Drops closely with energy: legs go first |
| Technical | `condition` | Gentle: about 90% at 55% condition |
| Mental | `condition` | Flat above 60% condition, then drops sharply: late-game mistakes |

---

## 5. Tactics and formations

```mermaid
classDiagram
direction TB
class Team {
  +tactic: Tactic
}
class Tactic {
  +inPossessionShape: Formation
  +outOfPossessionShape: Formation
  +mentality: float
  +width: float
  +compactness: float
  +defensiveLine: float
  +ballShiftX: float
  +ballShiftY: float
  +lineOfEngagement: DefensiveBlock
  +pressingIntensity: float
  +pressTriggers: Set~PressTrigger~
  +restDefence: int
  +onBallWon: WinReaction
  +onBallLost: LossReaction
  +counterPressSeconds: float
  +keeperDistribution: KeeperDistribution
  +markingScheme: MarkingScheme
  +offsideTrap: bool
  +boxRuns: Map~Player, BoxRun~
  +setPieceTakers: Map~RestartKey, List~Player~~
  +setPiecePlans: Map~RestartType, List~SetPiecePlan~~
  +goalKickStyle: GoalKickStyle
  +takerFor(restart, onPitch) Player
  +planFor(restart) SetPiecePlan
  +anchorFor(p, state) Vec2
}
class Formation {
  +name: str
  +slots: List~FormationSlot~
}
class FormationSlot {
  +id: int
  +position: Position
  +baseInPossession: Vec2
  +baseOutOfPossession: Vec2
}
class Position {
  <<enumeration>>
  GK
  CB
  FB
  DM
  CM
  AM
  W
  ST
}
class MarkingScheme {
  <<enumeration>>
  ZONAL
  MAN
  MIXED
}
class DefensiveBlock {
  <<enumeration>>
  LOW
  MID
  HIGH
}
class PressTrigger {
  <<enumeration>>
  BACK_TO_GOAL
  POOR_TOUCH
  TOUCHLINE
  BACK_PASS
  SLOW_PASS
}
class Role {
  +name: str
  +optionWeights: Map~ActionType, float~
  +freedomRadius: float
  +runTendencies: Map~RunType, float~
  +pressEagerness: float
  +markingTightness: float
  +restDefencePriority: float
}
class LineupSlot {
  +player: Player
  +formationSlot: FormationSlot
  +role: Role
}
class TeamCoordinator {
  +assign(team, state) Assignments
  +detectTriggers(state) Set~PressTrigger~
  -assignAttackingJobs(team, state)
  -reserveZones(team, state)
  -assignTransitionJobs(team, state)
  +applyDistributionPlan(team, state)
  +reshape(team, state)
  -pickPresser(team, state) PlayerInMatch
  -setLineHeight(team, state) float
  -pickAerialChallenger(team, window, state)
}
class Zone {
  +centre: Vec2
  +radius: float
}
class Assignments {
  +pressActive: bool
  +presser: PlayerInMatch?
  +cover: PlayerInMatch?
  +lineHeight: float
  +ballChaser: PlayerInMatch?
  +aerialChallenger: PlayerInMatch?
  +secondBallCover: PlayerInMatch?
  +showForBall: PlayerInMatch?
  +runnerInBehind: PlayerInMatch?
  +carrierSupport: PlayerInMatch?
  +counterRunners: List~PlayerInMatch~
  +counterPressers: List~PlayerInMatch~
  +restDefenders: List~PlayerInMatch~
  +reservedZones: Map~PlayerInMatch, Zone~
  +markers: Map~PlayerInMatch, PlayerInMatch~
  +zones: Map~PlayerInMatch, Zone~
}
class Physics {
  +contactWindow(ball, minHeight, maxHeight) ContactWindow
}
class GoalkeeperDecisionMaker {
  +shouldClaim(ball, state) bool
}
class PitchControl {
  +arrivalTime(p, spot) float
}
class OutfieldDecisionMaker
class SpaceEvaluator

Team --> Tactic
Tactic --> DefensiveBlock
Tactic --> PressTrigger
TeamCoordinator ..> PitchControl : who gets there first
Tactic --> "2" Formation : in / out of possession
Formation *-- "11" FormationSlot
FormationSlot --> Position
Tactic --> MarkingScheme
LineupSlot --> FormationSlot
LineupSlot --> Role
TeamCoordinator ..> Tactic : marking, block, triggers, line, rest defence
TeamCoordinator ..> Role : restDefencePriority
TeamCoordinator ..> SpaceEvaluator : best zones for runners
TeamCoordinator ..> Physics : contactWindow
TeamCoordinator ..> GoalkeeperDecisionMaker : keeper priority
TeamCoordinator ..> Assignments : produces
OutfieldDecisionMaker ..> Assignments : reads
OutfieldDecisionMaker ..> Role : option weights
OutfieldDecisionMaker ..> Tactic : anchorFor
SpaceEvaluator ..> Role : freedom radius
```

**Anchor pipeline** (`Tactic.anchorFor`): base spot for the current phase → scale by width and compactness → apply the player's width and depth offsets from `EffectiveSettings` → shift toward the ball → clamp to the defensive line → flip for attacking direction.

---

## 6. Player instructions

```mermaid
classDiagram
direction TB
class Tactic {
  +mentality: float
  +width: float
  +pressingIntensity: float
  +markingScheme: MarkingScheme
  +anchorFor(p, state) Vec2
}
class Role {
  +name: str
  +optionWeights: Map~ActionType, float~
  +freedomRadius: float
  +runTendencies: Map~RunType, float~
  +pressEagerness: float
}
class LineupSlot {
  +player: Player
  +formationSlot: FormationSlot
  +role: Role
  +instructions: PlayerInstructions
}
class PlayerInstructions {
  +pressing: PressLevel?
  +tackling: TackleStyle?
  +markTarget: PlayerId?
  +markTighter: bool?
  +width: WidthPref?
  +freedom: FreedomPref?
  +forwardRuns: Frequency?
  +passingRisk: Frequency?
  +shooting: Frequency?
  +dribbling: Frequency?
  +crossing: Frequency?
  +crossDelivery: Delivery?
}
class PressLevel {
  <<enumeration>>
  NEVER
  LESS
  MORE
}
class TackleStyle {
  <<enumeration>>
  STAY_ON_FEET
  TACKLE_HARDER
}
class WidthPref {
  <<enumeration>>
  NARROWER
  WIDER
}
class FreedomPref {
  <<enumeration>>
  HOLD_POSITION
  ROAM
}
class Frequency {
  <<enumeration>>
  LESS
  MORE
}
class Trait {
  +biases: Map~ActionType, float~
}
class InstructionResolver {
  +effectiveSettings(slot, tactic) EffectiveSettings
}
class EffectiveSettings {
  +pressEagerness: float
  +canBePresser: bool
  +tackleAggression: float
  +manMark: PlayerId?
  +markTightness: float
  +widthOffset: float
  +depthOffset: float
  +freedomRadius: float
  +runTendencies: Map~RunType, float~
  +optionWeights: Map~ActionType, float~
  +preferredDelivery: Delivery?
}
class InstructionValidator {
  +validate(slot, tactic) List~ValidationIssue~
}
class ValidationIssue {
  +severity
  +message: str
}
class ManagerCommand {
  <<abstract>>
  +tick: int
  +team: Team
}
class InstructionChange {
  +slot: LineupSlot
  +change: PlayerInstructions
}
class MatchEngine {
  -commandQueue: List~ManagerCommand~
  +submit(command)
  -applyCommands(tick)
}
class PlayerInMatch {
  +slot: LineupSlot
  +settings: EffectiveSettings
}
class OutfieldDecisionMaker
class SpaceEvaluator
class TeamCoordinator
class EventLog

LineupSlot --> Role
LineupSlot *-- PlayerInstructions
PlayerInstructions --> PressLevel
PlayerInstructions --> TackleStyle
PlayerInstructions --> WidthPref
PlayerInstructions --> FreedomPref
PlayerInstructions --> Frequency
InstructionResolver ..> Tactic : 1 team defaults
InstructionResolver ..> Role : 2 role overrides
InstructionResolver ..> PlayerInstructions : 3 player overrides
InstructionResolver ..> EffectiveSettings : produces
InstructionValidator ..> PlayerInstructions : checks conflicts
InstructionValidator ..> ValidationIssue : returns
PlayerInMatch *-- EffectiveSettings
MatchEngine *-- "0..*" ManagerCommand
ManagerCommand <|-- InstructionChange
InstructionChange --> PlayerInstructions
MatchEngine ..> InstructionResolver : at kick-off and on change
MatchEngine ..> EventLog : INSTRUCTION_CHANGED
OutfieldDecisionMaker ..> EffectiveSettings : option weights, tackling
OutfieldDecisionMaker ..> Trait : habits still nudge choices
SpaceEvaluator ..> EffectiveSettings : freedom radius
Tactic ..> EffectiveSettings : width and depth offsets
TeamCoordinator ..> EffectiveSettings : canBePresser, manMark
```

**Precedence:** team tactic → role → player instructions. Each layer only overrides what it sets; an empty instruction inherits. Traits are habits that nudge choices on top, and an instruction can push against them.

| Category | Instructions | What they change |
|---|---|---|
| Pressing | Press more, press less, never press | `pressEagerness`, `canBePresser` |
| Tackling | Stay on feet, tackle harder | Standing vs sliding choice, foul risk |
| Marking | Mark a specific opponent, mark tighter | `manMark` overrides zonal marking for him |
| Width | Stay wider, sit narrower | `widthOffset` on his anchor |
| Freedom | Hold position, roam from position | `freedomRadius` |
| Runs | Get further forward, stay back | Run tendencies, `depthOffset` |
| Passing | Shorter, more direct, more risk | Pass option weights |
| Shooting | Shoot more or less often | Shot option weight |
| Dribbling | Dribble more or less | Dribble option weight |
| Crossing | Cross more or less, delivery type | Cross weight, `preferredDelivery` |

---

## 7. In-match management

```mermaid
classDiagram
direction TB
class MatchState {
  +teams: Map~Team, TeamInMatch~
  +status: PlayStatus
  +players() List~PlayerInMatch~
}
class TeamInMatch {
  +team: Team
  +tactic: Tactic
  +onPitch: List~PlayerInMatch~
  +bench: List~Player~
  +subbedOff: Set~Player~
  +sentOff: Set~Player~
  +subsUsed: int
  +windowsUsed: int
  +activeCount() int
}
class ManagerCommand {
  <<abstract>>
  +tick: int
  +team: Team
}
class InstructionChange {
  +slot: LineupSlot
  +change: PlayerInstructions
}
class Substitution {
  +outgoing: PlayerInMatch
  +incoming: Player
  +newRole: Role?
  +newSlot: FormationSlot?
  +reason: SubReason
}
class TacticChange {
  +newTactic: Tactic
}
class SubstitutionRules {
  +maxSubs: int
  +maxWindows: int
  +halfTimeIsFreeWindow: bool
  +concussionSubsAllowed: int
  +validate(sub, teamInMatch, state) ValidationIssue?
}
class MatchEngine {
  -commandQueue: List~ManagerCommand~
  +submit(command)
  -applyCommands(tick)
  -applySubstitution(sub)
}
class Referee {
  -pendingSubs: List~Substitution~
  +queueSubstitution(sub)
  +performPendingSubs(state, log)
  +addStoppage(seconds)
}
class ManagerAI {
  +intervalTicks: int
  +evaluate(teamInMatch, context, state) List~ManagerCommand~
  -tiredPlayers(teamInMatch) List~PlayerInMatch~
  -cardRisks(teamInMatch) List~PlayerInMatch~
  -injuredPlayers(teamInMatch) List~PlayerInMatch~
  -gameStatePlan(context) TacticChange?
}
class MatchContext {
  +minutesRemaining: float
  +scoreDiff(team) int
}
class Tactic {
  +setPieceTakers: Map~RestartKey, List~Player~~
  +takerFor(restart, onPitch) Player
}
class TeamCoordinator {
  +reshape(team, state)
}
class ConditionModel {
  +initialise(p)
}
class AttributeModel {
  +rollMatchForm(p, rng) float
}
class InstructionResolver {
  +effectiveSettings(slot, tactic) EffectiveSettings
}
class PlayerInMatch {
  +player: Player
  +slot: LineupSlot
  +condition: float
  +bookings: int
}
class MatchStats {
  +minutesPlayed: Map~Player, float~
}

MatchState *-- "2" TeamInMatch
TeamInMatch o-- PlayerInMatch : onPitch
TeamInMatch --> Tactic : current
ManagerCommand <|-- InstructionChange
ManagerCommand <|-- Substitution
ManagerCommand <|-- TacticChange
MatchEngine *-- "0..*" ManagerCommand
MatchEngine ..> SubstitutionRules : validates subs
SubstitutionRules ..> TeamInMatch : subs and windows used
MatchEngine ..> Referee : queue sub until dead ball
Referee ..> MatchEngine : applySubstitution
MatchEngine ..> ConditionModel : new player's condition
MatchEngine ..> AttributeModel : new player's form
MatchEngine ..> InstructionResolver : new player's settings
MatchEngine ..> TeamCoordinator : reshape on tactic change
ManagerAI ..> MatchContext : chasing or protecting
ManagerAI ..> TeamInMatch : condition, bookings, bench
ManagerAI ..> ManagerCommand : creates, same queue
TeamCoordinator ..> Tactic : takerFor
Referee ..> MatchStats : SUBSTITUTION events give minutes played
```

**Substitution rules (current laws):** 5 substitutions in 3 windows; half time doesn't count as a window; several subs at one stoppage count as one window; subbed-off players can't return; a sent-off player can't be replaced. Subs are queued and made at the next dead ball, adding about 30 seconds of stoppage time.

---

## 8. Injuries

```mermaid
classDiagram
direction TB
class InjuryModel {
  +checkNonContact(p, intensity, state, rng) Injury?
  +checkContact(foul, state, rng) Injury?
  +checkAerialClash(contenders, state, rng) Injury?
  -baseRisk(p, state) float
  -rollInjury(p, kind, rng) Injury
}
class Injury {
  +type: InjuryType
  +severity: InjurySeverity
  +impairment: float
  +mustLeave: bool
  +concussion: bool
  +estimatedDaysOut: int
}
class InjuryType {
  <<enumeration>>
  KNOCK
  HAMSTRING
  ANKLE
  KNEE
  HEAD
}
class InjurySeverity {
  <<enumeration>>
  KNOCK
  MINOR
  MAJOR
}
class Player {
  +age: int
  +attributes: Attributes
}
class Physical {
  +naturalFitness
}
class Hidden {
  +injuryProneness
}
class PlayerInMatch {
  +status: PlayerStatus
  +condition: float
  +injury: Injury?
  +treatmentUntil: int
}
class PlayerStatus {
  <<enumeration>>
  ON_PITCH
  OFF_FOR_TREATMENT
  SUBBED_OFF
  SENT_OFF
}
class ConditionModel {
  +update(p, dt, state)
}
class ContestResolver {
  +resolveDuel(att, def, state, rng) DuelOutcome
  +resolveAerialContest(contenders, ball, state, rng) AerialOutcome
}
class FoulInfo {
  +severity: Severity
  +approachAngle: float
}
class AttributeModel {
  +effective(p, attr, state) float
  -injuryFactor(p, group) float
}
class SeededRng
class Referee {
  +stopForInjury(p, state) bool
  +awardDropBall(state)
  +permitReturn(p, state)
  +addStoppage(seconds)
}
class TeamInMatch {
  +onPitch: List~PlayerInMatch~
  +activeCount() int
}
class Substitution {
  +reason: SubReason
}
class SubReason {
  <<enumeration>>
  TACTICAL
  INJURY
  CONCUSSION
}
class SubstitutionRules {
  +concussionSubsAllowed: int
}
class ManagerAI {
  -injuredPlayers(teamInMatch) List~PlayerInMatch~
}
class MatchResult {
  +injuries: List~InjuryRecord~
}
class InjuryRecord {
  +player: Player
  +injury: Injury
  +minute: int
}

ConditionModel ..> InjuryModel : hard sprints when tired
ContestResolver ..> InjuryModel : fouls, aerial clashes
InjuryModel ..> FoulInfo : severity, angle
InjuryModel ..> Hidden : injuryProneness
InjuryModel ..> Physical : naturalFitness
InjuryModel ..> Player : age
InjuryModel ..> PlayerInMatch : condition
InjuryModel ..> SeededRng
InjuryModel ..> Injury : returns
Injury --> InjuryType
Injury --> InjurySeverity
PlayerInMatch *-- "0..1" Injury
PlayerInMatch --> PlayerStatus
AttributeModel ..> Injury : impairment, mostly physical
Referee ..> Injury : serious or head stops play
Referee ..> PlayerInMatch : off for treatment, return
TeamInMatch o-- PlayerInMatch : counts ON_PITCH only
ManagerAI ..> Injury : sub major, judge minor
ManagerAI ..> Substitution : reason INJURY
Substitution --> SubReason
SubstitutionRules ..> SubReason : extra concussion subs
MatchResult *-- "0..*" InjuryRecord
InjuryRecord --> Injury
```

**Injury rules**

- Risk is checked on hard sprints (from `ConditionModel`), fouls and duels, and aerial clashes (from `ContestResolver`). It rises with low condition, Injury Proneness and age, falls with Natural Fitness, and for contact injuries scales with foul severity and tackles from behind.
- Most injuries are knocks the player plays through; minor strains cut his physical attributes heavily; major injuries force him off.
- The referee stops play at once for a serious or head injury; otherwise at the next stoppage. Play restarts with a `DROP_BALL` to the team that last touched the ball (to the keeper inside his own box). A treated player leaves the pitch and returns at a later stoppage with the referee's permission; his team plays with one fewer while he's off.
- Concussion substitutes are extra, and only in competitions that use them.

---

## 9. Handball

```mermaid
classDiagram
direction TB
class PlayerInMatch {
  +position: Vec2
  +facing: float
  +armPose: ArmPose
  +intent: Action
}
class ArmPose {
  <<enumeration>>
  TUCKED
  NATURAL
  RAISED
  EXTENDED
  SUPPORTING
}
class PoseModel {
  +armPoseFor(p, action, state, rng) ArmPose
}
class AttributeModel {
  +armDiscipline(p, state) float
}
class Physics {
  +bodyContactPart(ball, p) BodyPart
}
class BodyPart {
  <<enumeration>>
  FOOT
  THIGH
  CHEST
  HEAD
  ARM
}
class Ball {
  +lastTouchedBy: PlayerInMatch?
  +lastPlayType: PlayType
}
class PlayType {
  <<enumeration>>
  DELIBERATE_KICK
  THROW_IN
  HEADER
  DEFLECTION
}
class ContestResolver {
  +resolveTouch(p, ball, control, state, rng)
  -buildHandballContext(p, ball, state) HandballContext
}
class HandballContext {
  +player: PlayerInMatch
  +armPose: ArmPose
  +deliberate: bool
  +deflectedOffOwnBody: bool
  +reactionTime: float
  +isKeeperInOwnBox: bool
  +ballLastPlayType: PlayType
  +inPenaltyArea: bool
  +dogso: DogsoFactors
}
class Referee {
  +accuracy: float
  -recentAttackerHandball: HandballMemory?
  +judgeHandball(ctx) RefereeDecision
  +check(state, log)
}
class HandballMemory {
  +player: PlayerInMatch
  +team: Team
  +tick: int
}
class RefereeDecision {
  +restart: RestartType
  +card: CardType
  +reason: str
}
class GoalkeeperDecisionMaker {
  +decide(p, state, rng) Action
  -canHandle(ball, state) bool
}
class ProfessionalFoul {
  +target: PlayerInMatch?
  +method: FoulMethod
}
class FoulMethod {
  <<enumeration>>
  PULL_BACK
  TRIP
  BODY_CHECK
  HANDBALL
}
class MatchContext {
  +costOfManDown(team) float
}

PoseModel ..> PlayerInMatch : sets armPose from action
PoseModel ..> AttributeModel : armDiscipline
PlayerInMatch --> ArmPose
Physics ..> PlayerInMatch : height, facing, armPose
Physics ..> BodyPart : returns
Ball --> PlayType
ContestResolver ..> Physics : what did it hit
ContestResolver ..> HandballContext : builds on ARM contact
HandballContext --> ArmPose
HandballContext --> PlayType
ContestResolver ..> Referee : judgeHandball
Referee ..> HandballContext : judges
Referee ..> RefereeDecision : returns
Referee *-- "0..1" HandballMemory : disallow goal straight after
GoalkeeperDecisionMaker ..> Ball : back-pass rule
ProfessionalFoul --> FoulMethod
ProfessionalFoul ..> MatchContext : red card cost
```

**Arm pose by action:** running → natural; jumping or heading → raised; blocking → extended, unless arm discipline (Decisions, Positioning) keeps them tucked; sliding → supporting.

**Handball rules** (`Referee.judgeHandball`)

- An offence if the player deliberately handles the ball, or his arm makes his body unnaturally bigger (raised or extended).
- Usually not an offence if the ball deflects off his own body onto his arm, comes from very close with no time to react, or hits an arm supporting a fall.
- A goal scored by an attacker straight after an accidental handball is disallowed (`HandballMemory`).
- A goalkeeper may handle in his own box, except from a teammate's deliberate kick or throw-in (back-pass rule): that's an indirect free kick.
- Sanctions reuse `RefereeDecision`: direct free kick or penalty; a yellow for stopping a promising attack; a red for a deliberate handball that denies a goal or a clear chance. `Referee.accuracy` means some calls are wrong.

---

## 10. Penalties and shootouts

```mermaid
classDiagram
direction TB
class MatchSetup {
  +rules: CompetitionRules
  +seed: int
}
class CompetitionRules {
  +allowDraw: bool
  +extraTime: bool
  +shootout: bool
  +concussionSubsAllowed: int
}
class Period {
  <<enumeration>>
  FIRST_HALF
  SECOND_HALF
  EXTRA_TIME_FIRST
  EXTRA_TIME_SECOND
  PENALTY_SHOOTOUT
  FULL_TIME
}
class ShootoutState {
  +order: Map~Team, List~Player~~
  +kicksTaken: Map~Team, int~
  +scored: Map~Team, int~
  +suddenDeath: bool
  +nextKick() Tuple~Team, Player~
  +isDecided() bool
}
class Pitch {
  +penaltySpot: Map~Team, Vec2~
  +penaltyArc
}
class Tactic {
  +takerFor(restart, onPitch) Player
}
class OutfieldDecisionMaker {
  +choosePenaltyAim(taker, gk, context, rng) PenaltyAim
}
class GoalkeeperDecisionMaker {
  +choosePenaltyDive(gk, taker, context, rng) PenaltyDive
}
class PenaltyAim {
  +side: Side
  +height: Height
  +style: AimStyle
}
class AimStyle {
  <<enumeration>>
  PLACED
  POWER
  WAIT_FOR_KEEPER
}
class PenaltyDive {
  +side: Side
  +early: bool
}
class KeeperResolver {
  +resolvePenalty(taker, gk, aim, dive, context, rng) PenaltyOutcome
}
class PenaltyOutcome {
  <<enumeration>>
  GOAL
  SAVED
  SAVED_LIVE
  MISSED
  POST
}
class AttributeModel {
  +situationalPressure(p, context) float
  +errorSpread(value) float
}
class MatchContext {
  +isShootout: bool
  +importance: float
  +minutesRemaining: float
}
class Technical {
  +finishing
  +technique
  +penaltyTaking
}
class Referee {
  +checkPenaltyInfringements(state, outcome) PenaltyRuling
}
class PenaltyRuling {
  +retake: bool
  +caution: PlayerInMatch?
  +reason: str
}
class XgModel {
  +predict(shot) float
}
class MatchResult {
  +shootout: ShootoutResult?
}
class ShootoutResult {
  +kicks: List~PenaltyKickRecord~
  +winner: Team
}

MatchSetup *-- CompetitionRules
CompetitionRules ..> Period : extra time, shootout
ShootoutState ..> Period : PENALTY_SHOOTOUT
OutfieldDecisionMaker ..> Tactic : takerFor
OutfieldDecisionMaker ..> PenaltyAim : chooses
PenaltyAim --> AimStyle
GoalkeeperDecisionMaker ..> PenaltyDive : chooses at the same time
KeeperResolver ..> PenaltyAim
KeeperResolver ..> PenaltyDive
KeeperResolver ..> AttributeModel : error, reflexes
KeeperResolver ..> PenaltyOutcome : returns
AttributeModel ..> MatchContext : shootout, late, importance
AttributeModel ..> Technical : penaltyTaking
Referee ..> Pitch : spot, arc, box
Referee ..> PenaltyRuling : retake or caution
ShootoutState ..> KeeperResolver : no rebounds
MatchResult *-- "0..1" ShootoutResult
```

**The guessing game.** Taker and keeper choose at the same time from weighted tendencies, using the seeded RNG; neither sees the other's choice.

| Keeper's choice compared with the shot | What happens |
|---|---|
| Wrong way | Goal, unless the shot misses the target |
| Right way, shot well placed in the corner | Save possible but hard: Reflexes against placement |
| Right way, shot poorly placed | Very likely saved |
| Stays in the middle, shot down the middle | Easy save |

**Rules**

- Everyone except taker and keeper outside the box and arc, behind the ball; the keeper on his line until the kick.
- Keeper off his line early and saves → retake; attackers encroach and it goes in → retake; defenders encroach and it doesn't go in → retake; taker stops at the end of his run-up → caution.
- In open play a save or a shot off the post is live; in a shootout there are no rebounds. The taker can't touch the ball again until another player has.
- Penalties are logged with `technique = PENALTY` and about 0.76 xG.
- Knockout matches (`CompetitionRules`): level after 90 minutes → extra time (two halves) if enabled → shootout if enabled. Shootouts are five kicks each, then sudden death, taken only by players on the pitch at the end.

---

## 11. Set pieces and restarts

```mermaid
classDiagram
direction TB
class Tactic {
  +setPiecePlans: Map~RestartType, List~SetPiecePlan~~
  +setPieceTakers: Map~RestartKey, List~Player~~
  +goalKickStyle: GoalKickStyle
  +planFor(restart) SetPiecePlan
  +takerFor(restart, onPitch) Player
}
class SetPiecePlan {
  +restartType: RestartType
  +zone: PitchZone
  +attacking: List~SetPieceAssignment~
  +delivery: DeliveryPlan
  +defending: DefensiveScheme
}
class SetPieceAssignment {
  +slot: FormationSlot
  +job: SetPieceJob
  +spot: Vec2
}
class SetPieceJob {
  <<enumeration>>
  NEAR_POST_RUN
  FAR_POST_RUN
  PENALTY_SPOT_RUN
  BLOCKER
  EDGE_OF_BOX
  SHORT_OPTION
  STAY_BACK
  DECOY
}
class DeliveryPlan {
  +swing: Swing
  +delivery: Delivery
  +targetZone: Vec2
  +shortOption: bool
}
class Swing {
  <<enumeration>>
  INSWING
  OUTSWING
}
class DefensiveScheme {
  +marking: MarkingScheme
  +postGuards: int
  +stayUp: int
  +maxWallSize: int
}
class GoalKickStyle {
  <<enumeration>>
  SHORT
  MIXED
  LONG
}
class Restart {
  +type: RestartType
  +team: Team
  +position: Vec2
  +phase: RestartPhase
  +quickAllowed: bool
}
class RestartPhase {
  <<enumeration>>
  PREPARING
  READY
  RUN_UP
  TAKEN
}
class TeamCoordinator {
  +applySetPiecePlan(team, restart, state)
}
class WallBuilder {
  +build(restart, state) Wall
}
class Wall {
  +players: List~PlayerInMatch~
  +position: Vec2
}
class GoalkeeperDecisionMaker {
  +positionForWall(wall, restart) Vec2
}
class Referee {
  -indirectPending: bool
  +isRestartReady(state) bool
  +allowQuickRestart(state) bool
  +enforceDistances(state)
  +judgeThrowIn(throw) bool
  +goalCounts(state) bool
}
class Action {
  <<abstract>>
}
class ThrowIn {
  +target: Vec2
  +long: bool
}
class Cross {
  +targetZone: Vec2
  +delivery: Delivery
  +swing: Swing
}
class Shoot {
  +technique: ShotTechnique
}
class Technical {
  +corners
  +freeKickTaking
  +longThrows
}
class Pitch {
  +cornerArcs
  +goalAreas
}
class MatchEvent {
  +fromSetPiece: RestartType?
}

Tactic *-- "0..*" SetPiecePlan
Tactic --> GoalKickStyle
SetPiecePlan *-- "0..*" SetPieceAssignment
SetPieceAssignment --> SetPieceJob
SetPiecePlan *-- DeliveryPlan
SetPiecePlan *-- DefensiveScheme
DeliveryPlan --> Swing
Restart --> RestartPhase
TeamCoordinator ..> Tactic : planFor
TeamCoordinator ..> Restart : phase, run-up timing
TeamCoordinator ..> WallBuilder : defending free kicks
WallBuilder ..> DefensiveScheme : maxWallSize
WallBuilder ..> Wall : builds
GoalkeeperDecisionMaker ..> Wall : covers the other side
Referee ..> Restart : quick restart, phase
Referee ..> Wall : 9.15 m and 1 m rules
Referee ..> Pitch : arcs, goal areas
Action <|-- ThrowIn
Action <|-- Cross
Action <|-- Shoot
Cross --> Swing
ThrowIn ..> Technical : longThrows range
Cross ..> Technical : corners
Shoot ..> Technical : freeKickTaking
Referee ..> MatchEvent : tags fromSetPiece
```

**How a restart runs:** `PREPARING` (players move to the spots their `SetPiecePlan` jobs give; the defending team applies its `DefensiveScheme` and, for free kicks, `WallBuilder` forms the wall) → `READY` (`isRestartReady()` confirms legal positions) → `RUN_UP` (attacking runs start, timed to arrive with the delivery) → `TAKEN`. A quick restart skips straight to `TAKEN` if `allowQuickRestart()` permits (not after a card or when a wall was requested).

**Restart rules** (`Referee`)

| Restart | Distances and positions | Special rules |
|---|---|---|
| Corner | Opponents 9.15 m from the ball | No offside directly; can score directly |
| Free kick | Opponents 9.15 m; attackers at least 1 m from a wall of 3+ | Indirect needs a second touch before a goal counts; offside applies |
| Throw-in | Opponents 2 m from the thrower | Both hands, from behind the head, feet on the ground, or a foul throw gives it to the other team; no offside; can't score directly; keeper can't handle a teammate's throw-in |
| Goal kick | Ball in the goal area; opponents outside the penalty area until it's in play | In play once kicked and moving; teammates may receive inside the box; no offside; no own goal directly |

**Taker choices:** corners are taken by side (an in-swinger from the taker's stronger foot); wide free kicks are delivered like corners; central free kicks within shooting range are struck with `technique = FREE_KICK`, curled over or around the wall; deep free kicks and throw-ins usually go short; long throws near the box use the corner plan; goal kicks follow `goalKickStyle` (short build-up, long to the target forward, or mixed depending on the press).

---

## 12. Transitions and counter-attacks

```mermaid
classDiagram
direction TB
class Tactic {
  +onBallWon: WinReaction
  +onBallLost: LossReaction
  +counterPressSeconds: float
  +restDefence: int
}
class WinReaction {
  <<enumeration>>
  COUNTER
  HOLD_SHAPE
  MIXED
}
class LossReaction {
  <<enumeration>>
  COUNTER_PRESS
  REGROUP
  MIXED
}
class TeamInMatch {
  +tactic: Tactic
  +transition: TransitionState?
}
class TransitionState {
  +type: TransitionType
  +startedTick: int
  +maxTicks: int
  +isOver(state) bool
}
class TransitionType {
  <<enumeration>>
  COUNTER_ATTACK
  COUNTER_PRESS
  REGROUP
}
class TransitionEvaluator {
  +counterValue(team, state) float
  +shouldCounter(team, state) bool
  -attackersAhead(team, state) int
  -defendersBehind(team, state) int
}
class PitchControl {
  +control(team, spot) float
  +spaceBehind(p, state) float
}
class TeamCoordinator {
  +assign(team, state) Assignments
  -assignTransitionJobs(team, state)
}
class Assignments {
  +carrierSupport: PlayerInMatch?
  +counterRunners: List~PlayerInMatch~
  +counterPressers: List~PlayerInMatch~
  +restDefenders: List~PlayerInMatch~
}
class OutfieldDecisionMaker {
  +decide(p, state, rng) Action
  -urgencyFactor(option, state) float
}
class AttributeModel {
  +runWillingness(p, state) float
  +effective(p, attr, state) float
}
class PossessionTracker {
  +current: Possession
  +onPossessionChange(state, cause)
}
class Possession {
  +id: int
  +team: Team
  +startTick: int
  +startType: PossessionStart
  +passes: int
  +endReason: str
}
class PossessionStart {
  <<enumeration>>
  BUILD_UP
  COUNTER_ATTACK
  SET_PIECE
  HIGH_TURNOVER
}
class MatchStats {
  +counterAttackGoals: Map~Team, int~
  +fastBreaks: Map~Team, int~
  +highTurnovers: Map~Team, int~
}

Tactic --> WinReaction
Tactic --> LossReaction
TeamInMatch --> Tactic
TeamInMatch *-- "0..1" TransitionState
TransitionState --> TransitionType
TransitionEvaluator ..> PitchControl : space behind their line
TransitionEvaluator ..> Tactic : allowed to counter
TransitionEvaluator ..> TransitionState : starts
TeamCoordinator ..> TransitionState : type decides jobs
TeamCoordinator ..> Assignments : produces
TeamCoordinator ..> AttributeModel : pace, work rate for runners
OutfieldDecisionMaker ..> TransitionState : urgency while open
OutfieldDecisionMaker ..> Assignments : counter jobs
PossessionTracker *-- "0..*" Possession
Possession --> PossessionStart
PossessionTracker ..> TransitionEvaluator : counter starts a possession
MatchStats ..> Possession : counter goals, fast breaks
```

**How a transition works**

- **Ball won:** `TransitionEvaluator.counterValue()` weighs attackers ahead of the ball against defenders behind it, space behind their line, distance to goal and whether the carrier faces forward. If `onBallWon` allows it and the value is high enough, a `COUNTER_ATTACK` transition starts; otherwise the team keeps the ball and builds up.
- **During a counter:** `TeamCoordinator` assigns carrier support, sprinting runners (highest Pace and Work Rate first) and rest defence. `urgencyFactor()` boosts forward passes and carries and penalises sideways or backward options, fading as defenders recover.
- **Ball lost:** `onBallLost` gives either a `COUNTER_PRESS` (the nearest two or three press for `counterPressSeconds` while the rest recover) or a `REGROUP` (everyone drops into shape). A tactical foul to stop the break is still weighed by `MatchContext`.
- **End:** a transition ends when its time runs out, the opponent's defence is set, or the ball goes backwards; play continues as normal build-up or defending.
- **Possessions:** `PossessionTracker` starts a new `Possession` on every change of possession, recording how it started; every event carries its `possessionId`.

---

## 13. Keeper distribution

```mermaid
classDiagram
direction TB
class PlayerInMatch {
  +holdingSince: int?
  +isHoldingBall() bool
}
class Referee {
  +handlingLimitSeconds: float
  -doubleHandleWatch: PlayerInMatch?
  +checkHandlingTime(state, log)
  +onKeeperRelease(gk)
  +isChallengeOnKeeperFoul(state) bool
}
class Goalkeeping {
  +reflexes
  +handling
  +oneOnOnes
  +aerialReach
  +kicking
  +throwing
}
class Tactic {
  +keeperDistribution: KeeperDistribution
  +onBallWon: WinReaction
}
class KeeperDistribution {
  +target: DistributionTarget
  +method: DistributionMethod
  +tempo: DistributionTempo
}
class DistributionTarget {
  <<enumeration>>
  CENTRE_BACKS
  FULL_BACKS
  TARGET_FORWARD
  OVER_DEFENCE
  ANY
}
class DistributionMethod {
  <<enumeration>>
  ROLL_OR_THROW
  SHORT_KICK
  LONG_KICK
  ANY
}
class DistributionTempo {
  <<enumeration>>
  QUICK
  SLOW_DOWN
  ANY
}
class GoalkeeperDecisionMaker {
  +chooseDistribution(gk, state, rng) Action
}
class Action {
  <<abstract>>
}
class Throw {
  +target: Vec2
  +style: ThrowStyle
}
class ThrowStyle {
  <<enumeration>>
  ROLL
  OVERARM
}
class Kick {
  +target: Vec2
  +style: KickStyle
}
class KickStyle {
  <<enumeration>>
  PUNT
  DROP_KICK
  FROM_FEET
}
class DropToFeet
class TransitionEvaluator {
  +counterValue(team, state) float
}
class SpaceEvaluator {
  +receptionValue(spot, receiver, carrier, state) float
}
class MatchContext {
  +minutesRemaining: float
  +scoreDiff(team) int
}
class TeamCoordinator {
  +applyDistributionPlan(team, state)
}
class MatchEvent {
  +passType: PassType?
}
class MatchStats {
  +distributionCompletion: Map~Player, float~
}

Referee ..> PlayerInMatch : 8-second countdown
Tactic *-- KeeperDistribution
KeeperDistribution --> DistributionTarget
KeeperDistribution --> DistributionMethod
KeeperDistribution --> DistributionTempo
GoalkeeperDecisionMaker ..> KeeperDistribution : instructions
GoalkeeperDecisionMaker ..> TransitionEvaluator : quick counter
GoalkeeperDecisionMaker ..> SpaceEvaluator : best receiver
GoalkeeperDecisionMaker ..> MatchContext : slow down within limit
GoalkeeperDecisionMaker ..> Goalkeeping : kicking, throwing range
GoalkeeperDecisionMaker ..> Action : creates
Action <|-- Throw
Action <|-- Kick
Action <|-- DropToFeet
Throw --> ThrowStyle
Kick --> KickStyle
TeamCoordinator ..> PlayerInMatch : keeper holding, not a counter
TeamCoordinator ..> KeeperDistribution : CBs split, FBs wide
MatchStats ..> MatchEvent : distribution completion
```

**Rules**

- **8-second limit** (Laws of the Game from 2025-26): a keeper who controls the ball with his hands for more than eight seconds concedes a corner, taken from the corner area nearest to where he was; the referee shows a visual countdown for the last five seconds.
- While the keeper holds the ball, a challenge on him is a foul. Once he releases it, handling it again before another player touches it is an indirect free kick.
- For a keeper's throw, offside is judged from the moment of release (last point of contact).

**Choosing a distribution:** `chooseDistribution()` scores each target and method using counter value (quick throws are worth more when opponents are committed forward), each teammate's `receptionValue()`, the manager's instructions, the keeper's role (a sweeper keeper takes more risk), his Kicking and Throwing, and `MatchContext` (slowing down is attractive when protecting a lead, always within the 8 seconds). When it isn't a counter, `applyDistributionPlan()` splits the centre backs, pushes the full backs wide and positions the target forward for a punt.

---

## 14. Role catalogue

Like FM26, there are no separate duties: each role includes how attacking or defensive it is. Roles are stored as **data** (for example `roles.yaml`), not classes, so adding or tuning a role never needs code changes.

| Position | Role | What he does | Key profile settings |
|---|---|---|---|
| **GK** | Goalkeeper | Stays on his line, distributes safely | Low freedom, short-pass weight high |
| | Sweeper keeper | Comes off his line, plays out from the back | High claim range, higher freedom, more passing risk |
| **CB** | Central defender | Wins the ball, clears when in doubt | Clearance weight high, low freedom, tight marking |
| | Ball-playing defender | Carries the ball and passes forward | Progressive pass and dribble weights up |
| | Stopper | Steps out to engage forwards early | High press eagerness, steps out of the line |
| **FB** | Full back | Balanced, supports but stays mostly back | Moderate overlap tendency, cross weight medium |
| | Overlapping full back | Bombs on outside the winger and crosses | Strong `OVERLAP` runs, high cross weight, high freedom up the wing |
| | Inverted full back | Moves into midfield in possession | In-possession anchor tucks inside, short-pass weight up |
| **DM** | Anchor | Sits in front of the defence and screens | Very low freedom, highest `restDefencePriority` |
| | Deep-lying playmaker | Dictates play from deep | Long and progressive pass weights high, shows for the ball |
| | Ball winner | Hunts the ball in midfield | Highest press eagerness, tackling aggression up |
| **CM** | Central midfielder | Balanced link player | Medium everything |
| | Box-to-box midfielder | Supports attacks and recovers | Strong `LATE_BOX_RUN` and `RECOVERY` runs, high vertical freedom |
| | Advanced playmaker | Finds pockets between the lines and creates | `SHOW_FOR_BALL` between lines, through-ball weight high, low defensive duty |
| **AM** | Attacking midfielder | Links midfield and attack, shoots from range | Shot weight up, runs into the box |
| | Shadow striker | Makes runs beyond the forward | Strong `RUN_IN_BEHIND` and `THIRD_MAN` runs |
| **W** | Winger | Stays wide, beats his man, crosses | Wide anchor, dribble and cross weights high |
| | Inverted winger | Cuts inside onto his stronger foot to shoot | Dribble-inside weight high, shot weight up, roams inward |
| | Wide forward | Attacks the space behind the full back | Strong `RUN_IN_BEHIND` from wide |
| **ST** | Advanced forward | Plays on the shoulder of the last defender | Highest `RUN_IN_BEHIND`, sits on the offside line |
| | Target forward | Wins headers and holds the ball up | Aerial challenger priority, hold-up and lay-off weights high |
| | Deep-lying forward | Drops off to link play | `SHOW_FOR_BALL` deep, pass weight up, shot weight down |
| | Pressing forward | Leads the press from the front | Highest press eagerness of any attacker |

**Sample entry**

```yaml
box_to_box_midfielder:
  positions: [CM]
  freedom_radius: 18
  press_eagerness: 0.6
  marking_tightness: 0.5
  option_weights: {short_pass: 1.0, progressive_pass: 1.1, shoot: 1.1, dribble: 1.0, cross: 0.6}
  run_tendencies: {show_for_ball: 0.6, late_box_run: 0.9, run_in_behind: 0.4, recovery: 0.9}
  rest_defence_priority: 0.4   # how early he's held back when the team needs balance
```

When `TeamCoordinator` needs `restDefence` players behind the ball, it picks the highest `rest_defence_priority` first: anchors before box-to-box midfielders, box-to-box midfielders before advanced playmakers.

---

## 15. Match periods

```mermaid
stateDiagram-v2
direction LR
[*] --> PRE_MATCH
PRE_MATCH --> FIRST_HALF : coin toss, kick-off set
state FIRST_HALF {
  [*] --> KickOff1
  KickOff1 --> InPlay1 : ball kicked and moves
  InPlay1 --> KickOff1 : goal, conceding team restarts
}
FIRST_HALF --> HALF_TIME : 45 min + added time
HALF_TIME --> SECOND_HALF : swap ends, other team kicks off
state SECOND_HALF {
  [*] --> KickOff2
  KickOff2 --> InPlay2 : ball kicked and moves
  InPlay2 --> KickOff2 : goal, conceding team restarts
}
SECOND_HALF --> FULL_TIME : 90 min + added time, decided or draws allowed
SECOND_HALF --> EXTRA_TIME_FIRST : level, extra time enabled
EXTRA_TIME_FIRST --> EXTRA_TIME_SECOND : 15 min + added time, swap ends
EXTRA_TIME_SECOND --> FULL_TIME : decided
EXTRA_TIME_SECOND --> PENALTY_SHOOTOUT : still level, shootout enabled
SECOND_HALF --> PENALTY_SHOOTOUT : level, no extra time, shootout enabled
PENALTY_SHOOTOUT --> FULL_TIME : ShootoutState.isDecided()
FULL_TIME --> [*] : build MatchResult
```

---

## 16. One tick

**Substeps:** each 0.25 s tick has 10 physics substeps of 0.025 s, because a 30 m/s ball moves 7.5 m in a tick. `Physics.step()` returns the ball's path through them, and touches and line crossings are checked along that path, not only at the end of the tick. A player who touches the ball partway through a tick takes it at that point and has it for the rest of the tick; he kicks on a later tick.

**Duels:** after movement and touches, the nearest defender who is tackling within reach contests the ball with the carrier. A carrier taking someone on, or running into an opponent in his way, also starts a duel; a keeper can win one at an attacker's feet. There is at most one duel per carrier per tick, and none while a keeper holds the ball in his hands.

**Looking for space:** a player without the ball thinks about where to go about once a second, staggered by player id so they don't all think on the same tick, and at once when possession changes. In between he keeps to his run or spot. He never picks a spot close to where a teammate is already heading.

**Assigning jobs:** the ball chaser, presser, cover and aerial jobs are assigned every tick. Marking and rest defence are assigned twice a second, and at once when possession changes. A `PRESSURE` event is logged once each time a player starts pressing a carrier.

**Neutral tactic (until milestone 6):** mid block, zonal marking, medium pressing with every trigger on, and three players in rest defence.

**Logging passes and restarts:** a `PASS` event is logged once the pass is completed, intercepted or out, with the position it was kicked from. Kick-offs log `KICK_OFF`; every other restart logs `RESTART` with its type in `fromSetPiece` and its taker, when it's taken. The clock starts each half at its kick-off, not while players walk into position.

**Logging shots and goals:** a `SHOT` event is logged once its outcome is known: goal, saved, blocked, off target or post. A shot that is deflected, parried or comes off the frame and still goes in counts as a goal for the shooter. A `GOAL` event names the scorer; if the ball was last played by the conceding team and no shot was in progress, its outcome is `OWN_GOAL`.

**Offside and deflections:** a defender deliberately playing the ball cancels a pending offside. A deflection, a block or a save does not.

```mermaid
sequenceDiagram
participant E as MatchEngine
participant TC as TeamCoordinator
participant D as DecisionMaker
participant A as ActionResolver
participant M as Steering + Physics
participant R as Referee
participant C as ConditionModel
participant K as MatchClock
participant V as Renderer
opt commands queued for this tick
  E->>E: applyCommands(tick): instructions and tactic changes now, subs to the referee's queue
end
opt every ManagerAI interval
  E->>E: ManagerAI.evaluate(): AI team's commands join the queue
end
opt keeper holding the ball
  E->>R: checkHandlingTime(state, log): corner after 8 s
  E->>TC: applyDistributionPlan(team, state) unless countering
end
opt status is DEAD_BALL
  E->>R: performPendingSubs(state, log)
  E->>TC: applySetPiecePlan(both teams): jobs, defensive scheme, wall
  E->>R: enforceDistances, isRestartReady(state), advance restart phase
  R-->>E: ready or not, and only the taker may act once ready
end
E->>E: on possession change: PossessionTracker, TransitionEvaluator starts or ends a transition
E->>TC: assign(team, state) for both teams
TC-->>E: Assignments: press, cover, line height, aerial and attacking jobs, rest defence
loop each player sorted by id, if canAct
  E->>D: decide(p, state, rng)
  D-->>E: Action stored as intent
end
E->>A: dispatch kicks, dribble touches, jumps
A->>R: onBallPlayed(p, playType)
E->>M: desiredVelocity and arm pose, then step(state, dt)
E->>A: contests: duels, aerial, loose ball, keeper, touches
A->>A: InjuryModel.checkContact / checkAerialClash
A->>R: onChallenge / onTouch
E->>R: check(state, log)
R-->>E: goal, out of play, offside, serious injury: set restart
E->>C: update(p, dt, state) for each player: drain, recover, InjuryModel.checkNonContact on sprints
opt every lapse-check interval
  E->>E: rollLapses(state, rng): set lapsedUntil
end
E->>K: advance(dt)
opt periodOver()
  E->>E: startPeriod(next)
end
opt every sampler interval
  E->>E: PositionSampler.sample(state)
end
E->>V: onTick(state)
```

---

## 17. Scenario test checklist

Each scenario was traced through the design. Write each one as an automated test with a fixed seed and a hand-built starting state.

- [ ] **Player moves to open space:** `decide()` returns `MoveTo` within the role's freedom radius; the target scores well in `SpaceEvaluator`; `Steering` moves him there without overshooting.
- [ ] **Pass is intercepted:** a defender near the pass line wins `resolveTouch()`; `ballOwner` and `teamInPossession` change; phases flip; the log has a failed pass and an interception.
- [ ] **Shot is saved (catch, parry in play, parry for a corner):** `KeeperResolver` returns each outcome; a parry over the line sets `DEAD_BALL` with a `CORNER` for the attacking team; the shot event has xG.
- [ ] **Player is caught offside:** `onBallPlayed()` stores an `OffsideSnapshot`; the offender's next touch gives an `INDIRECT_FREE_KICK` at his position; a defender's deliberate touch first cancels it; no offside from throw-ins, corners or goal kicks.
- [ ] **1v1 take-on:** a successful feint sets the defender's `recoveringUntil` and `canAct()` blocks him; a mistimed tackle returns `FOUL` and `onChallenge()` awards a free kick, or a penalty in the box.
- [ ] **Cross headed at goal:** `solveLaunch()` lands the cross near its target zone; `resolveAerialContest()` favours greater reach; the header is logged with `bodyPart = HEAD` and a lower xG than a shot from the same spot.
- [ ] **Kick-off:** players start in their own half with opponents outside the centre circle; play only starts when `isRestartReady()` is true; the taker can't touch twice in a row; the second half swaps ends and kicking team; after a goal the conceding team kicks off; the log has `PERIOD_START`, `KICK_OFF` and `PERIOD_END` events in the right order.
- [ ] **Restart timeout:** if a player can't reach a legal kick-off spot within `maxRestartWaitTicks`, `snapStragglers()` moves him there, play continues and a `RESTART_TIMEOUT` event is logged.
- [ ] **Lineup validation:** a lineup with no goalkeeper, more or fewer than 11 starters, or a player listed twice is rejected by `Lineup.validate()` before the match starts.
- [ ] **Formation changes behaviour:** in 1,000 headless matches, 4-3-3 and 4-4-2 produce measurably different possession, shot and chance-location stats; changing `width` shifts where attacks come from.
- [ ] **Defender wins an aerial ball:** `TeamCoordinator` assigns one `aerialChallenger` and one `secondBallCover`; inside the box the keeper takes priority when `shouldClaim()` is true; a well-timed jump beats a taller player who jumps early; a climb produces `FoulInfo` and a free kick to the defending team.
- [ ] **Defender chooses control or clearance:** with the same high ball, a defender in his own box under pressure heads it clear, while one in midfield with space chooses `Control(CHEST)`.
- [ ] **Striker attempts a volley:** a high-Technique striker chooses the volley more often than a low-Technique one; volleys have higher `strikeDifficulty()` than standard shots; weak-foot volleys are less accurate; mis-hits and air shots occur at plausible rates; the shot is logged with `technique = VOLLEY`.
- [ ] **Defender decides to press or back off:** a poor touch inside the block triggers a press and the nearest player by `arrivalTime()` becomes presser with a cover assigned; the back line's `lineHeight` steps up with him; the same defender retreats when the forward is facing goal with no cover, and retreats more often when booked or tired; each press logs a `PRESSURE` event.
- [ ] **Player instructions override the team:** in a high-press team, a player told "press less" is chosen as presser far less often and one told "never press" is never chosen; "mark their number 10" assigns him to that opponent while teammates stay zonal; an empty instruction inherits the role and team values; contradictory instructions produce a `ValidationIssue`; a mid-match `ManagerCommand` takes effect on the next tick and is logged.
- [ ] **Box-to-box midfielder's runs:** when the centre back has the ball he takes `showForBall` and picks a spot with a clear passing lane (high `receptionValue`); two teammates never reserve the same zone; with the other central midfielder already forward he stays as a `restDefender`; when the full back faces forward he starts a `RUN_IN_BEHIND`, and a `LATE_BOX_RUN` when the winger nears the byline; committed runs aren't cancelled on the next tick; on losing the ball he makes a `RECOVERY` run, sprinting with high Work Rate and jogging with low Work Rate late on; his heatmap shows box-to-box coverage.
- [ ] **Tiredness affects a player:** condition starts from `matchFitness`; repeated sprints empty `sprintEnergy` and slow him until he jogs for a while, while one sprint late on is still possible; at 55% condition his pass error is about 25% larger, his decisions noisier and his lapse chance several times higher than at kick-off; high Stamina and Concentration players fade far less; half time restores some condition; distance covered and sprints appear in `MatchStats`.
- [ ] **Last-ditch tackle and red card:** with the attacker clean through outside the box, the defender tries a clean slide or leaves it in the 20th minute at 0-0, but commits a `ProfessionalFoul` in the 88th minute when winning 1-0; `judgeFoul()` gives a red for denying a clear chance outside the box, a penalty and yellow for a genuine attempt at the ball inside the box, and a red for holding inside the box; excessive force is always red; advantage holds the card until the next stoppage; the sent-off player leaves `TeamInMatch.onPitch` and `reshape()` drops a slot; a `CARD` event is logged.
- [ ] **Substitution:** a valid sub is queued and made at the next dead ball, never while the ball is in play; the new player arrives with condition from his match fitness, his own rolled form and the same slot, role and instructions; the 6th sub, a 4th window outside half time, a returning player or a replacement for a sent-off player are all refused with a reason; several subs at one stoppage use one window; the backup set-piece taker takes over; about 30 seconds of stoppage is added; `SUBSTITUTION` events give correct minutes played; the AI manager subs tired and booked players and changes shape when chasing, through the same rules.
- [ ] **Player gets injured:** tired, injury-prone players sprinting get more non-contact injuries than fresh ones; reckless tackles from behind injure far more often than careless ones; most injuries are knocks he plays on with; a minor hamstring strain cuts his pace heavily; the referee stops play immediately for a head or major injury and restarts with a `DROP_BALL`; a treated player is off the pitch (team counts one fewer) until permitted back at a stoppage; the AI manager subs major injuries; a head injury allows an extra concussion sub where enabled; injuries appear in `MatchResult.injuries`.
- [ ] **Handball:** a cross hitting a defender's raised arm in his box gives a penalty and yellow; the same contact off his own thigh first, or from very close, is usually not given; disciplined defenders keep arms tucked more often when blocking; a goal straight after an attacker's accidental handball is disallowed; the keeper clears a deliberate back-pass with his feet, and handling one gives an indirect free kick; a defender handles on the line late in a close game when the red card is cheap, giving a red and a penalty; some calls are wrong in line with `Referee.accuracy`; a `HANDBALL` event is logged.
- [ ] **Penalty kick:** players are placed legally around the box and arc before the kick; taker and keeper choose independently; a keeper guessing wrong concedes unless the shot misses; a well-placed shot is sometimes saved when he guesses right; over many penalties conversion is around 75%; pressure (shootout, late and level, important match) lowers conversion for low-Composure takers more than high-Composure ones; a keeper off his line who saves causes a retake; open-play saves are live, shootout saves are not.
- [ ] **Shootout:** a level knockout match goes to extra time then a shootout as `CompetitionRules` say; five kicks each, ending early once one side can't catch up, then sudden death; only players on the pitch at the end take kicks; `MatchResult.shootout` records every kick and the winner.
- [ ] **Corner:** players take their `SetPiecePlan` jobs and the defence its scheme; runs start at `RUN_UP` and arrive with the delivery; a right-side corner taken by a left-footer is an in-swinger; blockers improve their teammates' aerial chances; the stay-back players remain for the counter; goals are tagged `fromSetPiece = CORNER`.
- [ ] **Free kick:** a central free kick in range is shot over or around a wall whose size depends on distance and angle; the keeper covers the side the wall doesn't; attackers within 1 m of the wall are moved; a quick free kick is allowed only when the referee permits; an indirect free kick that goes straight in gives a goal kick; wide free kicks are delivered like corners.
- [ ] **Throw-in:** the nearest suitable player takes it, or the long-throw specialist near the box; opponents stay 2 m away; range depends on Long Throws; a foul throw gives it to the other team; a throw straight into the net doesn't count.
- [ ] **Goal kick:** the ball is placed in the goal area; opponents start outside the box; a short `goalKickStyle` has centre backs split wide for a short pass, a long one aims for the target forward; a high press on short goal kicks causes more turnovers near goal.
- [ ] **Counter-attack:** winning the ball with more attackers ahead than defenders behind and space beyond them starts a `COUNTER_ATTACK` when the tactic allows; with `HOLD_SHAPE` the team keeps the ball instead; the carrier plays forward far more often during a counter than in normal play; the fastest, hardest-working players become runners while rest defence stays; the team that lost it counter-presses with its nearest players for `counterPressSeconds` or regroups as its tactic says; the transition ends when the defence is set or the ball goes back; the goal is logged under a possession whose start type is `COUNTER_ATTACK`.
- [ ] **Keeper distribution:** after catching a corner with opponents committed forward, the keeper throws quickly to start a counter; with no counter on and a short instruction he rolls it to a centre back while the full backs push wide; a long instruction sends a punt to the target forward that becomes an aerial contest; protecting a late lead he slows down but releases within 8 seconds; holding beyond 8 seconds concedes a corner from the nearest corner area; challenging a keeper who holds the ball is a foul; re-handling after release gives an indirect free kick; Kicking and Throwing change range and accuracy; distribution completion appears in `MatchStats`.
- [ ] **Determinism:** the same seed, setup and manager commands produce a byte-identical event log twice in a row.

**Calibration targets** (from 1,000+ headless matches): goals per game about 2.7–2.9, realistic share of 0-0 and 1-1 scores, home/draw/away rates, shots per game, pass completion, aerial duel win rates by height band, PPDA (passes allowed per defensive action) that rises as the block drops from high to low, distance covered per player about 9–12 km for outfield players, more goals late in matches than early, most matches with no injury that forces a substitution and most injuries being knocks, penalty conversion around 75%, roughly a quarter to a third of goals from set pieces, counter-pressing teams winning the ball back high up more often than regrouping teams, almost no corners conceded for keepers holding the ball too long.

---

## Still to design

- A perception model (players acting on what they think opponents will do), for feints and anticipation
- A cheap statistical simulator (for example Dixon–Coles) for background matches, behind a shared `MatchSimulator` interface
