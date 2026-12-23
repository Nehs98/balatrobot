
from pathlib import Path
from features import CardFeatures

import numpy as np
import torch
from stable_baselines3 import PPO

from env import BalatroEnv

RUN_DIR = Path(__file__).resolve().parent.parent / "runs"
DATA_FILE = RUN_DIR / "demos.npz"
MODEL_FILE = RUN_DIR / "ppo_imitation_v5"
EPOCHS = 100
BATCH_SIZE = 256
VALIDATION_FRACTION = 0.1
LEARNING_RATE = 0.0003
PATIENCE = 12


def load_data():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Demonstrations not found: {DATA_FILE}")

    with np.load(DATA_FILE) as data:
        observations = {
            key: data[key].astype(np.float32)
            for key in data.files
            if key != "action"
        }
        actions = data["action"].astype(np.float32)

    if not observations or len(actions) == 0:
        raise ValueError("Demonstration dataset is empty")

    if actions.shape != (len(actions), 11):
        raise ValueError(f"Unexpected action shape: {actions.shape}")

    for key, values in observations.items():
        if len(values) != len(actions):
            raise ValueError(f"Observation length mismatch: {key}")
        if not np.all(np.isfinite(values)):
            raise ValueError(f"Non-finite observation values: {key}")

    if not np.all((actions == 0) | (actions == 1)):
        raise ValueError("Actions must contain only zeros and ones")

    return observations, actions


def make_model():
    return PPO(
        "MultiInputPolicy",
        BalatroEnv(),
        n_steps=256,
        batch_size=64,
        learning_rate=LEARNING_RATE,
        policy_kwargs={
            "features_extractor_class": CardFeatures,
            "net_arch": {
                "pi": [512, 256],
                "vf": [512, 256],
            },
        },
        seed=0,
        verbose=0,
        device="cpu",
    )


def evaluate(policy, observations, actions, indices):
    policy.set_training_mode(False)
    total_loss = 0.0
    predictions = []

    with torch.no_grad():
        for start in range(0, len(indices), BATCH_SIZE):
            batch_indices = indices[start:start + BATCH_SIZE]

            batch = {
                key: values[batch_indices]
                for key, values in observations.items()
            }

            obs_tensor = policy.obs_to_tensor(batch)[0]
            action_tensor = torch.as_tensor(
                actions[batch_indices],
                dtype=torch.float32,
                device=policy.device,
            )

            distribution = policy.get_distribution(obs_tensor)
            total_loss += -distribution.log_prob(action_tensor).sum().item()

            predicted = (
                    distribution.distribution.probs >= 0.5
            ).cpu().numpy().astype(np.int8)

            predictions.append(predicted)

    predictions = np.concatenate(predictions)
    expected = actions[indices].astype(np.int8)

    bit_accuracy = np.mean(predictions == expected)
    exact_accuracy = np.mean(np.all(predictions == expected, axis=1))

    selected_counts = predictions[:, :10].sum(axis=1)
    valid_actions = np.mean(
        (selected_counts >= 1) & (selected_counts <= 5)
    )

    return (
        total_loss / len(indices),
        bit_accuracy,
        exact_accuracy,
        valid_actions,
    )


def main():
    torch.manual_seed(0)
    np.random.seed(0)

    observations, actions = load_data()
    count = len(actions)

    permutation = np.random.permutation(count)
    validation_size = max(1, int(count * VALIDATION_FRACTION))
    validation_indices = permutation[:validation_size]
    training_indices = permutation[validation_size:]

    print(f"Loaded {count} demonstrations")
    print(f"Training samples: {len(training_indices)}")
    print(f"Validation samples: {len(validation_indices)}")

    model = make_model()
    policy = model.policy
    optimizer = policy.optimizer

    best_loss = float("inf")
    epochs_without_improvement = 0

    for epoch in range(EPOCHS):
        policy.set_training_mode(True)
        np.random.shuffle(training_indices)

        total_loss = 0.0
        batches = 0

        for start in range(0, len(training_indices), BATCH_SIZE):
            indices = training_indices[start:start + BATCH_SIZE]

            batch = {
                key: values[indices]
                for key, values in observations.items()
            }

            obs_tensor = policy.obs_to_tensor(batch)[0]
            action_tensor = torch.as_tensor(
                actions[indices],
                dtype=torch.float32,
                device=policy.device,
            )

            distribution = policy.get_distribution(obs_tensor)
            loss = -distribution.log_prob(action_tensor).mean()

            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(policy.parameters(), 0.5)
            optimizer.step()

            total_loss += loss.item()
            batches += 1

        validation_loss, bit_accuracy, exact_accuracy, valid_actions = evaluate(
            policy,
            observations,
            actions,
            validation_indices,
        )

        print(
            f"Epoch {epoch + 1}/{EPOCHS} | "
            f"Train loss: {total_loss / batches:.4f} | "
            f"Validation loss: {validation_loss:.4f} | "
            f"Bit accuracy: {bit_accuracy:.2%} | "
            f"Exact accuracy: {exact_accuracy:.2%} | "
            f"Valid actions: {valid_actions:.2%}"
        )

        if validation_loss < best_loss:
            best_loss = validation_loss
            epochs_without_improvement = 0
            model.save(MODEL_FILE)
            print("Saved improved model")
        else:
            epochs_without_improvement += 1

        if epochs_without_improvement >= PATIENCE:
            print("Early stopping")
            break

    print(f"Best validation loss: {best_loss:.4f}")
    print(f"Best model saved to {MODEL_FILE}.zip")


if __name__ == "__main__":
    main()
