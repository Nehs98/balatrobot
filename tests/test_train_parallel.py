import os

from train_parallel import RetainingCheckpointCallback, prune_checkpoints


def touch_checkpoint(directory, name, mtime_ns):
    path = directory / name
    path.touch()
    os.utime(path, ns=(mtime_ns, mtime_ns))
    return path


def test_prune_checkpoints_keeps_only_three_newest(tmp_path):
    oldest = touch_checkpoint(tmp_path, "ppo_parallel_1000_steps.zip", 100)
    second = touch_checkpoint(tmp_path, "ppo_parallel_2000_steps.zip", 200)
    third = touch_checkpoint(tmp_path, "ppo_parallel_3000_steps.zip", 300)
    newest = touch_checkpoint(tmp_path, "ppo_parallel_4000_steps.zip", 400)
    unrelated = tmp_path / "ppo_parallel.zip"
    unrelated.touch()

    prune_checkpoints(tmp_path)

    assert newest.exists()
    assert third.exists()
    assert second.exists()
    assert not oldest.exists()
    assert unrelated.exists()


def test_retaining_callback_prunes_after_successful_save(tmp_path):
    class FakeModel:
        num_timesteps = 5000

        def save(self, path):
            path = str(path)
            if not path.endswith(".zip"):
                path += ".zip"
            open(path, "wb").close()

    touch_checkpoint(tmp_path, "ppo_parallel_1000_steps.zip", 100)
    touch_checkpoint(tmp_path, "ppo_parallel_2000_steps.zip", 200)
    touch_checkpoint(tmp_path, "ppo_parallel_3000_steps.zip", 300)
    touch_checkpoint(tmp_path, "ppo_parallel_4000_steps.zip", 400)
    callback = RetainingCheckpointCallback(
        save_freq=1,
        save_path=str(tmp_path),
        name_prefix="ppo_parallel",
    )
    callback.init_callback(FakeModel())

    callback.on_step()

    checkpoints = list(tmp_path.glob("ppo_parallel_*.zip"))
    assert len(checkpoints) == 3
    assert (tmp_path / "ppo_parallel_5000_steps.zip").exists()


def test_retaining_callback_does_not_prune_when_save_fails(tmp_path):
    class FailingModel:
        num_timesteps = 5000

        def save(self, path):
            raise RuntimeError("save failed")

    originals = [
        touch_checkpoint(tmp_path, "ppo_parallel_1000_steps.zip", 100),
        touch_checkpoint(tmp_path, "ppo_parallel_2000_steps.zip", 200),
        touch_checkpoint(tmp_path, "ppo_parallel_3000_steps.zip", 300),
        touch_checkpoint(tmp_path, "ppo_parallel_4000_steps.zip", 400),
    ]
    callback = RetainingCheckpointCallback(
        save_freq=1,
        save_path=str(tmp_path),
        name_prefix="ppo_parallel",
    )
    callback.init_callback(FailingModel())

    try:
        callback.on_step()
    except RuntimeError as error:
        assert str(error) == "save failed"
    else:
        raise AssertionError("save failure was not propagated")

    assert all(path.exists() for path in originals)
