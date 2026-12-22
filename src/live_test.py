from env import BalatroEnv


def play_one(game, number):
    obs, _ = game.reset(seed=number)
    done = False
    steps = 0
    total = 0.0
    while not done:
        obs, reward, terminated, truncated, info = game.step(game.action_space.sample())
        if not game.observation_space.contains(obs):
            raise RuntimeError(f"Observation outside its space at step {steps}")
        done = terminated or truncated
        steps += 1
        total += reward
    print(f"Game {number}: round {info['round']}, steps {steps}, reward {total:.2f}")


def main():
    game = BalatroEnv()
    game.action_space.seed(0)
    for number in range(1, 4):
        play_one(game, number)
    print("Live test passed")


if __name__ == "__main__":
    main()