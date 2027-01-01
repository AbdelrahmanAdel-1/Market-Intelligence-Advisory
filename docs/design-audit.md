# Design audit (Part 5)

How the app was checked for layout, readability and accessibility problems, what was found, what was fixed, and the
scores before and after, in English and Arabic. Screenshots are outside git in `D:/MIA-screenshots/`.

## Method

- **Script:** `dashboard/scripts/design-audit.mjs`. Runs against the production build, signed in, with real data.
- **877 states per round:** 21 pages, each in many states:
  - widths 360 to 2560 px, plus 1366×768;
  - browser zoom 125 %, 150 % and 200 %;
  - Dalil closed, minimised, default, wide and full width;
  - sidebar open and collapsed;
  - dark and light themes;
  - English and Arabic;
  - Dalil open on a phone and on a tablet.
- **Checks in every state:**

  | Severity | Check |
  |---|---|
  | Critical | sideways page scroll |
  | Critical | content hidden under the header, footer or Dalil |
  | Critical | console errors |
  | Major | clipped text |
  | Major | overlapping elements |
  | Major | layout shift over 0.1 (CLS) |
  | Major | axe WCAG 2.2 AA failures (contrast, names, labels) |
  | Minor | tap targets under 44 px on touch widths |
  | Minor | a second scrollbar inside the page |
  | Minor | cards of unequal height in one row |

- **Screenshots:** reviewed by eye for what a script cannot judge: reading order in Arabic, wrapping, visual balance.
- **Score per page and language:** the average over that page's states. Each state starts at 10:
  - −3 if it has any critical problem;
  - −1.5 if it has any major problem;
  - −0.5 if it has any minor problem.

  A page scores 10 only if no state has any problem. The score is mechanical on purpose, so before and after are
  compared the same way.
- **Arabic before Part 4 finished:** most page bodies were still English in Arabic mode. The script cannot see that,
  so the "AR before" column also shows the score capped at 6 where the page body was English (marked *). A page that
  half-speaks the reader's language is not usable.

## Rounds

Counts are states (out of 877) with at least one problem of that kind.

| Check (severity) | Before | Round 2 | Round 3 | Final |
|---|---:|---:|---:|---:|
| Sideways scroll (critical) | 0 | 0 | 0 | 0 |
| Hidden under header, footer or Dalil (critical) | 109 | 36 | 0 | 0 |
| Console errors (critical) | 8 | 0 | 0 | 0 |
| Clipped text (major) | 0 | 0 | 0 | 0 |
| Overlapping elements (major) | 243 | 6 | 1 | 0 |
| Layout shift over 0.1 (major) | 73 | 12 | 12 | 0 |
| axe WCAG 2.2 AA failures (major) | 129 | 70 | 36 | 0 |
| Tap target under goal (minor) | 812 | 451 | 90 | 9 |
| Second scrollbar inside the page (minor) | 58 | 58 | 58 | 58 |
| Unequal cards (minor) | 0 | 0 | 0 | 0 |

"Final" is round 4, a full run of all 877 states on the build after Part 4. Three pages were then fixed and audited
again: the company page, news insights for one company, and Rankings. Their new results replace theirs in
`D:/MIA-screenshots/results-final.json`.

### What was fixed, by round

**Round 1** (commit a9bd1cc):
- **Tap targets:** 44 px controls on touch widths; 24 px minimum for standalone links everywhere.
- **Contrast:** darker primary buttons.
- **Layout shift:** sidebar width drawn by the server (CLS 0.13–0.68 → 0).
- **Names:** collapsed-sidebar links named for screen readers.
- **Dalil:** the page dims when Dalil's panel covers it, instead of hiding content under it.
- **Bugs found on the way:**
  - rare wrong-language text and hydration errors under load;
  - API "database not reachable" under load (connections now capped).

**Round 2** (4053e11):
- **Tap targets:** every control and standalone link at least 24 px (44 px on touch).
- **Arabic sign-in:** the logo is no longer under the language switch.
- **Contrast:** the selected segment and the review items pass AA.
- **Names:** link names now contain their visible words.

**Round 3** (4c5c7ce):
- **Heatmap:** cells pass AA contrast in both themes (fill capped, one text colour).
- **Replay:** button names contain their visible words.
- **Sign-up at 125 % zoom:** the form clears the language switch.
- **Tap targets:** news pagination 44 px on touch; ranking action links at least 24 px wide.
- **Layout shift:** the phone Watchlists/Alerts placeholder keeps the footer off screen (CLS 0.114 → 0.071).

**Round 4** (this commit):
- **Tap targets:** links drawn as boxes are 44 px wide on touch:
  - company and news-company switchers;
  - "Any reason" filter chip;
  - alert hit chips;
  - news counts in the Rankings table.
- **Slider:** the replay slider takes a 24 px band (44 px on touch).
- **Heatmap:** the colour legend reads left to right like the grid it describes.

