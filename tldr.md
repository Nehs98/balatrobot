I've read all nine. Before the diagram, one thing I should have caught earlier. train_imitation.py saves to ppo_imitation_v5 again, so it would overwrite your old model. Change MODEL_FILE there to end in ppo_imitation_v6 first.

What each file does

bot.py is the teacher. It plays the whole game by rules, including the shop.
env.py wraps the game for the model. It builds what the model sees and runs the shop for it.
features.py is the model's eyes. It turns cards into rank, suit and straight features.
record.py has bot.py play games and saves its card choices to demos.npz.
train_imitation.py trains a new model to copy those choices.
evaluate_imitation.py plays the 20 fixed seeds and prints the average round.
dagger.py is record.py's sequel. The model plays, the teacher says what it would have done, and those corrections get added to the demos.
train_finetune.py improves a model with real PPO training, starting its own 8 games.
watch.py lets you watch the model play on port 12345.
cleanup.py is a tiny helper that clears the logs folder. The others import it.
train_parallel.py and evaluate_offline.py are the old PPO-from-scratch attempt, the 1.65 one.

The order

record.py  →  train_imitation.py  →  evaluate_imitation.py
↓
(optional) dagger.py → train_imitation.py again
(optional) train_finetune.py
record.py
train_imitation.py
evaluate_imitation.py
If you want more, dagger.py, then train_imitation.py again, then evaluate again.
train_finetune.py last, and only if the score is good.

Safe to delete: train_parallel.py and evaluate_offline.py, nothing imports them. Keep cleanup.py, dagger.py, watch.py and features.py.

Two catches on the recording. train_finetune.py points at ppo_imitation_v5 and dagger.py at ppo_imitation_v4, and neither will fit the new inputs, so both need updating later. And record.py needs the game closed, since it starts nothing itself.

So, did you stop the recording you started earlier?
