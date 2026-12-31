"""Only original R10.49.44 installers and observed same-boot pairs are allowed."""

QUIZ = {
    "standard": "fa8caf461f6e9825f7f892be54f45ba8a20133f64879cc6477ffb9c2c612bc2b",
    "google": "5758131f49be93449d7b4d9e6a30be730931720ecca5a3df13503c45ba04625c",
}

# SHA-256 pairs of standard and Google-edition measurements, mapped to worker count.
MEASUREMENTS: dict[tuple[str, str], int] = {
    ("02cbf7057e52b15906fb72f83fb19824ca749679e13b699a37f87852d56bceff",
     "b6cc37fe2e676cb691f00eeb1fa1aa7bff11c6613ca853ca30c2ebb0ff55c42e"): 4,
    ("faa06494684deec9b0310f7ee41d1eae1806c60d4ce59f7aed1d5960810e765b",
     "5959bd613ce8d46a568fc91b4a01eee3709248d95d8ea9beb73109506b106a0c"): 8,
}
