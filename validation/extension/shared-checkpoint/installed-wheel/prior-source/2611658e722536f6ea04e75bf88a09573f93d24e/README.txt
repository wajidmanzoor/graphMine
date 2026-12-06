Final combined installed-wheel verification at source commit 2611658e722536f6ea04e75bf88a09573f93d24e.
365 cases passed: CPU285 and GPU80, with zero failures, errors, or skips.
All118 packaged Python, JSON, and upstream files byte-match the frozen source; all loaded graphmine modules came from a fresh installation outside the checkout. Native library and installed-package hashes were unchanged during tests.
Reproduce with validate_installed_wheel.py --repo CHECKOUT --head COMMIT --output FRESH_TMP_DIRECTORY --phase prepare, then cpu, gpu, summary.
The harness uses already-provisioned pinned CPU/GPU environments and build tools recorded in the script, without changing shared environments. GPU execution requires actual CUDA device access; the sandbox-hidden-device attempt failed initialization before the successful authorized device-access run retained here.
Seven fixture modules are copied from the frozen commit into an external tests directory; repository conftest is excluded.
Wheel binaries, installed packages, and upstream dependency trees are intentionally not copied into this evidence folder. Package and runtime source/hash identities are recorded in preparation.json, package-file-hashes.json, and summary.json.
