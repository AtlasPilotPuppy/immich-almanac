# Security policy

Almanac reads a private photo library, so please report problems in private: on GitHub under **Security → Report a vulnerability**, not as an issue.
Leave out real photos, names, keys and addresses; describe how to see the problem with invented data. This is a small project: expect an answer within some days, not hours.

Only the latest state of `main` gets fixes.

What is protected and how, and what is not: [security and privacy](docs/security-privacy.md). Known limits:

- The filter for private photos is a guess and misses some.
- Everybody let in may do the same, starting a paid run within the budget included. Let in only people you trust.
- The page and the worker both know the secret that opens the stored Immich keys.
- People type their Immich password into the page: put it behind HTTPS.
