import uuid

from almanac.groups import cliques, find

A, B, C, D = sorted(uuid.uuid4() for _ in range(4))


def test_only_people_who_all_share_with_each_other_form_one_library():
    assert cliques([A, B, C], [(A, B), (B, A), (B, C)]) == [(A, B), (C,)]              # one way is not enough
    assert cliques([A, B, C], [(A, B), (B, A), (B, C), (C, B)]) == [(A, B), (B, C)]    # friends of friends do not pool
    every = [(x, y) for x in (A, B, C) for y in (A, B, C) if x != y]
    assert cliques([A, B, C, D], every) == [(A, B, C), (D,)]


def test_an_album_counts_only_for_its_own_members():
    couple, wide = uuid.uuid4(), uuid.uuid4()
    albums = [(couple, "x", [A, B], [A, B]), (wide, "y", [A, B, C], [A, C]), (uuid.uuid4(), "z", [C, D], [C])]
    found = find([A, B, C, D], [(A, B), (B, A)], albums)
    pair = next(g for g in found if g.members == (A, B))
    assert pair.source == "partners" and set(pair.shared_albums) == {couple, wide}
    made = [g for g in found if g.source == "album"]
    assert [(g.members, g.pool) for g in made] == [((A, B, C), (wide,))]  # z has one contributor, couple is pooled already
    second = (uuid.uuid4(), "again", [A, B, C], [B, C])
    made = [g for g in find([A, B, C, D], [(A, B), (B, A)], [*albums, second]) if g.source == "album"]
    assert len(made) == 1 and set(made[0].pool) == {wide, second[0]} and made[0].contributors == (A, B, C)
    assert {m for g in find([A, B], [(A, B), (B, A)], albums, False, False) for m in g.members} == {A, B}
    assert all(g.source == "own" for g in find([A, B], [(A, B), (B, A)], albums, False, False))
