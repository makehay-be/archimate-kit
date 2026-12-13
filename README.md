# archimate-kit

Describe your architecture in words, or point your assistant at a document that does, and archimate-kit turns it into an ArchiMate diagram. Your assistant drafts the model as a JSON spec. The kit lays out the boxes, routes the lines and checks the result: it counts crossings and makes sure every nesting stands for an allowed relationship. You review the diagram before it goes into your document.

![An ArchiMate view of online appointment booking](docs/readme-example.svg)

*Its spec, [docs/readme-example.json](docs/readme-example.json), places the boxes by hand; the kit routes and checks the lines.*

The repo is `archimate-kit`, the marketplace `makehay-be`, the plugin `archimate-kit` and the skill `view`. In Copilot the skill is called `archimate-view`.

## Requirements

- Python 3.11 or newer, standard library only: no pip, no network. On macOS the system Python (3.9) is too old; get a newer one from [Homebrew](https://brew.sh) or [python.org](https://www.python.org/downloads/).
- Optional: `rsvg-convert` (librsvg), for a PNG preview of each diagram.

To check your machine, run this from a clone of the repo:

```bash
python3 plugins/archimate-kit/skills/view/scripts/archimate-view.py --doctor
```

Exit 0 means ready. Exit 1 means it works, but makes no PNG, so you check each diagram yourself. Exit 2 means it will not run here.

## Install

**Claude Code:**

```bash
claude plugin marketplace add makehay-be/archimate-kit
claude plugin install archimate-kit@makehay-be
```

**GitHub Copilot** reads skill folders from disk. Clone the repo and copy the skill:

```bash
git clone https://github.com/makehay-be/archimate-kit.git
cd archimate-kit
./install.sh
```

`./install.sh <path>` installs into one project's `.github/skills/` instead, and `./install.sh --uninstall` removes your personal copy.

**Cowork:** under **Customize → Plugins**, add the marketplace `makehay-be/archimate-kit` and install `archimate-kit`.

Coming from 0.x, when the plugin was called `archimate-svg`? See [Upgrading from 0.x](CHANGELOG.md#upgrading-from-0x).

## Your first view

Describe the architecture, or say where it is described, and name the document for the view:

- *"Add an ArchiMate view to docs/booking.md: patients book through our portal, which uses the clinic system on our cloud platform."*
- *"Turn the architecture section of design.md into an ArchiMate view."*

The assistant drafts the model, saves it as a spec next to your document and draws the diagram. Then it stops at the **review gate**: you see the diagram and any open modeling questions before anything touches your document. It proposes the model; you decide. After your OK, it embeds the diagram, with a short introduction and a legend. Say "model first" to see the model as a table before anything is drawn.

## Without an assistant

The scripts work on their own. From a fresh clone, copy the example spec to a temporary folder and draw it:

```bash
git clone https://github.com/makehay-be/archimate-kit.git
cd archimate-kit
cp plugins/archimate-kit/skills/view/references/examples/order-process.json /tmp/
python3 plugins/archimate-kit/skills/view/scripts/archimate-view.py /tmp/order-process.json --view
```

Then open `/tmp/order-process.svg` in a browser.

`--view` rewrites the spec in place, adding the nesting and any relationship a nesting needs, and writes `<name>.svg` next to it, over any file of that name. That is why you work on a copy.

The report ends with a `RESULT` line. Exit 0 means green; 1, findings, each with its remedy; 2, a bad spec or call. Even with findings you get the SVG and, given a rasterizer, a PNG.

The commands below shorten the script to `archimate-view.py`; run it with the full path, as above. To put a diagram into a Markdown document, run `archimate-view.py spec.json doc.md --embed`. `--help` lists every mode.

## Write a spec

The smallest useful spec is a server with its database:

```json
{"title": "Order database",
 "desc": "The order database and the server it runs on.",
 "elements": [
  {"id": "server", "type": "Technology_Node", "label": "App server",
   "children": [{"id": "db", "type": "Technology_SystemSoftware", "label": "PostgreSQL"}]}],
 "relations": [
  {"from": "server", "to": "db", "type": "composition"}]}
```

Save it as `/tmp/db.json` and run `archimate-view.py /tmp/db.json --validate`, then `--view`. `children` means nesting: the database is drawn inside the server. The spec must still say how the two relate, here with `composition`. Without that relationship, `--validate` stops with exit 2 and names the relationships it would accept; `--view` adds the first and says so in its `NEST` line. Element types are the Archimate-PlantUML macro names, and `--types` lists them.

A spec without coordinates gets an automatic 2D layout (for a spec with at least one line). To move boxes yourself, first write that layout into the spec with `archimate-view.py spec.json spec.json --pin-layout`, then edit `pos` and `size`. Every key is in the [JSON Schema](plugins/archimate-kit/skills/view/scripts/archimate_kit/data/spec.schema.json).

## Other outputs

- **PNG:** `--view` makes one in the temp folder, given a rasterizer.
- **PlantUML:** `archimate-view.py spec.json --plantuml` prints the whole model, without the layout, as an Archimate-PlantUML block.
- **draw.io:** `archimate-view.py spec.json out.drawio --drawio` writes an editable diagram.
- **Archi:** `archimate-view.py spec.json out.archimate --archi` writes an Archi model; add `--link` for a link that opens it in Archi's online viewer.

## House rules

Write your team's choices (where a diagram goes, how it is embedded, which extra nestings a project allows) in `.archimate-kit/house-rules.md`; [house-rules.example.md](plugins/archimate-kit/skills/view/references/house-rules.example.md) is a starting point. Its rules override the defaults.

## Learn more

- [SKILL.md](plugins/archimate-kit/skills/view/SKILL.md): what the assistant does, step by step
- [The examples](plugins/archimate-kit/skills/view/references/examples/), with their diagrams
- [docs/permissions.md](docs/permissions.md): what the skill runs and touches, and which approvals to expect
- [docs/performance.md](docs/performance.md): what a run costs and how long it takes, how clean the layout is, and how much the assistant reads
- [openspec/specs/](openspec/specs/): the current behavior of each part, with its options, exit codes and messages; a test checks that the specs keep up with the code
- [CONTRIBUTING.md](CONTRIBUTING.md): how to contribute
- [MAINTAINING.md](MAINTAINING.md): tests and releases

## License

Copyright © 2026 Make Hay BV, under the [GPL-3.0-or-later](LICENSE); see also [NOTICE.md](NOTICE.md). The diagrams, specs and exports you make with it are yours, to use as you like.

The icons follow The Open Group's ArchiMate® 3.2 Specification, whose [Reference Cards](https://www.opengroup.org/sites/default/files/docs/downloads/n221p.pdf) are free to download.
