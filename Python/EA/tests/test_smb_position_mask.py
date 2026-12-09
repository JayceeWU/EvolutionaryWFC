from Python.EA.smb_position_mask import ARMS, BLOCK, ELITES, START, gate


def paired_panel(completion_indices, contradictions=10):
    entered = set(range(9)) | {20}
    return [{"arm": arm, "search_seed": i // BLOCK, "generation_seed": START + i,
             "status": "contradiction" if arm == "mask" and 30 <= i < 30 + contradictions else "success",
             "simulator_entered": arm == "mask" and i in entered,
             "completed": arm == "mask" and i in completion_indices}
            for i in range(len(ELITES) * BLOCK) for arm in ARMS]


def test_gate_includes_boundary_and_requires_new_completions_from_distinct_elites():
    expected = gate(paired_panel({0, 20}))
    assert expected["passed"]
    assert expected["entry_change_pp"] == expected["contradiction_change_pp"] == 5
    assert expected["completion_change_pp"] == 1
    assert expected["search_seeds_with_new_completions"] == [0, 1]
    assert not gate(paired_panel({0, 1}))["passed"]
    assert not gate(paired_panel({0, 20}, contradictions=11))["passed"]
