# No frontend build step: Pico CSS, vendored and inlined

The UI is four server-rendered pages — sign in, register, the Links list, and
the create form. There is no Node in the repository, no `package.json`, no
bundler, and no step between editing a template and deploying it. Styling comes
from Pico CSS 2.1.1 (MIT), stored at
`link_shortener/core/templates/core/vendor/pico.min.css` and pulled into
`base.html` with `{% include %}` inside a `<style>` block. Our own CSS is 89
lines: theme tokens, the top bar, the create form, message and error surfaces,
the Retire button, and a 25-line card layout.

The reason is the deployment, not taste. Production is uvicorn behind nginx on
one VPS, and nginx serves no static files: there is no `location /static/`, the
Dockerfile never runs `collectstatic`, and `/static/` answers 404 in production
today. A separate stylesheet would therefore have required a static pipeline
before it could render a single page.

Rejected alternative: **Tailwind with a build step.** It puts Node in CI and in
the Docker build, and adds an artifact that must be rebuilt whenever a class
changes. For four templates and one table, that toolchain never amortises.

Rejected alternative: **Tailwind Play CDN.** Zero build, but it ships ~120 KB of
JavaScript to every page, styles appear only after that script runs (a visible
flash of unstyled content), and Tailwind's own documentation says not to use it
in production.

Rejected alternative: **a static pipeline plus a classless framework.** Correct
in the long run, and it would fix Django admin's unstyled production pages, but
it is a deployment change that has to be verified on the VPS; the UI does not
need it yet.

Consequences:

- **Every UI response carries the stylesheet**: 83 KB raw, 11.7 KB gzipped.
  There is no separately cacheable CSS file and no tree-shaking; the whole
  framework ships. Redirects are untouched — they return no body.
- **Nothing is fetched at runtime**, so the UI renders identically in
  `runserver`, in the Docker stack, and on the VPS, works offline, and cannot be
  broken by an ad blocker or a CSP that blocks third-party hosts.
- **Dark mode is not entirely free.** Pico switches its surfaces and text on
  `prefers-color-scheme`, but our accent (`#4338ca`) is about 2.3:1 on the dark
  surface, so it needs a lighter counterpart and a dark `--pico-primary-inverse`.
  The message and error colours likewise have a dark palette. That is a
  `@media (prefers-color-scheme: dark)` block of about 12 lines, not zero.
- **The card breakpoint is 768px, not 640px.** Pico caps its container at 510px
  below 576px and at 700px below 768px; a five-column table does not survive
  700px, so rows become cards at Pico's own breakpoint rather than an arbitrary
  one.
- **`{% include %}` runs the vendored file through Django's template lexer.** A
  future `{{`, `{%` or `{#` in that CSS would fail at render time rather than as
  a CSS error. The file contains none today; check after any upgrade.
- **Upgrading Pico means replacing one file.** There is no lockfile, no
  transitive dependency, and no advisory feed to watch.

If the UI ever grows past a handful of pages, or admin styling becomes a
requirement, revisit this: the static pipeline is the natural next step, and
this ADR is the thing to supersede.
