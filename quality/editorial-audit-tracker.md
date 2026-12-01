# Byteseismic Editorial Audit Tracker

Generated: 2026-12-01
Batch size: 50 pages
Current cycle: 8
Current pass complete; no queued pages remain.

## Protocol

- Read first: `quality/editorial-audit-tracker.json`
- Advance command: `python3 scripts/advance_editorial_audit_tracker.py --complete-current`
- Advance only when: Advance the tracker only after the current batch has been meaningfully audited, rebuilt, and prepared for commit.
- Stop after this original-preserving cycle. Pause the daily automation after the final verified commit and push; maintenance requires separate authorization.

## Ordering

Pages are queued deterministically by priority band, then by weakest score, then by severity counts, then alphabetically.

- review: pages with prompt sections needing review or explicit editorial issues
- gap-fill: pages needing stronger examples, texture, or argumentative development
- polish: pages ready for calmer stylistic and pedagogical tightening
- maintenance: remaining pages that still deserve periodic re-reading

## Current Batch

| # | Branch | Page | Priority | Worst | Focus |
| ---: | --- | --- | --- | ---: | --- |

## Upcoming Batch Preview

## Summary

- Tracked pages: 346
- Pages remaining in current cycle: 0
- Estimated batches per cycle: 7

- gap-fill: 63
- polish: 243
- review: 40
