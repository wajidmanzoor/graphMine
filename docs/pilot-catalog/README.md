# Pilot catalog

The December 21, 2026 edition describes the catalog used by the pilot application. The native API reference is generated separately from the public source checkout. The two can differ while a release is under evaluation.

The documentation build reads the pilot catalog, family guides, taxonomy, explorer and backend table in this folder. It serves each contract from its matching catalog entry. The source checkout retains its own generated files and tests under `docs-src`.

For an update, export these files together from the validated pilot documentation build. The JSON includes the native implementation digest and the hashes of the catalog inputs. Only public references belong here. Run the documentation workflow and compare the served catalog with the new release before publishing.
