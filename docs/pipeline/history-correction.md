# History correction

Digitized prints and scans carry the date they were digitized, not the date of the scene.

1. **Detect** (local, during the quality stage): CLIP text prompts for "photo of a printed
   photograph", "scanned photo"; visible borders; scanner software or no capture settings; a burst
   of such shots from one camera in a short session.
2. **Quarantine:** flagged assets stay out of recent moments, trips and recaps.
3. **Propose** a date range with evidence: printed date stamp (OCR); album or folder names;
   recognised people with known birth dates (apparent age); neighbouring prints in the session.
4. **Confirm:** a person approves in batches. Nothing is written without it.
5. **Write** `dateTimeOriginal` and local time, lock the property, keep the old value for undo.

**Accept:** detection precision >= 0.9 on a hand-labelled session; proposals checked against a
hand-dated sample; undo restores the exact previous values.
