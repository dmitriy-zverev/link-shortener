# URL Shortener

Marketing turns campaign destinations into short links; a visitor clicks one and is sent to the long URL; the click is counted.

## Language

**Link**:
A stored record that pairs a Short Code with the long URL it resolves to.
_Avoid_: URL record, redirect entry, mapping

**Short Code**:
The opaque token that identifies a Link inside a Short Link. Not derived from the long URL.
_Avoid_: slug, key, hash, token

**Short Link**:
`sho.rt/<Short Code>` — the address a campaign publishes.
_Avoid_: short URL, tiny URL, shortened link

**Redirect**:
The response that sends a browser from a Short Link to the Link's long URL.
_Avoid_: forward, bounce

**Click**:
One browser request for a Short Link that produced a Redirect. Repeated requests from the same visitor are separate Clicks.
_Avoid_: visit, hit, view, impression, open

**Lookup**:
Resolving a Short Code to its Link. A Lookup answers a Click but is not a Click — a Lookup may miss.
_Avoid_: read, fetch, query

**Click Count**:
How many Clicks a Link has received. Aggregate only — there is no record of any individual Click.
_Avoid_: stats, analytics, views, traffic
