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

# Launching the ball: elevation in degrees for each delivery
FLOATED_ANGLE = 45.0
WHIPPED_ANGLE = 25.0
DRIVEN_ANGLE = 12.0
MAX_LAUNCH_SPEED = 40.0  # m/s
LAUNCH_TOLERANCE = 0.05  # metres

CONTACT_HORIZON_SECONDS = 5.0  # how far ahead contact_window looks
