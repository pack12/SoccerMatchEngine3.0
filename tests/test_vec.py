from engine.vec import Vec2, Vec3


def test_vector_arithmetic():
    assert Vec2(1, 2) + Vec2(3, 4) == Vec2(4, 6)
    assert Vec2(3, 4) - Vec2(1, 1) == Vec2(2, 3)
    assert Vec2(1, -2) * 2 == Vec2(2, -4)
    assert Vec2(1, 2).dot(Vec2(3, 4)) == 11
    assert Vec2(0, 0).distance_to(Vec2(3, 4)) == 5
    assert Vec3(1, 2, 3) + Vec3(1, 1, 1) - Vec3(0, 0, 4) == Vec3(2, 3, 0)
    assert (Vec3(1, 2, 2) * 2).length() == 6
    assert Vec3(1, 2, 3).ground() == Vec2(1, 2)
