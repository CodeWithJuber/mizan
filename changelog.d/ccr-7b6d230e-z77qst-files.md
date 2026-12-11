### Added
- Finished files: MIZAN makes no picture of Allah, a prophet, an angel or a companion of the Prophet. The check (`depiction_in_image`) is not a setting and has no administrator override; it runs before any fee is held and again before any request is sent, in English, Roman Urdu, Roman Hindi, Urdu, Hindi and Arabic, with every name citing its ayah or hadith (`scripts/build_depiction.py --check`). It fails closed (`depiction_check_unavailable`).
- Finished files: MIZAN makes no picture of a person, an animal or the god of any religion (the owner's decision of 11 Dec 2026; Bukhari 5950, 2225, 3225, 3322). Code `figure_in_image`, no setting, before any fee and again before any request; every image request also asks the model for no people, no animals, no faces, no figures. The word list is derived from Open English WordNet 2025 (`scripts/build_figures.py --check`); other scripts are read through Qamus, which does not know many everyday nouns, so the check is strongest in English (see `docs/files.md` for the measured limits).

### Changed
- A quoted title, caption or sign is text, not a depiction: a book cover titled "Stories of the Prophets" with only a pattern is drawn.
