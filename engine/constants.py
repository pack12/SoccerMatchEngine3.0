"""Named numbers for the whole engine."""

# Time
TICK_SECONDS = 0.25  # 4 Hz decisions; exact in binary, so clock sums never drift
SECONDS_PER_MINUTE = 60.0
HALF_MINUTES = 45

# Pitch, in metres
PITCH_LENGTH = 105.0
PITCH_WIDTH = 68.0
CENTRE_CIRCLE_RADIUS = 9.15
PENALTY_AREA_DEPTH = 16.5
PENALTY_AREA_WIDTH = 40.32
GOAL_AREA_DEPTH = 5.5
GOAL_AREA_WIDTH = 18.32
GOAL_WIDTH = 7.32
GOAL_HEIGHT = 2.44
FRAME_THICKNESS = 0.12  # posts and crossbar
BALL_RADIUS = 0.11

# Laws: how far opponents must be from the ball at a restart, in metres
RESTART_DISTANCE = 9.15
THROW_IN_DISTANCE = 2.0

# Lineups
STARTERS = 11
GOALKEEPERS = 1

ENTRANCE_GAP = 1.5  # metres between players lined up at the touchline

# Everything below is a PLACEHOLDER to be tuned during calibration.

# Attributes: 1 (worst) to 20 (best)
ATTRIBUTE_MIN = 1
ATTRIBUTE_MAX = 20

# Player movement: value at attribute 0, then gain per attribute point
TOP_SPEED_BASE = 6.0  # m/s
TOP_SPEED_PER_PACE = 0.16
ACCELERATION_BASE = 2.5  # m/s^2
ACCELERATION_PER_POINT = 0.12
BRAKING_BASE = 4.0  # m/s^2, also limits turning
BRAKING_PER_AGILITY = 0.2
ARRIVAL_DISTANCE = 0.01  # metres: close enough to stand still

# Speeds in m/s: what a player aims for, and the fastest speed that still counts
WALK_SPEED, WALK_LIMIT = 1.6, 2.0
JOG_SPEED, JOG_LIMIT = 3.2, 4.0
RUN_SPEED, RUN_LIMIT = 5.2, 6.0

# Fatigue
EXHAUSTED_PHYSICAL_FACTOR = 0.5  # share of physical ability left at zero energy
STAMINA_DRAIN_BASE = 1.5  # drain multiplier: base - per point * stamina
STAMINA_DRAIN_PER_POINT = 0.05
FITNESS_RECOVERY_BASE = 0.5  # recovery multiplier: base + per point * natural fitness
FITNESS_RECOVERY_PER_POINT = 0.05
HALF_TIME_CONDITION_GAIN = 0.06
# Condition lost per second
WALK_CONDITION_DRAIN = 0.00002
JOG_CONDITION_DRAIN = 0.00005
RUN_CONDITION_DRAIN = 0.00015
SPRINT_CONDITION_DRAIN = 0.0005
# Sprint energy per second
SPRINT_ENERGY_DRAIN = 1 / 15
WALK_ENERGY_RECOVERY = 1 / 60
JOG_ENERGY_RECOVERY = 1 / 120

# Ball physics
PHYSICS_SUBSTEPS = 10
GRAVITY = 9.81  # m/s^2
AIR_DRAG = 0.013  # per metre: deceleration is AIR_DRAG * speed^2
BOUNCE_RESTITUTION = 0.6  # vertical speed kept
BOUNCE_GRIP = 0.8  # horizontal speed kept
MIN_BOUNCE_SPEED = 0.5  # m/s: slower rebounds become rolling
ROLLING_DECELERATION = 1.2  # m/s^2
FRAME_SPEED_KEPT = 0.5  # off a post or the bar
FRAME_GLANCE = 0.25  # share of the speed that turns sideways

# Launching the ball: elevation in degrees for each delivery
FLOATED_ANGLE = 45.0
WHIPPED_ANGLE = 25.0
DRIVEN_ANGLE = 12.0
MAX_LAUNCH_SPEED = 40.0  # m/s
LAUNCH_TOLERANCE = 0.05  # metres

