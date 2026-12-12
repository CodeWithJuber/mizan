# PR J (finished files): live-docs questions

Each needs a web or GitHub check that this session may not make. Asked 11 Dec 2026.

1. python-docx health. PyPI says 1.2.0 is the latest version (checked with
   `pip index versions python-docx`, 11 Dec 2026). How healthy is the project
   (https://github.com/python-openxml/python-docx)? I need the date of 1.2.0, the date of
   the last commit on its default branch, and its open/closed issue ratio. The step-3
   .docx export depends on it. The alternative is writing WordprocessingML by hand with
   zipfile and lxml.

2. Font licences inside PyMuPDF 2.2 (MuPDF 1.28.6). Writing's PDFs embed subsets of fonts
   that MuPDF carries. These were seen in the made PDFs: Noto Naskh Arabic, Noto Nastaliq
   Urdu, Noto Serif, Noto Sans Symbols2, Charis SIL, and Nimbus Mono PS / Nimbus fonts.
   - What licence does MuPDF ship with each of these? Expected: OFL 1.1 for Noto and
     Charis SIL, and AGPL with a font exception for URW's Nimbus fonts, but this is not
     verified.
   - Where does MuPDF state it? NOTICE currently says "URW's Nimbus fonts under the
     licence MuPDF ships them with" until this is answered.

3. OpenRouter image output (step 4, `backend/sinaah/images.py`). Written from memory, not
   checked against live docs, and tested only against a mock:
   - Request: `POST https://openrouter.ai/api/v1/chat/completions` with
     `{"model": …, "messages": [{"role": "user", "content": <prompt>}],
     "modalities": ["image", "text"]}`. Is `modalities` still the field, and are these
     its values?
   - Answer: the picture at `choices[0].message.images[0].image_url.url` as a
     `data:image/png;base64,…` URL. Is that still the shape? Can it come as an `https`
     link instead? MIZAN refuses a link (it never fetches one) and charges the fee.
   - The default model is `google/gemini-2.5-flash-image`. Is that id still listed with
     image output on OpenRouter, and what does one picture cost? The default fee
     `MIZAN_IMAGE_FEE_USD` 0.04 must be at least that price.
   - Does OpenRouter return the cost of an image call (`usage.cost`)? If it does, Iqtisad
     could charge what was spent and not a fixed fee.