## Scores (0–10) before and after

Before = first audit, before round 1. After = final results. A * marks an Arabic page whose body was still English
before Part 4 finished: capped at 6 (see Method).

| Page | EN before | EN after | AR before | AR after | states (EN / AR) |
|---|---:|---:|---:|---:|---:|
| Overview | 8.6 | 10.0 | 8.6 | 10.0 | 35 / 8 |
| Rankings (replay) | 7.4 | 10.0 | 7.4 | 10.0 | 35 / 8 |
| Rankings (heatmap) | 8.3 | 10.0 | 8.0 → 6.0* | 10.0 | 35 / 6 |
| Model comparison | 8.1 | 10.0 | 5.8 | 10.0 | 35 / 8 |
| Explainability | 7.7 | 10.0 | 8.4 → 6.0* | 10.0 | 35 / 8 |
| Companies | 9.1 | 10.0 | 9.5 → 6.0* | 10.0 | 35 / 6 |
| Company page | 9.1 | 10.0 | 9.5 → 6.0* | 10.0 | 35 / 8 |
| Compare | 9.1 | 10.0 | 9.5 → 6.0* | 10.0 | 35 / 6 |
| News insights | 8.3 | 10.0 | 8.5 → 6.0* | 10.0 | 35 / 6 |
| News insights: market | 9.1 | 9.9 | 9.5 → 6.0* | 9.8 | 35 / 6 |
| News insights: value | 7.6 | 10.0 | 7.0 → 6.0* | 10.0 | 35 / 6 |
| News insights: company | 8.6 | 10.0 | 9.0 → 6.0* | 10.0 | 35 / 6 |
| Articles | 9.1 | 10.0 | 9.5 → 6.0* | 10.0 | 35 / 8 |
| Quality checks | 8.0 | 10.0 | 8.0 → 6.0* | 10.0 | 35 / 6 |
| Data | 5.9 | 9.5 | 6.0 | 9.5 | 35 / 6 |
| Watchlists | 7.7 | 10.0 | 7.2 → 6.0* | 10.0 | 35 / 6 |
| Alerts | 9.1 | 10.0 | 9.5 → 6.0* | 10.0 | 35 / 6 |
| Settings | 9.1 | 10.0 | 9.5 | 10.0 | 35 / 8 |
| Sign in | 9.9 | 10.0 | 9.2 | 10.0 | 35 / 8 |
| Sign up | 9.9 | 10.0 | 9.3 | 10.0 | 35 / 6 |
| Not found | 9.5 | 10.0 | 9.5 | 10.0 | 35 / 6 |

**Lowest page after:** 9.5, the Data page in both languages. Its two large tables (EGX100 membership and news coverage)
scroll inside their own frame by design, so 150 rows don't push the rest of the page away. The audit counts that
second scrollbar as minor. It stays: the alternative is a 4,000 px page.

**News insights: market (9.9 / 9.8):** a few filter chips are 44 px tall but under 44 px wide at phone width. This is
minor, and they pass WCAG AA (24 px).

**Result:** target met. No page is under 9 in either language; 0 critical and 0 major problems remain.

## What a script cannot see (screenshot review)

Each round's screenshots were read by eye, in both languages and themes. What the script missed:

| Finding | Severity | Status |
|---|---|---|
| Arabic sign-in: the logo sat under the language switch | major | fixed (round 2) |
| Sign-up at 125 % zoom: the form's heading touched the language switch | major | fixed (round 3) |
| Heatmap cell numbers hard to read on mid-tone cells | major | fixed (round 3) |
| Arabic pages: most page bodies in English (Part 4 incomplete) | major | fixed (Part 4, 0431653) |
| Heatmap colour legend reversed in Arabic while the grid runs left to right | minor | fixed (round 4) |
| Quality checks, Arabic: "fixed by" line left in English (API text reworded before lookup) | minor | fixed (round 4) |
| Data page, Arabic: the review column headers wrap to 3–4 lines at 1440 px (longer month names) | minor | fixed (Part 6): two lines of short month names, full name in a tooltip; checked at 1400, 1024 and 390 px |
| Full-page screenshots show the footer mid-page | none | screenshot artefact of a fixed element, not on screen |

Signs and digits in Arabic were checked by measuring positions in the page, not by eye: an earlier eye check misread
them. Signed numbers and percentages sit left to right, inside Arabic sentences, in the right place.

## Honest limits

- The scores measure automated checks plus the listed eye review, not taste. Two people can still disagree about
  spacing and density.
- Arabic was reviewed by the same team that wrote it. `docs/arabic-review.md` has the back-translation pass; a native
  reviewer outside the team has not read every page.
- Not audited: Safari and Firefox (Chromium only), real phones (emulated widths and touch only), Windows high-contrast
  mode, and screen-reader reading order beyond what axe checks.
