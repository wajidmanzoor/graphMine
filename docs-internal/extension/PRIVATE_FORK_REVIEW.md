# Private fork: approved source form and remaining license review

**2026-12-06 update:** S3 inclusion was approved by the user after the review
list and gate were explained. The reviewed private gitlink is now present on
`ext/3-high-cugraph-fork`. Source provenance findings below remain unresolved,
but permission to perform the integration is no longer pending. Initial native
GPU probes passed for unchanged CuPlex CSR counting and FastQC search plus
maximality filtering, compiled against pinned RMM/RAFT 26.10 without linking
libcugraph. Public GraphMine completion is tracked in STATUS.md.


## S2 decision

On 2026-12-05 the user answered **“private submodule”**. S2 is approved for
`git@github.com:yanlab19870714/cugraph-gthinker.git`. Do not request this decision
again. The proposed immutable pin is
`5cd7e8af7b4873c6c9b102dd322387c3ab2e4f3e` (`maximal-kplex`), with tree
`fb72f4a39d91cb3708a6acec5cf2ab0b4b5d6972`.

The intended path is `library/third_party/cugraph-gthinker/upstream`, with
`PROVENANCE.json` beside it and optional `GRAPHMINE_WITH_CUGRAPH_GTHINKER=OFF`.
GraphMine would commit the Git reference and its own adapters; building this
dependency would require access to the private repository. This approval does
not authorize publishing a copy of private source in GraphMine.

The initial inspection branch `ext/3-high-cugraph-gthinker` started at
`expandLib` commit `1b1fb993bb3849422c6023aaac3b01ca8edb50b8`.
The subsequent authorized integration uses a private gitlink, with GraphMine
adapters and execution evidence recorded in
[high_private_fork_checks.json](high_private_fork_checks.json). This source
review retains its original provenance findings; it is not itself a build test.

## S3 findings at the proposed pin

The fork's root `LICENSE` is Apache-2.0 (SHA-256
`063672caf44c3db40901b3bae61f3e7174fe5777fbb550edc92ada2ad8d62877`). Its new wrapper
files also carry Apache-2.0 notices. However, the source explicitly identifies
copied or ported code from the following repositories, whose inspected revisions
contain no license file or license-grant notice. The fork does not include a
separate permission record for those embedded sources. This is a provenance
question; it is not a finding that the fork's authors lack permission.

| CSV ID | Capability added | Verified finding |
|---|---|---|
| 122, `cuplex` | A new `k-plex` problem: exact maximal k-plex **counts**, not materialized sets | `KPLEX_PORT_REPORT.md` identifies `kpx_core.h` and `kpx_s1.h` as verbatim CuPlex-v2 copies. `KPLEX_PORT_LOG.md` identifies `MuhammadShaheer1/Maximal-kPlex-Enumeration`, branch `opt/v2`, revision `4362218`. That revision is not available through the cited public repository's commit endpoint, and its advertised branches are only `main` and `development`. The inspected public `main` at `7d0317e4e491dbceb16885b91e18fa32e66b2eaa` has no license file or license-grant notice in the 21 reviewed text files. It is **not** a substitute for the missing original revision. |
| 133, `fastqc` | Another exact backend for existing maximal gamma quasi-clique enumeration | `cpp/src/quasi_cliques/fqc_engine.hpp` explicitly describes a port of the authors' `code/FastQC/FastQC.h` from `KaiqiangYu/SIGMOD24-MQCE`. At `488af494dcc9fa23093b99d36c639453e7c24ced`, the complete repository tree contains no license file; its 17 reviewed text files contain no license-grant notice. |

Public inspection sources:
[CuPlex repository at the inspected revision](https://github.com/MuhammadShaheer1/Maximal-kPlex-Enumeration/tree/7d0317e4e491dbceb16885b91e18fa32e66b2eaa)
and [FastQC repository at the inspected revision](https://github.com/KaiqiangYu/SIGMOD24-MQCE/tree/488af494dcc9fa23093b99d36c639453e7c24ced).
The [machine-readable review](private_fork_review.json) records source hashes,
review scope and unresolved provenance without copying private source.

The task's S3 instruction is: **“STOP (gate S3) before adding any copyleft or
check-license code, even as an optional flag. Send me the list with what each
would add.”** These two newly identified checks are in addition to the original
45 input license-gate rows. S2 approved the source form; it did not answer these
embedded-source questions. The later explicit **include** answer cleared S3
for the review list, including these components. No further permission question
is pending. This authorization does not resolve the missing upstream license
evidence or change the recorded license metadata.

One submodule pins the whole fork, including both components. Therefore Medium
rows 128 (`gthinker-mce`) and 134 (`quickplus`) use that approved shared dependency.
Their adapters and execution checks remain pending; this review does not
independently label those two algorithms as unlicensed. They remain Medium priority.

## Implementation findings to carry forward after S3

- High-priority rows 122 and 133 precede the fork's Medium rows 128 and 134.
- CuPlex exposes a direct C API returning a 64-bit count. Its supported domain is
  `2 <= k <= 8`, `minimum_size >= 2*k - 1`, undirected simple graphs, single GPU.
  The upstream GPU mode includes a CPU fallback for larger roots and for k=6–8;
  capability and result provenance must disclose this behavior.
- FastQC requires `0.5 <= gamma <= 1` and enumerates globally maximal sets.
  GraphMine's existing quasi-clique contract also supports non-maximal sets,
  maximality within a bounded maximum size, and decimal-rational thresholds.
  An adapter must reject unsupported modes and verify threshold equivalence;
  filtering globally maximal sets cannot reproduce bounded maximality.
  Upstream can return partial maximality-filter results on its time limit, so
  completion flags must be checked before claiming an exact complete result.
- The fork targets RAPIDS 26.12 and CMake 4.0, whereas the completed public
  batch uses cuGraph 26.10. Its upstream build report specifies 26.12 build
  tooling instead of floating `main`. Pin tooling and dependencies explicitly.
  Use an isolated native worker to avoid loading two libcugraph versions in
  one process; reuse GraphMine's native deadline/cancellation protocol.
- No algorithm edits or paper-based implementation are authorized. Upstream
  validation reports are useful context but are not GraphMine evidence.
