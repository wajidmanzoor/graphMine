Final combined installed-wheel verification at corrected source commit4156d2a9b72ba02445e7ffdcf3ce7d719ab87b64.
365 affected-library fixtures passed: CPU285 and GPU80, zero failures/errors/skips. Nine additional default-selection regressions passed against the installed package; counted separately.
All118 packaged Python, JSON, and upstream files byte-match the frozen source; all loaded graphmine modules came from a fresh installation outside the checkout. Native library and installed-package hashes remained unchanged.
Reproduce with validate_installed_wheel.py --repo CHECKOUT --head COMMIT --output FRESH_TMP_DIRECTORY --phase prepare, then cpu, gpu, summary.
The harness reuses pinned CPU/GPU environments and recorded build tools without changing shared environments. GPU execution requires actual CUDA device access.
Affected fixture modules are copied from the frozen commit into an external tests directory, excluding repository conftest. The default-regression summary records its source hash and exact selected-test command.
The prior2611658e historical report is retained under prior-source/. Wheel binaries, installed packages, and upstream dependency trees are not copied.
