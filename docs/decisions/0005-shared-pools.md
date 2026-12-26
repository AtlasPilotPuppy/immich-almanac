# 0005: A shared pool holds only what every member already sees

**Status:** accepted (2026-12-25)

People who share their photos want one album of a trip, from everyone's photos, visible to all of them.
Merging libraries must not show anybody something new. So a group's pool holds only photos that every member
can already see in Immich:

| Sharing in Immich | Treated as |
|---|---|
| Partners who share both ways, each shown in the other's timeline | one library: a trip both were on uses both people's photos. A trip one of them took alone is theirs alone, by day-by-day evidence |
| Sharing one way | not merged: the result would show the receiver's photos to the other person |
| Albums with the same members | one pool for exactly those people, when two or more of them contributed |
| An album whose members include a whole partner group | its photos also join that group's trips |

- The album is made with the API key of the member who said yes and shared with the other members as editors.
- Sharing is checked again at approval and until the album is made: the worker makes it only within ten minutes of
  the last check, which the open page renews. Immich then checks every photo against the key's owner.
- Immich shows the names a person gave to faces only to that person. Inside an album's pool a name is used only when
  every member has named somebody so. Partners who share both ways do see each other's names in trip titles.
- An album's pool is worked out from the shared photos alone, so dates, places and labels say nothing about others.
- Somebody with two partners who do not share with each other is in two groups. Each uses only its own members' libraries. Tags
  a person added describe a partner's photos only if that person is in every partner group of theirs, and a trip shows only tags its members added.
- What a partner did alone is on the page too, because sharing both ways already shows those photos. Its album is made in the account of whoever
  asks for it and shared with the person whose trip it was. It is left out when one photo of its days is not theirs to see,
  and a yes given before ends then.
  The partner sees no face names, album titles or typed words that only the owner has, and cannot reject or reword the owner's proposal. An album is
  never made with somebody else's key.
- The same trip found again in a smaller pool, such as a shared album, is not a second proposal. It is offered inside the larger one as the album
  "for everyone who was there": only photos all of them can see already, everybody an editor, asked to add their own.
- Consent stays personal: a partner's photos go to a model only if that partner agreed.
- An admin can turn off either kind of sharing (`share_partners`, `share_albums`).

**Not covered:** sharing withdrawn after the album exists. Immich's own album rules apply then.
