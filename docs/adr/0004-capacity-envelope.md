# Capacity envelope: 164,000 Links/day, 800 Clicks/s

The service is provisioned for **164,000 new Links per day**, **~3.3M Clicks per day** (38/s average), and a **ceiling of 800 Clicks/s** at 80% busy on one 4 vCPU / 8 GB / 80 GB VPS. Creation is refused with `507` above the storage ceiling rather than allowed to fail unpredictably.

The hard constraint is disk, not CPU. At 5 years and a lean ~200-byte row, 60 GB of usable disk holds ~299M Links — exactly 164,000/day for five years. Clicks at the brief's 20:1 ratio then need 20x less CPU than the box provides. Storage binds the design; the box is idle.

Rejected alternative: the brief's 90,000,000 Links/day. That is 82 TB of Links alone at 500 bytes, and 32 TB even after the row is shrunk to 200 bytes — arithmetically impossible on any disk a small company will buy, and inconsistent with the brief's own 20:1 read ratio, which would imply 20,833 Clicks/s average while the brief states 8,100/s peak. Honouring 5-year retention while honouring that volume is not a trade-off that exists.

Rejected alternative: 5-year retention with the brief's 8,100 Clicks/s peak. That is 7 boxes and roughly $55/month of capacity for a burst that happens for a few minutes a year.

Consequences: the row shape is deliberately lean (see the spec), the 500-byte-per-record figure from the brief is treated as an upper bound rather than a target, and any change to expected volume must revisit this ADR before it revisits the schema.
