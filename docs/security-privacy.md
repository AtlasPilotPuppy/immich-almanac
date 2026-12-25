# Security and privacy

## Consent
`consent_mode` sets the instance default (`opt_in` or `opt_out`); `almanac.user_setting` overrides
per user. The gateway checks every owner whose data a request carries, before the cache, so
withdrawing applies at once. One refusal blocks a shared contact sheet.

## What may leave the server
Previews or smaller, and the context block. Never originals, emails, or face embeddings.

## Local sensitivity gate
Before any upload, a local check holds back likely nude, bathing, or medical images and documents
that show identity or bank details. When unsure, keep it local. A CLIP-prompt
version holds back many harmless screenshots and papers, and will still miss some private photos. This is not a reliable classifier:
say so to users. Providers may flag innocent family photos of children and retain flagged images
even under zero data retention.

## Family sharing
Adding one user's photos to an album another can see discloses them. Cross-user event albums are
therefore off unless the instance enables them, and each contributor can opt out.

## Sensitive events
Births, accidents, illness, bereavement: stored as sensitive, shown only to the owner, never put
in shared albums or titles automatically.

## Secrets and roles
Keys come from the environment (a secrets manager), never from config files or the repo.
`almanac_ro` cannot read password hashes or write. `almanac_app` cannot touch `public`.
The SQL writer, when built, gets its own role limited to the columns it changes.

## Untrusted content
OCR text, filenames and descriptions are data. Model output is validated against a schema, and
free text from a model is length-limited and never interpreted as a command.
