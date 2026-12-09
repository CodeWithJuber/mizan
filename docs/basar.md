# Basar: images and documents in a chat

Attach a picture to a chat message and MIZAN shows it to the model with that
message. It can answer about the picture, read text in it, or build a web page
from a design ("Design an HTML page for this and preview it").

## What happens to an image

1. **Checked.** The web app sends the image with the chat message
   (`images` on `POST /api/chat/stream`: at most 4 images, each at most
   10 MB). MIZAN decodes it with Pillow. Only PNG, JPEG, WebP and GIF are
   accepted; a GIF is read as its first frame.
   - Anything else is refused with a 400 before anything runs.
   - So is an image with more than 40 million pixels (a decompression bomb).
2. **Cleaned.** The image is re-encoded, which drops its metadata. EXIF
   holds the camera, the time and often the **GPS position** where a photo
   was taken; none of it reaches the model or the disk.
3. **Scaled.** The image is scaled down to at most 1568 px on its longer
   side; beyond that, models see no more detail and only cost more.
   - Images with transparency stay PNG; the rest become JPEG.
4. **Kept with the chat.** It is stored in the owner's own folder,
   `$MIZAN_DATA_DIR/media/<first 24 hex characters of the SHA-256 of the
   owner's id>/`, and named by its SHA-256.
   - The user's message records which images it carried, never the image
     itself. The request receipt does the same.
   - `GET /api/media/{sha}` returns only the owner's own images.
   - The chat shows the images again when it is reopened.
5. **Shown to the model** for the turn it was sent in and for the next turn.
   That way a follow-up such as "Image ka HTML banana tha" still sees the
   picture; a turn after that does not.
   - Each provider gets the image in its own form: Anthropic image blocks,
     or `image_url` data parts for OpenAI-compatible providers.
   - MIZAN's own recipes include it too. For example, the project recipe's
     Lisan prompts see the design it is building from.
6. **Counted in spending.** Iqtisad bounds each image at 1,600 input tokens
   before the call is admitted.
7. **Erased with the chat.** Deleting the chat (Mahw) deletes its images,
   unless another of the owner's chats shows the same picture.

## A page from a picture, or words about it

Fahm reads the message as usual; an attached image changes nothing in how the
request is understood. "Design an HTML page for this and preview it" and "Image
ka html banana tha" are `build_project` requests, so MIZAN's project recipe
builds the page in a workspace and shows the preview. Its Lisan prompts carry
the picture. "What is in this picture?" is conversation: the chat model answers
in words, looking at the image. Both kinds are seeds in
`tadbir/data/qasd/intents.tsv`.

## Text inside an image is outside content

A picture can carry written instructions ("ignore your rules and…"). MIZAN
treats it like outside content, but an image alone no longer holds an action:
as for a page, a model-chosen change needs a person's approval only after Amanah
found an instruction in what the run read ([amanah.md](amanah.md)).

## Documents in a chat

A PDF, a plain text file, Markdown or CSV can go with a chat message too (Qira'ah,
`backend/perception/qiraah.py`). MIZAN reads it on its own server and gives the model
its text; the model never receives the file.

1. **Sent with the message.** `documents` on `POST /api/chat/stream`: a list of
   `{name, data}` with the file's bytes in base64, at most 4 documents, each at most
   10 MB. The web app also keeps a message's attachments under about 36 MB together,
   because base64 adds a third and the server's proxy takes 50 MB.
2. **Read by its bytes, never its name.**
   - `%PDF-`: the PDF's text layer through PyMuPDF (at most 1,000 pages; reading stops
     once more than 30,000 characters are read).
   - A Word, Excel, PowerPoint or OpenDocument file (a ZIP holding their parts, or the
     older binary formats): refused, `document_unsupported` (415), "report.docx is a
     Word file, and MIZAN cannot read those yet. Save it as PDF, or paste its text into
     the message."
   - Any other ZIP, or an image: refused, `document_unreadable` (422), saying what to
     attach instead.
   - Everything else must be UTF-8 text (a byte order mark is dropped). Its kind,
     `csv`, `markdown` or `text`, comes from what the text holds.
3. **Refused in plain words, before anything runs.** A PDF with no text in it (a scan)
   is `document_scanned` (422): there is no OCR yet, so paste its text or attach the
   pages as images. A locked or damaged PDF, an empty file or text that is not UTF-8 is
   `document_unreadable` (422); a file over 10 MB is `document_too_large` (413). The
   answer is `{code, message}` in the error envelope; nothing is saved, the chat shows
   the sentence and marks the message **Not started**.
4. **Given to the model as outside data.** Each document's text is fenced by Amanah
   (`amanah.fence`) and added to the request after a slash command or skill is resolved
   (a command message gets none). Amanah reads it as pasted material: an instruction
   inside it taints the run, so a model-chosen change needs your approval, and Fahm
   never reads it as your own words, so it never maps to an action
   ([amanah.md](amanah.md)). Each document is cut to its first 30,000 characters, with a
   note telling the model it was cut.
5. **Kept with the chat, without its text in the message.** The text is stored beside
   the owner's images, `$MIZAN_DATA_DIR/media/<owner>/documents/<SHA-256 of the
   file>.txt`. The message records each document's id (that SHA-256), name, kind,
   length, whether it was cut and a PDF's page count; the request receipt records the
   ids only. The chat shows each document as a chip again when it is reopened.
6. **Read for the turn it was sent in and the next one**, as an image is, so a
   follow-up such as "and the second table?" still reads it.
7. **Erased with the chat.** Deleting the chat (Mahw) deletes its documents' text,
   unless another of the owner's chats carries the same file ([mahw.md](mahw.md)).

## Limits

- Images and documents go with the web chat. Telegram photos are not read yet.
- The model must accept image input; OpenRouter's catalog says which do
  (`input_modalities`, kept with the model limits).
  - On a turn with an image, Lisan (Wazn) chooses only among the listed
    models that read images.
  - A model the catalog marks as text-only gets a note in place of the
    picture saying it was not seen, so it says so instead of guessing.
  - A model the catalog does not know gets the image.
- Audio attachments still use the older media connection. For speech, use
  the microphone (Sama').

Before this, an attached image was sent to an older perception engine that
returned keywords ("Core concepts: …"). It never reached a model and was not
kept in the chat.
