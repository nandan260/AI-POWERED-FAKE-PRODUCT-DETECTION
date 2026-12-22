import os
import torch
import torch.nn as nn
from PIL import Image
from torchvision import models

IMAGENET_MEAN = [0.485, 0.456, 0.406]
IMAGENET_STD = [0.229, 0.224, 0.225]


def load_rgb_white_bg(image_path):
    """Open an image and composite transparent RGBA/LA/P pixels onto white."""
    with Image.open(image_path) as raw:
        if raw.mode in ("RGBA", "LA") or (
            raw.mode == "P" and "transparency" in raw.info
        ):
            rgba = raw.convert("RGBA")
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            return Image.alpha_composite(bg, rgba).convert("RGB")
        return raw.convert("RGB")


class FakeProductCNN(nn.Module):
    """MobileNetV2 transfer-learning classifier for Fake vs Genuine products."""

    def __init__(self, pretrained=True, unfreeze_from=7, dropout=0.35):
        super().__init__()
        self.model = models.mobilenet_v2(weights=None)

        if pretrained:
            local_weights = r"C:\Users\nandan\Downloads\mobilenet_v2-b0353104.pth"
            if os.path.exists(local_weights):
                state_dict = torch.load(local_weights, map_location="cpu")
                self.model.load_state_dict(state_dict)
            else:
                try:
                    self.model = models.mobilenet_v2(
                        weights=models.MobileNet_V2_Weights.DEFAULT
                    )
                except Exception:
                    pass

        # Freeze early low-level blocks; fine-tune upper semantic/texture blocks
        for idx, block in enumerate(self.model.features):
            trainable = idx >= unfreeze_from
            for param in block.parameters():
                param.requires_grad = trainable

        self.model.classifier = nn.Sequential(
            nn.Dropout(p=dropout),
            nn.Linear(self.model.last_channel, 1),
        )

    def forward(self, x):
        return self.model(x)