CONTACT_HORIZON_SECONDS = 5.0  # how far ahead contact_window looks

# Passing
AVERAGE_ATTRIBUTE = 10
GROUND_ARRIVAL_SPEED = 6.0  # m/s a ground pass still has at its target
PASS_LEAD_SPEED = 14.0  # m/s: rough ball speed used to aim ahead of a moving receiver
PASS_ANGLE_ERROR = 0.13  # radians, one standard deviation at average skill
PASS_LENGTH_ERROR = 0.10  # share of the distance, one standard deviation at average skill
ERROR_PER_POINT = 0.06  # error multiplier lost per attribute point above average
MIN_ERROR_MULTIPLIER = 0.2

# Touching the ball
TOUCH_RADIUS = 0.9  # metres either side of a player's feet
TOUCH_HEIGHT = 1.9  # metres
EASY_BALL_SPEED = 6.0  # m/s: no penalty up to this speed
CHANCE_PER_POINT = 0.015  # success chance per attribute point above average
CONTROL_CHANCE = 0.93  # an average player with an easy ball
CONTROL_SPEED_PENALTY = 0.012  # per m/s above the easy speed
INTERCEPT_CHANCE = 0.5  # an average player with a slow pass in reach
INTERCEPT_SPEED_PENALTY = 0.015
MIN_CHANCE, MAX_CHANCE = 0.05, 0.98
MISCONTROL_SPEED_KEPT = 0.5
MISCONTROL_MIN_SPEED = 1.5  # m/s
MISCONTROL_ANGLE = 0.8  # radians, one standard deviation
KICK_RECOVERY_TICKS = 2  # before he can act again after a kick
BEATEN_RECOVERY_TICKS = 2  # after missing an interception or losing control

# Shooting
SHOT_SPEED = 25.0  # m/s
SHOT_ANGLE_ERROR = 0.14  # radians either side, one standard deviation at average skill
SHOT_HEIGHT_ERROR = 0.08  # radians up or down
MISHIT_CHANCE = 0.03  # per point of strike difficulty, at average skill
MISHIT_ERROR = 3.0  # error multiplier for a mis-hit
MISHIT_SPEED = 0.6  # share of the usual speed
AIR_SHOT_CHANCE = 0.04  # per point of difficulty above a standard shot
# Strike difficulty: 1 is a standard shot with the stronger foot
FIRST_TIME_DIFFICULTY = 1.3
HALF_VOLLEY_DIFFICULTY = 1.6
VOLLEY_DIFFICULTY = 1.9
WEAK_FOOT_DIFFICULTY = 0.8  # extra share for the worst possible weak foot
FAST_BALL_DIFFICULTY = 0.015  # extra per m/s of the incoming ball

# Expected goals: a logistic curve
XG_BASE = -1.4
XG_PER_METRE = -0.11
XG_PER_RADIAN = 1.9  # of the goal mouth he can see
XG_HEADER = -1.2
XG_VOLLEY = -0.5
XG_HALF_VOLLEY = -0.3
XG_FIRST_TIME = -0.1

# Aerial balls
HEADER_MIN_HEIGHT = 1.3  # metres: above this a ball is played with the head or chest
HEADER_RADIUS = 1.0
STANDING_REACH = 0.97  # share of his height a player's forehead reaches
JUMP_BASE = 0.3  # metres
JUMP_PER_POINT = 0.018
AERIAL_REACH_WEIGHT = 4.0  # per metre
AERIAL_HEADING_WEIGHT = 0.06  # per attribute point
AERIAL_STRENGTH_WEIGHT = 0.04
AERIAL_CONTROL_PENALTY = 0.2
HEADER_SPEED = 15.0
HEADER_ANGLE_ERROR = 0.16
HEADER_HEIGHT_ERROR = 0.12
CLEARANCE_SPEED = 15.0
CLEARANCE_ELEVATION = 0.6  # radians

