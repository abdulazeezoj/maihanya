"""Supervised training loop for `PhaseTransformer`, from labelled Parquet sequences."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset, Subset, random_split

from mahanya.config import ModelConfig
from mahanya.model.features import FEATURES_PER_DIRECTION, PHASE_INDEX, features_from_row
from mahanya.model.transformer import PhaseTransformer
from mahanya.schemas import GREEN_PHASES

GREEN_INDEX: dict[str, int] = {phase: i for i, phase in enumerate(GREEN_PHASES)}


class SequenceDataset(Dataset[tuple[torch.Tensor, torch.Tensor]]):
    """Support legacy applied-phase labels and current-inclusive advisory labels."""

    def __init__(self, df: pd.DataFrame, sequence_length: int) -> None:
        self._windows: list[tuple[np.ndarray, int]] = []
        self.run_ids: list[str] = []
        self.advisory_labels = "raw_phase" in df.columns
        if self.advisory_labels and "run_id" not in df.columns:
            raise ValueError("Advisory labels require run identifiers")
        group_key = "run_id" if "run_id" in df.columns else "scenario_id"
        for run_id, group in df.groupby(group_key):
            ordered = group.sort_values("tick").reset_index(drop=True)
            features = np.stack([features_from_row(row) for _, row in ordered.iterrows()])
            start = sequence_length - 1 if self.advisory_labels else sequence_length
            for end in range(start, len(ordered)):
                label_column = "raw_phase" if self.advisory_labels else "applied_phase"
                label_phase = str(ordered.loc[end, label_column])
                if label_phase not in GREEN_INDEX:
                    continue
                if self.advisory_labels:
                    observation = ordered.iloc[end]
                    if observation["active_phase"] not in GREEN_INDEX or any(
                        observation[f"{direction}_has_emergency_vehicle"]
                        for direction in ("north", "south", "east", "west")
                    ):
                        continue
                    window = features[end - sequence_length + 1 : end + 1]
                else:
                    window = features[end - sequence_length : end]
                self._windows.append((window, GREEN_INDEX[label_phase]))
                self.run_ids.append(str(run_id))

    def __len__(self) -> int:
        return len(self._windows)

    def __getitem__(self, idx: int) -> tuple[torch.Tensor, torch.Tensor]:
        window, label = self._windows[idx]
        return torch.from_numpy(window), torch.tensor(label, dtype=torch.long)


@dataclass(frozen=True, slots=True)
class TrainResult:
    epochs: int
    num_train_windows: int
    num_val_windows: int
    final_train_loss: float
    final_val_loss: float
    final_val_accuracy: float
    validation_switch_accuracy: float | None = None
    validation_persistence_accuracy: float | None = None


def train(
    sequences_path: Path,
    model_config: ModelConfig,
    epochs: int = 10,
    batch_size: int = 32,
    lr: float = 1e-3,
    val_fraction: float = 0.2,
    seed: int = 0,
) -> TrainResult:
    df = pd.read_parquet(sequences_path)
    dataset = SequenceDataset(df, model_config.sequence_length)
    if len(dataset) < 10:
        raise ValueError(
            f"only {len(dataset)} labelled windows available in {sequences_path}; "
            "generate more sequences first"
        )

    torch.manual_seed(seed)
    generator = torch.Generator().manual_seed(seed)
    val_size = max(1, int(len(dataset) * val_fraction))
    train_size = len(dataset) - val_size
    if dataset.advisory_labels:
        run_ids = sorted(set(dataset.run_ids))
        if len(run_ids) < 2:
            raise ValueError("Advisory training requires labelled windows from at least two runs")
        if "split" in df.columns:
            groups = df.groupby("run_id")["split"]
            splits = {str(run_id): set(values) for run_id, values in groups}
            if any(splits[run_id] not in ({"train"}, {"val"}) for run_id in run_ids):
                raise ValueError("Each run must belong entirely to train or val")
            validation_runs = {run_id for run_id in run_ids if splits[run_id] == {"val"}}
        else:
            shuffled = torch.randperm(len(run_ids), generator=generator).tolist()
            count = max(1, min(len(run_ids) - 1, int(len(run_ids) * val_fraction)))
            validation_runs = {run_ids[index] for index in shuffled[:count]}
        train_indices = [
            i for i, run_id in enumerate(dataset.run_ids) if run_id not in validation_runs
        ]
        val_indices = [i for i, run_id in enumerate(dataset.run_ids) if run_id in validation_runs]
        if not train_indices or not val_indices:
            raise ValueError("Both training and validation require labelled windows")
        train_ds = Subset(dataset, train_indices)
        val_ds = Subset(dataset, val_indices)
    else:
        train_ds, val_ds = random_split(dataset, [train_size, val_size], generator=generator)

    train_loader = DataLoader(train_ds, batch_size=batch_size, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=batch_size, shuffle=False)

    model = PhaseTransformer(model_config)
    optimizer = torch.optim.Adam(model.parameters(), lr=lr)
    criterion = nn.CrossEntropyLoss()
    weighted_criterion = nn.CrossEntropyLoss(reduction="none")
    green_features = [FEATURES_PER_DIRECTION * 4 + PHASE_INDEX[phase] for phase in GREEN_PHASES]

    final_train_loss = float("nan")
    final_val_loss = float("nan")
    final_val_accuracy = float("nan")
    switch_accuracy = persistence_accuracy = None

    for _epoch in range(epochs):
        model.train()
        train_losses = []
        for batch_x, batch_y in train_loader:
            optimizer.zero_grad()
            logits = model(batch_x)
            if dataset.advisory_labels:
                current = batch_x[:, -1, green_features].argmax(dim=-1)
                losses = weighted_criterion(logits, batch_y)
                loss = (losses * torch.where(current == batch_y, 1.0, 1.5)).mean()
            else:
                loss = criterion(logits, batch_y)
            loss.backward()
            optimizer.step()
            train_losses.append(loss.item())
        final_train_loss = float(np.mean(train_losses)) if train_losses else float("nan")

        model.eval()
        val_losses = []
        correct = 0
        total = 0
        switched = correct_switches = persisted = 0
        with torch.no_grad():
            for batch_x, batch_y in val_loader:
                logits = model(batch_x)
                loss = criterion(logits, batch_y)
                val_losses.append(loss.item())
                predicted = logits.argmax(dim=-1)
                if dataset.advisory_labels:
                    current = batch_x[:, -1, green_features].argmax(dim=-1)
                    changes = batch_y != current
                    switched += int(changes.sum().item())
                    correct_switches += int(((predicted == batch_y) & changes).sum().item())
                    persisted += int((current == batch_y).sum().item())
                correct += int((predicted == batch_y).sum().item())
                total += int(batch_y.size(0))
        final_val_loss = float(np.mean(val_losses)) if val_losses else float("nan")
        final_val_accuracy = correct / total if total else float("nan")
        if dataset.advisory_labels:
            switch_accuracy = correct_switches / switched if switched else None
            persistence_accuracy = persisted / total if total else None

    model_config.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {"model_state_dict": model.state_dict(), "config": model_config.model_dump(mode="json")},
        model_config.checkpoint_path,
    )

    return TrainResult(
        epochs=epochs,
        num_train_windows=len(train_ds),
        num_val_windows=len(val_ds),
        final_train_loss=final_train_loss,
        final_val_loss=final_val_loss,
        final_val_accuracy=final_val_accuracy,
        validation_switch_accuracy=switch_accuracy,
        validation_persistence_accuracy=persistence_accuracy,
    )
