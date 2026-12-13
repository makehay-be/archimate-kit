# Archi-native export

> **What this is.** The optional Archi route, taken whole from the procedure. Read this file only when the user wants to make the model editable, verifiable or shareable (Archi Online, Archi desktop). The procedure refers here from [`../procedure-red.md`](../procedure-red.md) §10.

## 10. Archi-native export (optional, not part of the check chain)

Besides the SVG diagram (the required deliverable of this procedure), the same spec can also be translated to Archi's own native `.archimate` format, so the user can further verify or edit the model in Archi Online (`archi-online.com`) or the Archi desktop app. This is **not** a replacement for the diagram and not an extra step in `../procedure.md` §7: offer it only when the user asks for it or explicitly says they want to adjust the model interactively.

```bash
python3 <S>/archimate-view.py spec.json out.archimate --archi
python3 <S>/archimate-view.py spec.json out.archimate --archi --link   # also prints an archi-online.com/?mode=viewer#m=... link
```

- Reuses the same `validate()`/`layout()`/`route_of()` as the generator itself: no second layout engine, so by definition no visual difference from the SVG diagram.
- All 63 element types from `TYPES` and 10 of the 11 relationship types from `RELATIONS` get their own Archi class, from the `archi` field in `scripts/archimate_kit/data/archimate-3.2.json`; `association` (`archi: null`) goes through the fallback to `AssociationRelationship` (see the script's docstring for the evidence).
- `--link` generates a shareable viewer link that carries the **entire** `.archimate` document itself (deflated + base64url in the URL fragment, the same mechanism as Archi Online's own "Share" button), so no upload is needed. Always show such a link as a hyperlink with meaningful text (for example the file name), never as bare URL text in a chat message: otherwise the risk of corruption in transit with such a long string is real.
- Full background, known remaining errors (sub-pixel anchor precision) and the architectural motivation: see the module docstring of `archimate_kit/exporters/archi.py`.
