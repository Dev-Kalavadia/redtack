# Contributing

Build with Blood 0.0.27 and Python 3.9 or later. Run `make test` from the checkout. All test data must be synthetic. Do not attach real chat exports, scheduler paths or local databases.

A change to memory rules should include a positive example, a stale or contradictory input and a cross-scope case. Preserve the separation of human confirmation and untrusted proposals. New adapters should document exactly what they transmit, what they persist and how to disconnect them.

For changes to stored data, include a migration, rollback plan and tests using a fresh synthetic database. Keep runtime dependencies limited to the Python standard library and the compiled Blood executable.
