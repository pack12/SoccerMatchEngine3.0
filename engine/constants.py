"""Tunable numbers. Values marked PLACEHOLDER are to be set during calibration."""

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

# Milestone 1 movement (Steering replaces this in milestone 2)
WALK_SPEED = 1.6  # m/s, PLACEHOLDER
ENTRANCE_GAP = 1.5  # metres between players lined up at the touchline, PLACEHOLDER