# Blocks
BLOCK_RADIUS = 0.5
BLOCK_CHANCE = 0.6
SHOT_LIVE_SPEED = 10.0  # m/s: slower shots are just loose balls
DEFLECTION_ANGLE = 0.7
DEFLECTION_SPEED_KEPT = 0.4
BLOCK_REBOUND_CHANCE = 0.6  # comes back the way it came, rather than skewing on

# Pressure from opponents, 0 (none) to 1
PRESSURE_RADIUS = 4.0  # metres
PRESSURE_PER_COMPOSURE = 0.03  # share of it shrugged off per attribute point above average
PRESSURE_TOUCH_PENALTY = 0.12
PRESSURE_KICK_ERROR = 0.3  # extra error at full pressure

# Dribbling and duels
CARRY_SPEED_SHARE = 0.42  # of top speed, before skill
CARRY_SPEED_PER_DRIBBLING = 0.012
TACKLE_REACH = 1.6  # metres
TAKE_ON_REACH = 2.2
BODY_BLOCK_REACH = 0.8  # carrying the ball this close to someone in the way is a duel too
DUEL_ATTACKER_EDGE = -0.1  # logistic score when both are equally good
DUEL_PER_POINT = 0.12
SKILL_MOVE_EDGE = -0.3  # harder than a simple take-on, but beats him for longer
SLIDING_EDGE = -0.3  # a slide is likelier to win the ball
DUEL_LOOSE_SHARE = 0.35  # of the duels the attacker loses
BEATEN_DEFENDER_TICKS = 4
SKILL_MOVE_EXTRA_TICKS = 2
SLIDING_EXTRA_TICKS = 3
DISPOSSESSED_TICKS = 3
LOOSE_BALL_SPEED = 4.0

# Clearances
CLEAR_SPEED = 24.0
LOOSE_KICK_SPEED = 12.0  # m/s: below this a clearance is anyone's ball
CLEAR_ELEVATION = 0.6  # radians
CLEAR_ANGLE_ERROR = 0.25

# Goalkeepers
KEEPER_CENTRE_HEIGHT = 1.0  # metres: reach is measured from here
KEEPER_STANDING_REACH = 1.0
KEEPER_MAX_REACH = 2.9
KEEPER_REACTION_SECONDS = 0.15
KEEPER_DIVE_SPEED = 5.5  # m/s
KEEPER_DIVE_PER_REFLEX = 0.12
SAVE_CHANCE = 0.93
SAVE_STRETCH_PENALTY = 0.25  # at full stretch
SAVE_SPEED_PENALTY = 0.01  # per m/s above KEEPER_EASY_SPEED
KEEPER_EASY_SPEED = 18.0
CATCH_CHANCE = 0.65
CATCH_STRETCH_PENALTY = 0.5
CLAIM_CHANCE = 0.85
CLAIM_CROWD_PENALTY = 0.08  # per opponent challenging
CLAIM_CATCH_CHANCE = 0.75
KEEPER_CLAIM_RADIUS = 1.3
KEEPER_CLAIM_HEIGHT = 0.5  # metres above his header reach, using his hands
PARRY_SPEED = 7.0
PARRY_FORWARD = 0.35  # how far forward of sideways a parry goes, on average
PARRY_SPREAD = 0.5
PARRY_POST_MARGIN = 0.4  # metres outside the post
PUNCH_SPEED = 13.0
PUNCH_LIFT = 0.5  # upward speed as a share of PUNCH_SPEED
KEEPER_RECOVERY_TICKS = 3
CLAIM_WATCH_DISTANCE = 45.0  # metres from goal at which he starts watching a free ball
CLAIM_SECONDS = 3.0
CLAIM_HEIGHT = 2.5
CLAIM_RUN_SPEED = 5.5
CLAIM_GOAL_DISTANCE = 7.0  # this close to goal he comes even if it's contested
SHOT_WATCH_SECONDS = 1.5
KEEPER_OFF_LINE_SHARE = 0.13  # of the ball's distance from goal
KEEPER_MIN_OFF_LINE, KEEPER_MAX_OFF_LINE = 0.8, 9.0

