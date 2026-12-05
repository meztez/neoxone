---
folio: "001"
title: "After the Tutorials"
date: "2026-12-01"
composed_date: "2026-12-01"
slug: "001-after-the-tutorials"
summary: "Why this site stepped away from how-to code posts and made room for scanned paper notebooks alongside the kettlebell routine."
tags: colophon, notebook, analog
concepts: analog, notebook, colophon
readings: bush-as-we-may-think, aurelius-meditations
plate: /images/plate-000-specimen.svg
plate_label: "Plate 00 · Specimen Sheet"
plate_caption: "Placeholder specimen showing the paired plate-and-notes format ready for the first scanned journal page."
---

For a long time, a personal technical blog had an obvious job: write down the fiddly thing you figured out at work—how to size an R container, how to wire up `plumber` OpenAPI docs, why `[[` beats `$`—so future-you and a handful of strangers wouldn't have to rediscover it from scratch.

Language models quietly retired that job. Nobody needs another boilerplate tutorial when any model can explain `requireNamespace()` in two seconds flat. Those older posts are still sitting politely in the [Pre-AI Archive](/archive/) at their original URLs—mostly as a time capsule—but there is no point writing more of them.

What still feels worth putting on a personal corner of the internet is narrower and more physical:

- **Things that actually get used.** [Kettlegrok Gym](/gym/) lives here because I open it between sets, tap an exercise name if I want a quick form reminder, and don't need an app subscription to tell me how to swing a 32 kg bell.
- **Pages that start on paper.** A notebook has no autocomplete and no tabs. The next entries in this journal are built to begin as scanned sheets—ink, sketches, half-finished thoughts—paired with whatever improvised notes belong beside them.

The whole site now builds in under a tenth of a second from plain Markdown and a single Python script, with zero frameworks and zero external scripts. Drop a scanned page into `static/journal/`, add a short Markdown note in `content/journal/`, push to `master`, and it is live.
