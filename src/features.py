import torch
from stable_baselines3.common.torch_layers import BaseFeaturesExtractor

RANKS = 13
SUITS = 4
CARD_FEATURES = 29


class CardFeatures(BaseFeaturesExtractor):
    def __init__(self, observation_space):
        card_count = observation_space["cards"].shape[0]
        other_size = sum(
            space.low.size for key, space in observation_space.spaces.items() if key != "cards"
        )
        super().__init__(observation_space, card_count * CARD_FEATURES + other_size)
        windows = torch.zeros(10, RANKS)
        for start in range(9):
            windows[start, start:start + 5] = 1
        windows[9, [12, 0, 1, 2, 3]] = 1
        self.register_buffer("windows", windows)

    def one_hot(self, values, size):
        index = (torch.round(values * (size + 1)).long() - 2).clamp(-1, size - 1)
        return torch.nn.functional.one_hot(index + 1, size + 1)[..., 1:].float()

    def forward(self, observations):
        cards = observations["cards"]
        present = cards[..., :1]
        rank = self.one_hot(cards[..., 1], RANKS) * present
        suit = self.one_hot(cards[..., 2], SUITS) * present
        same_rank = rank @ rank.sum(1).unsqueeze(-1)
        same_suit = suit @ suit.sum(1).unsqueeze(-1)
        window_counts = rank.amax(1) @ self.windows.T
        straight = ((rank @ self.windows.T) * window_counts.unsqueeze(1)).amax(2, keepdim=True)
        best_rank = (same_rank == same_rank.amax(1, keepdim=True)).float() * present
        best_suit = (same_suit == same_suit.amax(1, keepdim=True)).float() * present
        card_features = torch.cat(
            [present, rank, suit, same_rank / 5, same_suit / 10, straight / 5,
             best_rank, best_suit, cards[..., 3:]],
            dim=-1,
        )
        others = [value.flatten(1) for key, value in observations.items() if key != "cards"]
        return torch.cat([card_features.flatten(1), *others], dim=1)