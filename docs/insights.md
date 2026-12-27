# Registry insights

Use **Insights** in the sticky navigation. On narrow screens, swipe horizontally through the links. Choose **Healthcare Lab** to return to the overview.

## Two independent sources

Named analysts and administrators see the workspace registry. A new registry starts empty. **Explore example** switches to 691 fictional cases from 2023–2025. **Return to workspace** restores the live view. The read-only offline demo uses only the example. Its 60 laboratory records are a separate dataset.

The example is generated deterministically in memory, without a database write, API call or patient identifiers. It illustrates the interface and has no epidemiological meaning.

## Compare cohorts

Select a diagnosis year, category, stage and treatment status. Filters apply together, including to the prior year. Clear filters retains the year and chart interval. In the example, choose 2025, Lung, III and Completed to isolate one case in Q1.

- The executive summary and funnel describe the selected year. Registered, started and completed are nested case counts. Filtering by treatment status changes all denominators.
- Monthly and quarterly charts group cases by diagnosis month. Annual mode shows up to five calendar years ending in the selected year. Zero means no matching registrations in the dataset. Future periods are omitted.
- Each year uses the stage and status recorded by 31 December or the current UTC date, whichever comes first. An incomplete year is labelled and compared with the full prior year.
- Rates use the [annual report definitions](registry.md#counting-rules). Differences are percentage points. Counts are summed before division. A dash indicates an empty denominator. Graphs use the most recent recorded stage at the cutoff, without inferring clinical stage.

## Data access

GET `/api/registry/insights` requires the same named roles as the registry. It returns a UTC as_of date and groups by diagnosis year, month, category, stage and treatment status. Each group contains case, due-visit and attended-visit counts. The endpoint excludes patient IDs, actor names and individual event histories. No migration is required.

Run `node --experimental-strip-types --test cohorts.test.mjs` in the frontend directory with Node 22.18 or later. Chrome checks exercise the hosted and offline dashboards, including sticky navigation and anchor offsets.
