import argparse
import json

from balatrobot import bot


def paired_results(policy_states, benchmark_states):
    seeds = bot.load_seeds()
    expected = set(seeds)
    if not isinstance(policy_states, dict) or set(policy_states) != expected:
        raise ValueError("Policy states must contain exactly the fixed benchmark seeds")
    if not isinstance(benchmark_states, dict) or set(benchmark_states) != expected:
        raise ValueError("Benchmark states must contain exactly the fixed benchmark seeds")
    results = []
    for seed in seeds:
        scores = []
        for label, states in (("policy", policy_states), ("benchmark", benchmark_states)):
            state = states[seed]
            if not isinstance(state, dict):
                raise ValueError(f"{label} state for {seed} must be an object")
            if (
                state.get("seed") != seed
                or state.get("deck") != bot.BENCHMARK_DECK
                or state.get("stake") != bot.BENCHMARK_STAKE
            ):
                raise ValueError(f"{label} state for {seed} has mismatched seed, deck, or stake")
            if state.get("state") != "GAME_OVER":
                raise ValueError(f"{label} state for {seed} must be GAME_OVER")
            score = bot.overall_round_score(state)
            if isinstance(score, bool) or not isinstance(score, int) or score < 0 or "round_num" not in state:
                raise ValueError(f"{label} state for {seed} has invalid round_num")
            scores.append(score)
        results.append({
            "seed": seed,
            "policy": scores[0],
            "benchmark": scores[1],
            "difference": scores[0] - scores[1],
        })
    return {
        "results": results,
        "mean_policy": sum(row["policy"] for row in results) / len(results),
        "mean_benchmark": sum(row["benchmark"] for row in results) / len(results),
        "mean_difference": sum(row["difference"] for row in results) / len(results),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("policy_states")
    parser.add_argument("benchmark_states")
    args = parser.parse_args()
    with open(args.policy_states, encoding="utf-8") as file:
        policy_states = json.load(file)
    with open(args.benchmark_states, encoding="utf-8") as file:
        benchmark_states = json.load(file)
    print(json.dumps(paired_results(policy_states, benchmark_states), indent=2))


if __name__ == "__main__":
    main()
