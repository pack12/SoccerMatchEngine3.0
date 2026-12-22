import pytest

from engine.vec import Vec2, Vec3


def test_vector_arithmetic():
    assert Vec2(1, 2) + Vec2(3, 4) == Vec2(4, 6)
    assert Vec2(3, 4) - Vec2(1, 1) == Vec2(2, 3)
    assert Vec2(1, -2) * 2 == Vec2(2, -4)
    assert Vec2(0, 0).distance_to(Vec2(3, 4)) == 5
    assert Vec3(1, 2, 3) + Vec3(1, 1, 1) - Vec3(0, 0, 4) == Vec3(2, 3, 0)
    assert (Vec3(1, 2, 2) * 2).length() == 6
    assert Vec3(1, 2, 3).ground() == Vec2(1, 2)


def test_moving_toward_a_target_covers_the_distance_but_never_passes_it():
    start, target = Vec2(0, 0), Vec2(6, 8)
    halfway = start.moved_toward(target, 5)
    assert (halfway.x, halfway.y) == pytest.approx((3, 4))
    assert start.moved_toward(target, 50) == target
    assert target.moved_toward(target, 1) == target
