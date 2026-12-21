# Reference and completion profiles

Check which inputs and parameters a native implementation supports before comparing it with another backend.

A problem defines a calculation. Its implementations can support different parameters, input types, guarantees and outputs. The [backend table](backends.md) shows the number of implementations and their limits for each problem. The [family guides](../problem/taxonomy.md#browse-the-families) link to the formal definitions.

## CPU references

The native CPU runtime supplies executable profiles across the catalog. Some profiles use bounded exact search; others are heuristic, numerical, sampling, or learned methods. Small exact reference implementations are useful for checking results even when they are unsuitable for a large production-sized input.

The Python reference modules are independent test oracles. They do not replace the native implementation when it fails or when a GPU is unavailable.

## GPU profiles

GPU support depends on the problem, implementation and parameters. A flow kernel may require integral capacities, for example, or a motif counter may support only certain shapes. A GPU kernel can return a count while native code constructs or checks witnesses separately.

Treat “compiled”, “compatible”, and “validated” as separate facts. A compiled backend still needs the right input assumptions and matching evidence. Compare CPU and GPU results using the contract's semantics: ordering can differ, multiple optimal witnesses can be valid, and floating-point results may require explicit tolerances.

## Completion

An implementation may support only certain variants of a problem. Inspect required parameters, supported objectives, output limits, and the actual response. [Output completeness](outputs.md) and [quality guarantees](../problem/guarantees.md) explain what to preserve in downstream workflows.
