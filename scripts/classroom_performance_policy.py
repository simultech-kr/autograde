"""Server archive pins for the R10.49.39 performance evaluation."""

PERFORMANCE = {
    "standard": "ceb3989d38660d1c12292c756984441da538c5e4cd1956d88f1d8dd83526e9c2",
    "google": "32603aa7cefae8275073ec8536ec934a440b3205563a7e2ca192518c539e4bba",
}

# Only approved pairs of raw standard/Google VM output may appear in the handoff.
# Key is (standard SHA-256, Google SHA-256). The value is the worker count.
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("6b122195a02d8b511d5f0586eb4654ed70d9e7f3b0e2806e1aa8727d4c5433a7",
     "8a4dbdf04ef9ed6434db27ec978755798bfc8c4dd557f831cfede01dba21ba38"): 4,
    ("3f060627125c11cfca47ce58ea074549d83f0dcdd8a3fbfc53c03e06d0d0d1c0",
     "70a725cd9f9d6fa3ebdaed9b19ccad9247d9d5fd670f9b8d10bb687017a64ede"): 4,
}
BASELINES: dict[tuple[str, str], int] = {
    ("f9fa11d5b9e916aa3ae9a045714224b4c75eb6a15b1afd123681ef25115ecddb",
     "669380c6bb6fe35efb32149cc6abe9962b4eb803b034506cb94091e36e53b7f5"): 4,
}
