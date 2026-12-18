"""Modelo minimo de PyTorch para comprobar el entorno cuando torch esta disponible."""

from __future__ import annotations

import torch
from torch import nn


class TinyMLP(nn.Module):
    def __init__(self, input_dim: int = 4, hidden_dim: int = 8, num_classes: int = 3):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.ReLU(),
            nn.Linear(hidden_dim, num_classes),
        )

    def forward(self, inputs: torch.Tensor) -> torch.Tensor:
        return self.net(inputs)


def train_one_step(seed: int = 42) -> float:
    """Un paso de entrenamiento sintetico; devuelve la perdida como float."""
    torch.manual_seed(seed)
    model = TinyMLP()
    inputs = torch.randn(16, 4)
    targets = torch.randint(0, 3, (16,))
    loss = nn.CrossEntropyLoss()(model(inputs), targets)
    return float(loss.item())
