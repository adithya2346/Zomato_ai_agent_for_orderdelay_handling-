from __future__ import annotations

import torch
from torch import nn


class DeliveryRiskNet(nn.Module):
    """Dual-head PyTorch neural network for delivery delay and SLA breach prediction.

    Head 1 (Regression): predicts non-negative delay minutes.
    Head 2 (Classification): outputs raw logit for SLA breach probability.
    """

    def __init__(
        self,
        input_dim: int,
        hidden_dims: tuple[int, ...] = (128, 64, 32),
        dropout: float = 0.15,
    ) -> None:
        super().__init__()
        layers: list[nn.Module] = []
        prev_dim = input_dim
        for dim in hidden_dims:
            layers.extend(
                [
                    nn.Linear(prev_dim, dim),
                    nn.BatchNorm1d(dim),
                    nn.SiLU(),
                    nn.Dropout(dropout),
                ]
            )
            prev_dim = dim

        self.backbone = nn.Sequential(*layers)

        self.delay_head = nn.Sequential(
            nn.Linear(prev_dim, 16),
            nn.SiLU(),
            nn.Linear(16, 1),
            nn.Softplus(),
        )

        self.breach_head = nn.Sequential(
            nn.Linear(prev_dim, 16),
            nn.SiLU(),
            nn.Linear(16, 1),
        )

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Return (predicted_delay_minutes, breach_logit)."""
        features = self.backbone(x)
        delay_pred = self.delay_head(features).squeeze(-1)
        breach_logit = self.breach_head(features).squeeze(-1)
        return delay_pred, breach_logit
