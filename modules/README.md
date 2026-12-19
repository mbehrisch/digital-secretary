# Topic modules

One folder per module, each with a `manifest.yaml`. The contract (what a
manifest may hold and how it is checked) is in `backend/app/modules.py`:

- `doc_types`: what the reader can recognise, ids `<module>.<name>`
- `reader_hints`: vocabulary for the reader, added to its context
- `calendar_rules`: recurring deadlines (monthly, quarterly, yearly), switched
  on per company or person on the Modules screen
- `thread_templates`: a thread title and a checklist of steps

Modules now: `taxes/` (taxes and government) and `company-admin/` (KvK, UBO
register, annual accounts, resolutions). A letter that fits neither goes to the
built-in "general" module. Due dates in the rules are the standard Dutch ones;
Michael checks them when he signs off a module.
