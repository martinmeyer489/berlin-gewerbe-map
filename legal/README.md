# Impressum und Datenschutz

Not published until the owner fills them in. `seo.py` refuses to publish a page that still has `[[…]]`.

1. `cp impressum.example.html impressum.html` and the same for `datenschutz` (both are git-ignored).
2. Replace every `[[…]]`, delete the notes, and have the text checked.
3. Set `"legal_pages": true` in `web/public/site.json`, run `python3 seo.py`, then rebuild `web/` so the map links to them too.
