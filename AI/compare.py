import os
import sys
import cv2
import numpy as np
import torch
import torch.nn as nn
from torchvision import models, transforms
from skimage.metrics import structural_similarity as ssim

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from model import load_rgb_white_bg, IMAGENET_MEAN, IMAGENET_STD

_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

_transform = transforms.Compose([
    transforms.Resize((224, 224)),
    transforms.ToTensor(),
    transforms.Normalize(mean=IMAGENET_MEAN, std=IMAGENET_STD),
])

_feature_model = None


def _get_feature_model():
    global _feature_model
    if _feature_model is None:
        model = models.mobilenet_v2(weights=None)
        weights_path = r"C:\Users\nandan\Downloads\mobilenet_v2-b0353104.pth"
        if os.path.exists(weights_path):
            state_dict = torch.load(weights_path, map_location="cpu")
            model.load_state_dict(state_dict)
        else:
            try:
                model = models.mobilenet_v2(
                    weights=models.MobileNet_V2_Weights.DEFAULT
                )
            except Exception:
                pass

        feature_extractor = nn.Sequential(
            model.features,
            nn.AdaptiveAvgPool2d((1, 1)),
            nn.Flatten(),
        ).to(_device)
        feature_extractor.eval()
        _feature_model = feature_extractor
    return _feature_model


def _extract_multi_scale_features(image_path):
    model = _get_feature_model()
    img = load_rgb_white_bg(image_path)
    w, h = img.size

    # Multi-scale crops handle framing, zoom, and camera distance differences
    crops = [
        _transform(img),
        _transform(
            transforms.functional.center_crop(
                img, (max(1, int(h * 0.88)), max(1, int(w * 0.88)))
            )
        ),
        _transform(
            transforms.functional.center_crop(
                img, (max(1, int(h * 0.78)), max(1, int(w * 0.78)))
            )
        ),
    ]
    batch = torch.stack(crops).to(_device)
    with torch.no_grad():
        embs = model(batch)
        embs = nn.functional.normalize(embs, p=2, dim=1)
    return embs


def _pil_to_bgr(pil_img, max_side=512):
    arr = np.asarray(pil_img, dtype=np.uint8)
    bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
    h, w = bgr.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if scale < 1.0:
        bgr = cv2.resize(bgr, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return bgr


def _extract_color_distribution(pil_img):
    """Extract foreground HSV color histogram (ignoring uniform white background)."""
    bgr = _pil_to_bgr(pil_img)
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, np.array([0, 20, 20]), np.array([180, 255, 255]))
    if cv2.countNonZero(mask) < 50:
        # Neutral/monochrome product fallback: use full image histogram
        mask = None
    hist = cv2.calcHist([hsv], [0, 1], mask, [18, 16], [0, 180, 0, 256])
    cv2.normalize(hist, hist, alpha=0, beta=1, norm_type=cv2.NORM_MINMAX)
    return hist


def _compute_ssim(pil_img1, pil_img2):
    bgr1 = cv2.resize(_pil_to_bgr(pil_img1), (224, 224))
    bgr2 = cv2.resize(_pil_to_bgr(pil_img2), (224, 224))
    gray1 = cv2.cvtColor(bgr1, cv2.COLOR_BGR2GRAY)
    gray2 = cv2.cvtColor(bgr2, cv2.COLOR_BGR2GRAY)
    score, _ = ssim(gray1, gray2, full=True)
    return max(0.0, float(score))


def compare_images(image1_path, image2_path):
    """
    Compare manufacturer reference image and consumer uploaded image using
    multi-scale MobileNetV2 cosine similarity + HSV foreground color correlation
    + SSIM structural similarity. Returns a 0-100 similarity percentage.
    """
    try:
        pil1 = load_rgb_white_bg(image1_path)
        pil2 = load_rgb_white_bg(image2_path)

        # 1. Multi-scale deep feature cosine similarity
        e1 = _extract_multi_scale_features(image1_path)
        e2 = _extract_multi_scale_features(image2_path)
        raw_deep = max(0.0, float(torch.max(torch.mm(e1, e2.t())).item()))

        # 2. Foreground HSV color correlation
        h1 = _extract_color_distribution(pil1)
        h2 = _extract_color_distribution(pil2)
        raw_color = max(0.0, float(cv2.compareHist(h1, h2, cv2.HISTCMP_CORREL)))

        # 3. Structural similarity (SSIM)
        raw_ssim = _compute_ssim(pil1, pil2)

        # Weighted fusion without artificial clamping
        # Deep visual features carry highest weight, supported by color & structure
        combined = 0.60 * raw_deep + 0.25 * raw_color + 0.15 * raw_ssim
        return round(float(min(100.0, max(0.0, combined * 100.0))), 2)

    except Exception:
        # Pure SSIM fallback if deep feature extraction fails
        pil1 = load_rgb_white_bg(image1_path)
        pil2 = load_rgb_white_bg(image2_path)
        return round(float(_compute_ssim(pil1, pil2) * 100.0), 2)
