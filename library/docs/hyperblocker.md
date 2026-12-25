# HyperBlocker on GPU

Row 334 uses [the original paper release](https://github.com/hsiaoko/HyperBlocker-VLDB2025/tree/8f50c31e0a5b796624b9c709e623e503c8aee968) for equality blocking. The release has no license file. Keep this optional build private and supply the sources separately. The repository excludes the original program and compiled worker. Retain the MIT license for yaml-cpp.

## Local build

Use an external source tree at commit `8f50c31e0a5b796624b9c709e623e503c8aee968` and its yaml-cpp submodule at `db03655d58c66f31952c772718d0394eac2e5481`. The latter can also be provided separately. CMake verifies the two trees against [the file lock](../third_party/hyperblocker/SOURCE_LOCK.json) and stages only the listed files. The build needs CUDA, C++17 and the C++ filesystem library. The original command-line front end, gflags, test suite and CSV reader are unused.

```sh
cmake -S library/runtime -B build/hb -DGRAPHMINE_WITH_HYPERBLOCKER=ON \
  -DGRAPHMINE_HYPERBLOCKER_SOURCE=/path/to/paper-source \
  -DGRAPHMINE_HYPERBLOCKER_YAML=/path/to/yaml-cpp
cmake --build build/hb --target graphmine-native
```

## Request

Select `entity-resolution`, backend `hyperblocker` and device `gpu`. A request for records with a name and optional district could use these parameters.

```json
{
  "task": "blocking",
  "blocking_rules": [
    {"id": "name", "all": [{"field": "name", "operator": "eq", "normalization": "nfkc_casefold"}]},
    {"id": 6, "all": [{"field": "district", "operator": "eq", "optional": true}]}
  ]
}
```

Explicit exact task=blocking on 1..256 records. Up to 16 rules of 1..16 eq predicates each. Scalar fields with at most 512 encoded bytes. Unicode normalization and missing optional fields use the native contract. Input edges are ignored. No resolution or clustering. Only the default clustering policy is accepted as an unused parameter. Use scalar attribute paths. Each string consumes its JSON-escaped UTF-8 length plus one byte for the type tag. Numbers use separate integer and double encodings with normalized floating zero. Explicit nulls compare equal. Absent optional fields receive distinct row markers. The input data stays separate from the internally generated numeric YAML plans.

The worker uses the original equality plan generator and one full rectangular GPU self join per rule. At 256 records even the all-equal case fits the 65,536 ordered pair buffer. Every plan, self pair and reverse pair is checked. The adapter verifies each returned membership and emits one unordered pair with all applicable typed rule IDs, preserving input order. The candidates port and the reduction ratio use distinct pairs. No similarity approximation, entity assignments or speedup claim is included.
