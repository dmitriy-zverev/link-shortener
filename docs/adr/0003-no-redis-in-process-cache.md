# No Redis: in-process cache and in-process click buffer

The whole service runs on one $10 VPS with PostgreSQL on the same disk. Redis is not deployed. The short-code resolution cache is Django's `LocMemCache` inside each worker, and Click counts accumulate in a dictionary in each worker before being flushed to PostgreSQL once a second.

The usual argument for Redis is that it separates the cache from the database. That argument does not apply when both processes are on one box behind one power supply: a crash takes the cache, the buffer and the database together, so Redis buys no durability, only a network hop, a second thing to monitor, and ~50 MB of RAM that PostgreSQL can use.

The cost is that the cache is per worker. An edit or delete is visible to the worker that served it immediately, and to the others within the 60-second TTL. For a link shortener that window is acceptable; it is documented in the spec rather than engineered away.
