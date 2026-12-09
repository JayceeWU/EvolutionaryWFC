import pytest

from Python.EA import mutation_sweep as sweep


def test_policy_order_default_and_seed_roles_are_fixed():
    assert len(sweep.POLICIES) == 30
    assert sweep.POLICY_IDS[sweep.DEFAULT] == 8
    assert sweep.POLICY_IDS["dir25-global80"] == 19
    assert sum(policy.adaptive for policy in sweep.POLICIES.values()) == 20
    assert sweep.POLICIES[sweep.DEFAULT].config().metadata() == sweep.CONFIG.metadata()
    assert len(set(sweep.SCREEN_SEEDS) | set(sweep.CONFIRM_SEEDS) | set(sweep.HELDOUT_SEEDS)) == 160


def arm(primary=1, secondary=2, midrank=10, auc_error=.03, g27_error=.01):
    return {"maze": {"paper_terminal_midrank": midrank, "paper_auc_error": auc_error},
            "zelda": {"hits_06942_by_27": primary, "hits_0690_by_27": secondary, "search_runs": 30,
                      "paper_generation_27_error": g27_error}}


def test_selection_qualifies_both_domains_and_uses_the_registered_fallback():
    arms = {name: arm() for name in sweep.POLICIES}
    arms["fixed3-global80"] = arm(primary=15)
    arms["inv10-global80"] = arm(primary=8, midrank=0)
    arms["inv10-global90"] = arm(primary=4, secondary=6)
    arms["dir25-global80"] = arm(primary=4, secondary=6)
    assert sweep.select_candidate(sweep.screening_ranking(arms)) == {
        "candidate": "inv10-global90", "reason": "screening_qualified",
    }

    arms["inv10-global90"] = arm(primary=4, auc_error=.043)
    arms["dir25-global80"] = arm(primary=2)
    assert sweep.select_candidate(sweep.screening_ranking(arms)) == {
        "candidate": "inv10-global80", "reason": "evaluate_tradeoff",
    }

    arms["inv10-global80"] = arms["inv10-global90"] = arms["dir25-global80"] = arm()
    assert sweep.select_candidate(sweep.screening_ranking(arms)) == {
        "candidate": None, "reason": "no_improved_adaptive_policy",
    }


def test_maze_rank_contributes_half_for_paper_digitization_ties():
    assert sweep.midrank_contribution(.859375, .8747685) == 100
    assert sweep.midrank_contribution(.875, .8747685) == 50
    assert sweep.midrank_contribution(.890625, .8747685) == 0


def test_confirmation_requires_positive_paired_zelda_gain_and_no_maze_decline():
    candidate = "inv10-global80"
    rows = []
    for name, hits in ((candidate, 25), (sweep.DEFAULT, 5)):
        for index, seed in enumerate(sweep.CONFIRM_SEEDS):
            key = {"arm": name, "search_seed": seed}
            rows.extend([{**key, "domain": "zelda", "hits_06942_by_27": index < hits},
                         {**key, "domain": "maze", "paper_terminal_midrank_contribution": 100 if index < 10 else 0}])
    groups = {candidate: arm(), sweep.DEFAULT: arm()}
    actual = sweep.confirmation(rows, groups, candidate)
    assert actual["joint_success"]
    assert actual["zelda_primary_hit_rate_difference"]["difference"] == pytest.approx(.20)
    assert actual["maze_midrank_difference_pp"] == {"difference": 0, "one_sided_95pct_lower": 0}

    rows[1]["paper_terminal_midrank_contribution"] = 0
    actual = sweep.confirmation(rows, groups, candidate)
    assert not actual["joint_success"]
    assert not actual["gates"]["maze_midrank_no_point_decline"]
