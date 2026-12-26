"""Who shares one pool of photos.

One rule: a group's pool holds only photos that every member can already see in Immich. An album made from the pool
and shared with the group therefore shows nobody anything new.
- partners who share both ways, each showing the other in their timeline, are one library;
- a trip belongs to those who were on it: what one of them did alone is in a group of their own (`trips.there`);
- one-way sharing is not merged: the other person would learn things they were not shown;
- the photos of an album count for exactly that album's members. Albums of the same people are one pool.
"""
from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Group:
    source: str                          # own | partners | album
    members: tuple[UUID, ...]            # everyone who will see the result
    contributors: tuple[UUID, ...]       # whose photos it holds
    shared_albums: tuple[UUID, ...] = () # albums every member is in: more photos to draw on
    pool: tuple[UUID, ...] = ()          # source == "album": the pool is what is in these albums


def cliques(users, edges) -> list[tuple[UUID, ...]]:
    """The largest sets in which everyone shares with everyone. Friends of friends do not qualify."""
    both = {(a, b) for a, b in edges if (b, a) in set(edges)}
    found: set[tuple[UUID, ...]] = set()

    def grow(group, rest):
        more = [u for u in rest if all((u, g) in both for g in group)]
        if not more and not any(all((u, g) in both for g in group) for u in users if u not in group):
            found.add(tuple(sorted(group)))
        for i, u in enumerate(more):
            grow([*group, u], more[i + 1:])
    for i, u in enumerate(users := sorted(users)):
        grow([u], users[i + 1:])
    return sorted(found)


def find(users, partners, albums, share_partners=True, share_albums=True) -> list[Group]:
    """albums: (id, name, members, contributors). Every user is in at least one group."""
    users = sorted(users)
    out = []
    for members in cliques(users, partners if share_partners else []):
        seen = tuple(a for a, _, who, _ in albums if set(members) <= set(who)) if share_albums else ()
        out.append(Group("partners" if len(members) > 1 else "own", members, members, seen))
        for one in members if len(members) > 1 and not any(g.source == "own" and g.members == (members[0],) for g in out) else ():
            if not any(g.source == "own" and g.members == (one,) for g in out):  # trips they took without the others
                mine = tuple(a for a, _, who, _ in albums if one in who) if share_albums else ()
                out.append(Group("own", (one,), (one,), mine))
    if share_albums:
        by_members: dict[tuple, list] = {}
        for album, _, who, contributors in albums:
            by_members.setdefault(tuple(sorted(set(who) & set(users))), []).append((album, set(contributors) & set(users)))
        libraries = [set(g.members) for g in out]
        for who, found in sorted(by_members.items()):
            gave = set().union(*(c for _, c in found))
            if len(gave & set(who)) > 1 and not any(set(who) <= g for g in libraries):  # else in their common pool already
                out.append(Group("album", who, tuple(sorted(gave)), (), tuple(a for a, _ in found)))
    return out
