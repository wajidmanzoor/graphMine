# Tentō vendoring: Phase 1 verification

Verified **2026-11-30 UTC** on `development`. The tested code revision is
`6b0b831e8358c48dd2ca8006115bf018d77b1078`; subsequent changes in this phase are
documentation only. Phases 2 and 3 await the owner's approval.

## Changes and source identity

| Commit | Change |
| --- | --- |
| `57487950` | Unmodified, trimmed `ladybug/` export; remove GraphMine's private submodule/gitlink. |
| `6f5be097` | Apply patches 0001 and 0002 verbatim to ordinary source, then remove the patch files. |
| `6b0b831e` | Direct CMake/Ninja build, content-hash verification, wheel/runtime manifest checks, credits, build guide and regression tests. |

The owner confirmed Zachary Zhao's permission for public copying before the
export. The supplied archive identifies upstream commit
`62e124217e2c0f82e327136b5888263e95671fae`. Every retained original blob and
executable mode matched that commit. [SOURCE.md](../third_party/tento/SOURCE.md)
lists exclusions, license details and the future upstream merge procedure.

The vendored directory contains **3,611 tracked files**, including provenance,
totaling approximately **47.8 MB (45.55 MiB)**. All 24 upstream license/notice
files are preserved unchanged and included in the wheel. The new source contains
no RFC1918 IPv4 addresses. Large upstream test fixtures and unrelated projects
were excluded; bundled engine dictionaries and dependencies were retained.

The only additional native build adaptation is four CMake output paths, moved
to the binary directory. Strict JSON, temperature zero, thinking off, admission,
priority, answer retention and the shared query budget retain the original
reviewed patch implementations. Neo4j read/write enforcement was not changed.

The package is `graphmine-tento==0.1.0+62e124217e2c.gm3`. The version increment
distinguishes its content-hash manifest from the earlier `.gm2` patch manifest.
The loader rejects mismatched or missing source identities before native import.

| Artifact | SHA-256 |
| --- | --- |
| Vendored `ladybug/` tree | `53297f16a8c0b4d7c47f48d8c9a92310c4c174591dfbd3f2bbfe5f7e05fe0d6f` |
| Built native extension | `b4b2e390f7e257e30fe9d0c2ab79cab9dbb5e8b347ff02152703aa0282d18e66` |
| Verified Linux CPython 3.12 wheel | `9b5c6b8465003cb7006982c67d91f0bb6b99af37c4d9467705b1655265b3267c` |

## Verification

A fresh, shallow **local clone** of `development` contained zero Git links, no
`.gitmodules` and no `.git/modules`. SSH, HTTP and HTTPS Git protocols were
disabled for the build. Python build dependencies were installed normally;
no upstream engine binary or private source was fetched. The builder compiled
the clone's vendored source directly, with output outside the checkout.

The host used Ubuntu 24.04, CPython 3.12.3, GCC 13.3, CMake 3.28.3 and Ninja
1.13.2. Eight compiler jobs built and installed the wheel in **317 seconds**.
The wheel is 10.73 MB, carries the expected manifest and all 24 license notices,
and is specific to this host ABI. The content check passed before and after
the build, and the clean clone was unchanged after testing.

| Check | Result |
| --- | --- |
| `deploy/tento/smoke.py` | Passed; native mock query, no live provider traffic. |
| Vendoring/build identity and workload inventory tests | **16 passed**, 2.76 s. |
| Fresh CPU runtime build, oracles and native completion suite | Build/oracles passed; **175 tests passed**, 6.67 s for completion tests. |
| Complete application CPU suite, semantic wheel installed | **2,292 passed, 55 skipped**, 801.36 s. |
| Semantic, annotation and filter subset of the CPU suite | **188 passed, zero skips**; included in the preceding row. |
| Frontend generated contracts and TypeScript | Passed. |
| Frontend unit tests | **35 passed**, zero skips. |

The CPU suite ran through `tools/run_cpu_checks.py` with fresh CPU artifacts and
disposable evidence. Its recorded source fingerprint remained unchanged. All
tests formerly skipped for a missing source-built semantic extra ran. Native
HTTP checks used controlled loopback providers, including annotations, filters,
answer reuse, budgets and priority. The 55 remaining skips require optional
GPU/native workers or explicitly configured database integrations.

The owner-reported snapshot inspection test passed in this run. A baseline check
at `058c0dac` also passed with its matching `.gm2` wheel; a check using a mismatched
wheel produced unavailable model status. CI's optional-engine assumptions still
need investigation in Phase 2. This phase does not claim that CI is fixed.

## Remaining warnings and limits

The CPU run emitted four warnings: a Starlette/HTTPX deprecation, two asyncio
cleanup warnings containing **“Event loop is closed”**, and a JUnit
`record_property` format warning. The cleanup traces involve
`AnalyticsService._load_capabilities` / `_call` and subprocess transport teardown,
surfacing during an admin-route test. They remain visible for Phase 2; no warning
was suppressed and no failing test was skipped or weakened.

Full browser tests, public documentation CI, semantic CI/cache integration and
the remaining code follow-ups were not run or changed in this phase. No live
model-quality evaluation, production configuration change, deployment, remote
push, history rewrite or force-push was performed.

Raw build logs, wheel, smoke output, JUnit reports and a machine-readable
verification summary are saved outside Git in the local verification archive.
Only this summary is committed. See the [build guide](../deploy/tento/README.md)
for installation and test prerequisites.
