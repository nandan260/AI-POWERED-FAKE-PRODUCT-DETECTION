import os
import sys
import json
import torch
from torchvision import transforms

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from model import FakeProductCNN, load_rgb_white_bg, IMAGENET_MEAN, IMAGENET_STD

MODEL_PATH = os.path.join(BASE_DIR, "..", "fake_product_model.pt")
META_PATH = os.path.join(BASE_DIR, "model_meta.json")

_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

_transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
])

_model = None
_threshold = 0.5


def _load_meta():
    global _threshold
    if os.path.exists(META_PATH):
        try:
            with open(META_PATH, "r", encoding="utf-8") as f:
                meta = json.load(f)
            _threshold = float(meta.get("threshold", 0.5))
        except Exception:
            _threshold = 0.5


def _load_model():
    global _model
    if _model is None:
        _load_meta()
        model = FakeProductCNN(pretrained=False, unfreeze_from=7, dropout=0.35)
        state_dict = torch.load(MODEL_PATH, map_location=_device)
        model.load_state_dict(state_dict)
        model.to(_device)
        model.eval()
        _model = model
    return _model


def predict_image(image_path):
    """
    Classify an uploaded product image as 'genuine' or 'fake' using
    ImageNet-normalized 3-crop Test-Time Augmentation (TTA) and return
    the real model probability confidence (0.0 - 1.0).
    """
    model = _load_model()
    image = load_rgb_white_bg(image_path)
    w, h = image.size

    crops = [
        _transform(image),
        _transform(transforms.functional.center_crop(image, (max(1, int(h * 0.90)), max(1, int(w * 0.90))))),
        _transform(transforms.functional.hflip(image)),
    ]
    batch = torch.stack(crops).to(_device)

    with torch.no_grad():
        logits = model(batch)
        mean_logit = logits.mean().item()
        prob_genuine = torch.sigmoid(torch.tensor(mean_logit)).item()

    if prob_genuine >= _threshold:
        return "genuine", float(prob_genuine)
    return "fake", float(1.0 - prob_genuine)