# Restarts
MIN_RESTART_TICKS = 8  # even a restart that's ready at once takes a moment
MAX_RESTART_WAIT_TICKS = 160
SETTLED_SPEED = 0.5  # m/s: slower than this counts as in place for a kick-off
TAKER_DISTANCE = 0.5  # metres from the ball at which the taker is ready
LEGAL_MARGIN = 0.5  # metres players leave beyond the legal distance
GOAL_KICK_SIDE = 5.0  # metres from the middle of the goal
CORNER_INSET = 0.3  # metres inside the corner flag

# Decisions with the ball
OPTION_TEMPERATURE = 0.0025  # in xT: how much worse an option can be and still get picked
SETTLE_TICKS = 2  # after receiving, before he can do anything
THINK_TICKS = 3  # between thoughts while he keeps the ball
FLAIR_PER_POINT = 0.03
# Threat (xT)
XT_BASE = 0.004
XT_PROGRESS = 0.05
XT_PROGRESS_POWER = 3
XT_SHOT_SHARE = 0.4
# Passing options
VISION_BASE = 3  # teammates anyone would notice
VISION_PER_POINT = 0.4
SHORTEST_PASS, PASS_RANGE, THROW_RANGE = 4.0, 45.0, 20.0
GROUND_PASS_RANGE, SHORTEST_LOB = 32.0, 28.0
PROGRESSIVE_GAIN = 10.0  # metres forward
PASS_TOLERANCE = 9.0  # metres: how far off a pass can be and still find him
GROUND_PASS_SPEED, GROUND_PASS_SPEED_PER_METRE = 7.5, 0.1  # average over the pass
LOB_SECONDS, LOB_SPEED = 0.7, 18.0
LOB_CONTROL_RISK = 0.2
INTERCEPT_SHARE = 0.25  # how far along a pass an interception near the passer happens
ROOM_DISTANCE = 6.0  # a receiver with this much space is completely free
CROWDED_VALUE = 0.6  # share of the value left for one with none
THROUGH_BALL_DEPTH = 6.0  # how far behind the last defender a runner can start
THROUGH_BALL_BEYOND = 9.0
THROUGH_BALL_SHORT = 7.0  # stop this far from the goal line
THROUGH_BALL_INWARD = 0.75
# Lanes and races
LANE_WATCH_DISTANCE = 7.0
LANE_RISK = 0.45
LANE_TIME_SCALE = 0.25
RACE_TOP_SPEED = 8.0
RACE_IGNORE_SECONDS = 1.5
RACE_IN_PLACE = 1.0
RACE_TIME_SCALE = 0.35
# Shooting options
SHOT_RANGE = 30.0
SHOT_SKILL_PER_POINT = 0.05
MIN_SHOT_SKILL = 0.3
SHOT_PRESSURE = 0.5
SHOT_BLOCKER_FACTOR = 0.5
SHOT_BLOCKER_WIDTH = 1.5
OPEN_SIDE_CHANCE = 0.7
AIM_INSIDE, AIM_OUTSIDE, AIM_HEIGHT = 2.4, 3.6, 2.0
# Crossing options
CROSS_FROM_X, CROSS_FROM_Y = 30.0, 13.0
CROSS_DEPTH, CROSS_DEPTH_SPREAD = 6.0, 6.0  # metres from the goal line
CROSS_ACROSS, CROSS_NEAR = 8.0, 3.0  # from just before the middle to the far post
CROSS_CROWD = 7.0
CROSS_CHANCE, CROSS_PER_MATE, CROSS_PER_OPPONENT = 0.15, 0.12, 0.04
WHIPPED_SHARE = 0.6
# Dribbling options
CARRY_DISTANCE = 5.0
CARRY_ANGLES = (0, 45, -45, 90, -90)  # degrees from straight ahead
CARRY_WATCH_DISTANCE = 9.0
CARRY_RISK = 0.35
BLOCKING_COSINE = 0.7  # within about 45 degrees of where he's going
CARRY_TIME_SCALE = 0.3
DRIBBLE_AT_GOAL = 35.0  # this close he heads for goal rather than straight on
TAKE_ON_GAIN = 6.0
TAKE_ON_VALUE, SKILL_MOVE_VALUE = 1.0, 1.1
TOUCHLINE_MARGIN = 1.0
# Holding and clearing
HOLD_RISK = 0.2  # at full pressure
HOLD_RISK_PER_TICK = 0.01
HOLD_VALUE = 0.95
CLEAR_BEHIND_X = -25.0
CLEAR_CHANCE = 0.92
CLEAR_KEPT = 0.3  # share of clearances his own team wins
CLEAR_DISTANCE, HEADED_CLEAR_DISTANCE, CLEAR_WIDE = 38.0, 20.0, 18.0
# First-time options
ARRIVAL_WATCH_DISTANCE = 9.0
ARRIVAL_REACH = 1.2
CHEST_HEIGHT = 0.9
VOLLEY_HEIGHT, HALF_VOLLEY_HEIGHT = 0.4, 0.12
HEADER_RANGE, FIRST_TIME_RANGE = 17.0, 22.0

