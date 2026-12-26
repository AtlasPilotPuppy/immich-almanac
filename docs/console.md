# The page an admin works with

Only admins use Almanac's own page. Everybody else meets the results in their own Immich. So the page is a console for one server: it starts
work, shows what it costs and how far it is. Of other people it shows numbers, never pictures.

## A run

Everything that costs money belongs to a run (`almanac/work.py`, table `work`).

| State | What happens | Leaves the server |
|---|---|---|
| planned | on the page: which period, whose photos, which steps, who looks first. A first price at once, counted where libraries are sorted, else estimated | nothing |
| sorting | the runner sorts what is not sorted yet, group by group. Broken off, it goes on where it was | nothing |
| ready | the exact price, who gets what, and a limit in USD | nothing |
| sending | scores, then labels, then texts, since each step needs the one before | what the page named, to the providers it named |
| paused | by an admin; at the limit; or because most answers fail | nothing |
| done, stopped | what is done stays. What was not sent can be asked for again | nothing |

- **One at a time**, and only what is new: a second run over the same period costs nothing for what is done.
- **The limit is kept by the ledger**, in the same transaction that books each call at its highest price. The budget for everything stands above it.
- **The queue hands out jobs of a run only while it is being sent.** A job taken just before a pause is stopped by the ledger.
- **A person's no to the cloud holds**, whatever an admin asks for.
- **A trip belongs to the day it began**, so that a period never cuts one in two.
- **Nothing paid starts by itself** unless an admin switches that on, with a limit for a month. Then the runner looks for new photos as often as the
  settings say, and starts a run when enough have come together. It is in the list like any other.

"Who looks first?" matters when an admin works for others: they can only look at photos they can open in Immich. For the others the choice is
between sending sheets nobody has looked at, after the local privacy filter, and not sending them. The page says so, and the admin decides.

## Three processes

| Process | Does | Holds |
|---|---|---|
| page (`almanac serve`) | shows, and writes down what an admin decides | read access to Immich's database |
| runner (`almanac watch`) | sorts, plans, lays out jobs, checks again what may be sent | the same |
| worker (`almanac work`) | calls models, makes albums | the keys, no access to Immich's photos or tables |

Runner and worker say every few seconds that they are there (`alive`), and the overview shows it. The numbers of the console have a database
connection of their own, so they answer while the rest is loading.

## Pages

Overview (the open run, what waits for a person, money, processes) · Runs · Trips · Captions · Review (quick look, held back, tags, photo quality) ·
People · Settings (everybody, about you, library check).

## Before others can reach it

1. **Signing in.** Today the page listens on this machine only, behind a secret in the address (`ALMANAC_PAGE_SECRET` keeps it the same after a
   restart). Next: sign in with Immich, admins only.
2. **One compose file** for the three processes, with health checks from `alive`.
3. **Answers by tomorrow** at half the price where a provider offers it: see [costs](costs.md). The page already shows what it would save.
4. **Proposals in each person's own Immich**, and best-of sets: these need one key per person.
