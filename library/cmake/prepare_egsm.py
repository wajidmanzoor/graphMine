from pathlib import Path
import sys

# Original release line numbers, checked before modifying only the build copy.
root = Path(sys.argv[1])
out = Path(sys.argv[2])


def stage(name, additions, guards):
    lines = (root / name).read_text().splitlines(keepends=True)
    for number, (prefix, insert) in additions.items():
        original = lines[number - 1]
        if not original.strip().startswith(prefix):
            raise ValueError(f"Unexpected EGSM line {name}:{number}")
        indent = original[:len(original) - len(original.lstrip())]
        lines[number - 1] = indent + insert + "\n" + original
    for number, (old, new) in guards.items():
        if old not in lines[number - 1]:
            raise ValueError(f"Unexpected EGSM guard {name}:{number}")
        lines[number - 1] = lines[number - 1].replace(old, new)
    path = out / name
    path.parent.mkdir(parents=True, exist_ok=True)
    staged = "".join(lines)
    if not path.is_file() or path.read_text() != staged:
        path.write_text(staged)


stage("structures/hashed_trie_manager_kernel.cu", {
    38: ("if (lane_id == 0)", "__syncwarp();"),
    394: ("if (rank == 0)", "group.sync();"),
}, {})
stage("processing/join_bfs_dfs.cu", {
    627: ("if (lane_id == 0)", "__syncwarp();"),
    759: ("if (lane_id == 0)", "__syncwarp();"),
    969: ("if (lane_id == 0)", "__syncwarp();"),
}, {
    781: ("num_partial_results[warp_id][depth[warp_id] - 1] +=",
          "if (depth[warp_id] > 0) num_partial_results[warp_id][depth[warp_id] - 1] +="),
    788: ("((~mapped_vs[warp_id]) & c_plan.masks_[mask_index[warp_id] - 1]) && mask_index[warp_id] > 0",
          "mask_index[warp_id] > 0 && ((~mapped_vs[warp_id]) & c_plan.masks_[mask_index[warp_id] - 1])"),
})
