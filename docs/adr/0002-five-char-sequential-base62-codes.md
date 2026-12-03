# Five-character base62 Short Codes from a sequence

Short Codes are five characters of base62, allocated by encoding the next value of a PostgreSQL sequence. The sequence starts at `62^4` so every code is exactly five characters with no padding.

Alternatives considered: random 5-character codes (cannot grow — at 50% fill of a 916M space birthday collisions dominate, so it tops out near 90M codes, and every allocation needs a collision check); random 8-character codes (218T space, but 60% longer and still needs collision handling and a `SELECT`-then-`INSERT` race); UUIDs (36 characters, unusable in an ad).

Consequences:

- Collisions are structurally impossible. Deriving a code is pure arithmetic, so creation never reads before it writes.
- The namespace expands by itself. Value `916,132,832` encodes to `00000` at six characters, so growth requires no migration, no re-encoding, and no change to stored rows. At 164,000 Links/day the five-character space lasts ~15 years, so this is expected to stay theoretical.
- Codes are sequential and therefore enumerable: anyone can walk the namespace and scrape the inventory. Accepted because Short Links are public URLs, there is no private data behind a Click Count, and the alternative costs a collision check on every creation.
- `api`, `admin`, `health`, `static` and `media` are excluded from allocation, since they are five characters of base62 too.