# Moving without the ball
NEUTRAL_FREEDOM_RADIUS = 12.0  # metres, until roles in milestone 6
SPACE_THINK_TICKS = 4  # about once a second
SPACE_RINGS = (6.0, 11.0)  # metres from his formation spot at which he looks for space
SPACE_DIRECTIONS = 4
STAY_BONUS = 1.25  # he sticks with a spot unless another is clearly better
SPACE_TEMPERATURE = 0.0015  # in xT
SPACE_POSITION_COST = 0.004  # xT it costs to be at the edge of his freedom radius
TEAMMATE_GAP = 7.0  # metres: he won't head closer than this to a teammate's spot
LANE_CLEAR = 3.5  # metres from the nearest opponent at which a passing lane is fully open
SPACE_ROOM = 7.0  # metres from the nearest opponent at which a spot is fully open
EASY_PASS_LENGTH, HARDEST_PASS_LENGTH = 22.0, 45.0
TOO_CLOSE_TO_CARRIER = 7.0
CONTROL_TIME_SCALE = 0.5  # seconds
CONTROL_LOOK_AHEAD = 0.4  # seconds of current movement that count
ONSIDE_MARGIN = 0.4
# Run triggers
WALK_DISTANCE = 12.0  # metres: closer than this there's no hurry
RUN_MAX_TICKS = 16
RUN_ARRIVED = 1.0  # metres
RUN_BONUS = 1.5  # how much better a run on its trigger looks than wandering there
SHOW_PRESSURE = 0.3  # the carrier needs help from this much pressure
SHOW_RANGE = 28.0
SHOW_DISTANCES = (9.0, 14.0)
SHOW_ANGLES = (0, 40, -40, 80, -80)  # degrees from the line back to where he is
BEHIND_FROM_LINE = 14.0  # how deep a runner in behind can start
BEHIND_MIN_SPACE = 12.0  # metres between the defensive line and the goal line
BEHIND_MAX_PRESSURE = 0.35  # the passer needs time to look up
BOX_RUN_BALL_X, BOX_RUN_BALL_Y = 26.0, 13.0  # the ball is wide and high up
BOX_ZONES = ((45.0, 3.0), (45.0, -3.0), (41.0, 8.0), (41.0, -8.0), (36.0, 0.0))
OVERLAP_RANGE = 16.0
OVERLAP_AHEAD, OVERLAP_WIDE, UNDERLAP_IN = 11.0, 5.0, 8.0
THIRD_MAN_AHEAD = 13.0
RECOVERY_BEHIND_BALL = 2.0  # metres past the ball at which he has to run back
WILLINGNESS_BASE, WILLINGNESS_PER_POINT = 0.3, 0.035
WILLINGNESS_CONDITION, WILLINGNESS_ENERGY = 0.8, 0.5
SPRINT_WILLINGNESS, RUN_WILLINGNESS = 0.6, 0.4
SUPPORT_BASE, SUPPORT_PER_TEAMWORK = 0.1, 0.02

