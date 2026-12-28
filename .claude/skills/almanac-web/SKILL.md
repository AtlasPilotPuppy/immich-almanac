---
name: almanac-web
description: Work on Almanac's pages - a new page, card, button, dialog or setting, what the server answers for them, caching and speed. Use for anything in web/ or prototype/almanac/web/.
---
# Pages

Next.js with `output: "export"`: plain files, no Next server, so no server actions, no ISR, no route handlers. `almanac serve` hands them out and answers `/api/*`.
Read `web/AGENTS.md`: this Next is newer than what you know, its docs are in `web/node_modules/next/dist/docs/`.

| | |
|---|---|
| `web/app/(console)/<page>/page.tsx` | a page; its entry in the menu is in `(console)/layout.tsx` |
| `web/components/` | parts; `ui/` is shadcn as it came, so change the use and not the part |
| `web/lib/api.ts` | `useApi` (SWR), `tell` (post, says what went wrong), `later` (in the background, one after the other); types of the whole server |
| `web/lib/site.ts`, `format.ts`, `explain.ts` | types of what one person sees; numbers, money and dates; longer explanations |
| `prototype/almanac/web/__init__.py`, `admin.py` | the answers: `Site` with the eyes of one person, `Admin` for the whole server |

## A new question to the server
- To be looked at: a method on `Site` and its name in `SHOWN`, or on `Admin` and in `OFFICE`.
- With something said: a branch in `post` and its name in `SAID` or `RUNS`. **Check everything in the body**: whose it is, its type, its range. Say `ValueError` with a sentence a person understands.
- If a post can also only look, add it to `only_asks`, exactly for that body. Wrong there means a change runs without the lock, in a connection meant for reading.
- Slow and asked often: its name in `SLOW`. It is kept until something changes in either database.
- Who may: `Site` shows only what that person can open in Immich. A manager's right is checked on the server, never only by hiding a button.

## A new setting for everybody
`config.py` (field and careful default) → `instance.py` (`over`, `shown`, `save`; in `OPENS` if it lets people see or send more) → `Everyone` in `lib/site.ts` → a switch or `Pick` in
`settings/page.tsx` with one sentence on what it does → `docs/console.md`, and `docs/security-privacy.md` if more is shown, sent or written.

## How it should feel
- What somebody changes shows at once and is saved behind it; if that fails it comes back with a reason. Nothing makes the whole page wait.
- Works at 390 pixels, with a thumb, with the keyboard, in dark mode. Icons alone get an `aria-label`. No link inside a link.
- Say why: why a photo is out, why something waits and for whom, what it costs before it does. An undo beside what was done.
- Colours have a meaning (`globals.css`); never only a colour. Charts with Recharts, from the palette there.
- Lists of photos load small pictures and only what is in view. Long lists come in pages: `usePages` with `More` on the page, `skip` and `next` on the server (`Site.listed`), and the
  search and order are the server's too. What is further down or opens on a click comes with `next/dynamic` or `Near`; its options must be written out in place, or the build stops.

Then check as in the skill `almanac-test`.
