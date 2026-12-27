# Shared trips: asking people who were there together

**Status:** design, in part built another way: sign-in with Immich, photos of others by their yes or an admin's, albums for everybody who was there and for guests
(see [security](../security-privacy.md)). Asking each person to pick photos is not built. For people who do **not** already share their libraries. Partners who do are one pool
([decision 0005](../decisions/0005-shared-pools.md)) and need none of this.

**Goal:** three people were on a trip. Each is asked for the few photos the album needs, picks which ones to give, and all
three get one album. Nobody's library is opened to anybody.

## Rules
1. **Only specific photos.** A photo is shared because its owner released that photo to those people, for that album.
2. **Matching is opt-in, on both sides.** "You were on a trip together" already says where somebody was. A person turns on
   "notice trips I took with others" and may limit it to chosen people. Nobody, admins included, can turn it on for them.
3. **The match stays on the server** and shows no photo, count, place or time from anybody else's library.
4. **No answer and "no" look the same** to the others: "not joined".
5. **A yes covers the people named in it.** Adding a person later asks everybody again.
6. **A person can take their photos back** at any time, one by one or all.
7. Cloud detection stays each owner's own choice, separate from sharing.

## People who live together
They travel together often, so asking photo by photo for each trip would be tiresome. When **both** have confirmed in "About you"
that they live together, each is asked once whether trip photos may go into shared albums without asking each time:
- the choice is each person's own, off at first, and can be ended at any time;
- it covers only photos of trips both were on, chosen by the same rules, never the whole library;
- one person's "yes, we live together" is never shown to the other, only the offer once both have said it;
- being at home together is not a trip and is never suggested.

## Steps

| Step | What happens | Who sees what |
|---|---|---|
| 1. Match | Trips of people who opted in are compared: photos within 2 km and one hour of each other, on at least two days, or one day with many photos | nobody |
| 2. Suggest | One person sees "You may have been on this trip with B and C" and chooses whom to ask | dates and place from their **own** photos, and the names |
| 3. Pick | Each person asked sees which of their own photos are suggested, and takes out or adds any | only their own photos |
| 4. Join | On "share these", their picks are released to those who joined | the picks of everybody who joined |
| 5. Album | One Immich album, all who joined are editors | the album |
| 6. Later | Photos that turn up afterwards are offered, never added by themselves | their owner |

## Which photos are "needed"
From each person's photos of the trip:
1. only those taken near another traveller in place and time, or showing a person both have named;
2. never screenshots, documents, received pictures or anything the privacy filter holds back;
3. one of each burst, then the best few of each shared moment, so nobody is asked for hundreds;
4. where several people photographed the same thing, the suggestion favours the person with the better or only picture. The
   comparison runs on the server and is not shown.

Strangers in the same town must not match: a busy place needs more days, or a face as well.

## What Immich offers for asking
Checked in v4.0.0. Immich has **no way to propose photos** or to ask somebody for them. What it has:

| Part | What it does | Limits |
|---|---|---|
| Share an album with somebody as editor | They get a notification that opens the album, and can add their own photos | the album must exist first; no list of what is wanted |
| Notification of type Custom (`POST /admin/notifications`) | Any title and text, to one person | needs an admin key; a click only marks it read, there is no link |
| Comment in an album | Seen by everybody in it | not private |
| Shared link with upload | Somebody without an account can add photos | uploads new files, does not use their library |

So Almanac makes the proposal itself and lets Immich carry it:
1. The album is made and shared with the others as editors. Immich tells them, and the notification opens it.
2. A custom notification says it in words: "12 of your photos would fit this album", with the address of the Almanac page as text.
3. On that page each person sees their own suggested photos, unticks any, and presses "Add these". Their own key adds them.
4. Without a key of theirs, they can still add photos by hand in Immich, as an editor.

Step 2 already tells somebody that they were matched, so it goes only to people who opted in.

**Built so far:** the album for everyone who was there, from what is shared already, with the words "Were you there? Add your own photos". Immich tells
the others, and the notification opens it. Not built: suggesting to each person which of their photos fit, which needs their own login.

## What it needs
- **A login for each person.** Built: Immich checks the password, and Almanac learns only who it is.
- **Each person's own Immich key.** Immich lets a person add only photos that are theirs, a partner's, or in an album they are a member of. So one member's key
  makes the album and each participant's key adds their own picks. That also means no key can give away others' photos.
- **Tables:** `shared_trip` (days, state), `shared_trip_member` (person, asked by, joined or not, when) and
  `shared_trip_photo` (photo, owner, released to whom, when). The opt-in and the chosen people go in the profile.
- **An addition to decision 0005:** a pool holds photos every member already sees, **or that their owner released to exactly
  these members**.
- **Checks before each step:** still opted in, still released, photo still visible to its owner.

## Order of work
1. Sign in with Immich. 2. Opt-in, matching and the suggestion. 3. Picking and joining. 4. The album with several keys, first
on the throwaway Immich. 5. Taking back, and photos that turn up later.

**Accept:** on synthetic people, no response of the page or album contains anything from a person who has not joined; a "no" cannot
be told from silence; taking back removes exactly that person's photos; two strangers at one sight are not matched.

**Open:** who may start (anybody who opted in, or only the person with most photos); whether a reminder is sent, and how; how
many photos per moment to suggest.