# Defending as a team
ASSIGN_TICKS = 2  # between marking and rest-defence updates
PURSUIT_SECONDS, PURSUIT_OFFSET = 0.4, 0.5  # aim ahead of the carrier, and to one side
ADHERENCE_BASE, ADHERENCE_PER_TEAMWORK = 0.7, 0.015
# Going to a free ball
CHASE_SECONDS, CHASE_SPEED = 4.0, 6.0
CHASE_HEIGHT = 2.2  # metres: low enough for someone to play
CLOSEST_CANDIDATES = 4  # only the nearest few are worth timing exactly
# Pressing: where the ball must be, in metres past halfway from the defenders' own side
ENGAGE_LOW, ENGAGE_MID, ENGAGE_HIGH = -18.0, 8.0, 32.0
TRIGGER_EXTRA = 30.0  # metres further up a trigger can start a press, at full intensity
TOUCHLINE_TRIGGER = 28.0  # metres from the middle
BACKWARD_SPEED = 1.0  # m/s: a carrier moving this fast away from goal has his back to it
BACK_PASS_SPEED, SLOW_PASS_SPEED = 4.0, 8.0
PRESS_POINT = 2.5  # metres goal-side of the carrier: whoever gets there first presses
KEEP_PRESSER_SECONDS = 0.5  # how much sooner someone else must get there to take over
COVER_DISTANCE = 6.0  # behind the presser
PRESS_THINK_TICKS = 3
PRESS_TRIGGER_BONUS = 0.15
PRESS_COVERED_COST = 0.4  # share of the cost left when a teammate covers
PRESS_BACK_TO_GOAL_COST = 0.4
BEATEN_GAIN = 9.0  # metres the carrier gains if he beats the presser
JOCKEY_CHANCE, JOCKEY_VALUE, JOCKEY_COST = 0.5, 0.5, 0.2  # shares of the threat here
RETREAT_ALONE_VALUE, RETREAT_COVERED_COST = 0.25, 0.1
JOCKEY_DISTANCE, RETREAT_DISTANCE = 2.0, 5.0
TACKLE_TRY_DISTANCE = 1.8
PRESS_TACKLE_CHANCE, JOCKEY_TACKLE_CHANCE = 0.12, 0.03  # per tick
SLIDE_SHARE = 0.15
# The defensive line and block, in metres past halfway
LINE_WITH_BALL_AT_HALFWAY = -28.0
LINE_FOLLOWS_BALL = 0.65
HIGHEST_LINE, DEEPEST_LINE = -8.0, -44.0
LINE_STEP_UP, LINE_DROP = 3.0, 6.0  # when pressing; when the carrier is free to run
LINE_SPEED = 1.2  # metres a tick
ZONE_RADIUS = 10.0
# Marking
MARK_AHEAD_OF_LINE = 16.0  # attackers this far in front of the line are watched
ALWAYS_MARK_DISTANCE = 28.0  # from goal
MARK_RANGE = 13.0
MARK_GAP, MARK_BALL_SIDE = 1.8, 0.25
POSITIONING_ERROR = 1.2  # metres an average defender is out of place
URGENT_DISTANCE = 4.0
# Rest defence
REST_BEHIND_BALL = 14.0
REST_PRIORITY_DEPTH = 0.01  # per metre: the deeper of two equals stays
# In the air
JUMP_TIMING_ERROR = 0.1  # seconds
HEIGHT_LOST_PER_SECOND = 1.5
BOXED_OUT_FACTOR = 0.5
BOX_OUT_RANGE = 3.0
AERIAL_MAX_HEIGHT = 2.6
SECOND_BALL_DISTANCE = 6.0
