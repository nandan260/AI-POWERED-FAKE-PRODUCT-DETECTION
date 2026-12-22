import os
import sys
import json
import time
import hashlib
import random
import numpy as np
import torch
import torch.nn as nn
from PIL import Image
from torch.utils.data import Dataset, DataLoader
from torchvision import transforms

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from model import FakeProductCNN, load_rgb_white_bg, IMAGENET_MEAN, IMAGENET_STD

TRAIN_DIR = os.path.join(BASE_DIR, "dataset", "train")
TEST_DIR = os.path.join(BASE_DIR, "dataset", "test")
MODEL_PATH = os.path.join(BASE_DIR, "..", "fake_product_model.pt")
REPORT_PATH = os.path.join(BASE_DIR, "evaluation_report.json")

SEED = 42
random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)

DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


class CachedImageDataset(Dataset):
    """Pre-loads RGB white-background resized images into RAM for fast CPU training."""

    def __init__(self, items, transform):
        self.items = items  # list of (PIL.Image, label_int, path)
        self.transform = transform

    def __len__(self):
        return len(self.items)

    def __getitem__(self, idx):
        img, label, _ = self.items[idx]
        return self.transform(img), label


def md5_file(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def scan_folder(root_dir):
    """Scan fake (0) and genuine (1) folders and return metadata records."""
    records = []
    for cls_name, label in (("fake", 0), ("genuine", 1)):
        cls_dir = os.path.join(root_dir, cls_name)
        for fname in sorted(os.listdir(cls_dir)):
            fpath = os.path.join(cls_dir, fname)
            if not os.path.isfile(fpath):
                continue
            try:
                with Image.open(fpath) as raw:
                    w, h = raw.size
                im = load_rgb_white_bg(fpath)
                std = float(np.asarray(im, dtype=np.float32).std())
                records.append({
                    "path": fpath,
                    "label": label,
                    "cls": cls_name,
                    "w": w,
                    "h": h,
                    "std": std,
                    "md5": md5_file(fpath),
                    "img256": im.resize((256, 256), Image.BILINEAR),
                })
            except Exception as exc:
                print(f"Skipping unreadable image {fpath}: {exc}")
    return records


def clean_train_only(train_records):
    """Remove only degenerate/blank images and exact conflicting MD5 duplicates from TRAIN."""
    # Find MD5 hashes that appear with conflicting labels inside train
    labels_by_md5 = {}
    for r in train_records:
        labels_by_md5.setdefault(r["md5"], set()).add(r["label"])
    conflicting_md5 = {h for h, ls in labels_by_md5.items() if len(ls) > 1}

    cleaned = []
    seen_md5 = set()
    removed = {"tiny_or_blank": 0, "conflicting_label": 0, "exact_duplicate": 0}
    for r in train_records:
        if r["w"] < 32 or r["h"] < 32 or r["std"] < 5.0:
            removed["tiny_or_blank"] += 1
            continue
        if r["md5"] in conflicting_md5:
            removed["conflicting_label"] += 1
            continue
        if r["md5"] in seen_md5:
            removed["exact_duplicate"] += 1
            continue
        seen_md5.add(r["md5"])
        cleaned.append(r)

    print(f"Cleaned TRAIN only: {len(train_records)} -> {len(cleaned)} images | removed={removed}")
    return cleaned, removed


def stratified_split(records, val_ratio=0.15, seed=SEED):
    rng = random.Random(seed)
    by_cls = {0: [], 1: []}
    for r in records:
        by_cls[r["label"]].append(r)
    train_part, val_part = [], []
    for label in (0, 1):
        arr = by_cls[label][:]
        rng.shuffle(arr)
        n_val = max(1, int(len(arr) * val_ratio))
        val_part.extend(arr[:n_val])
        train_part.extend(arr[n_val:])
    return train_part, val_part


def compute_metrics(y_true, y_pred):
    y_true = np.asarray(y_true, dtype=np.int64)
    y_pred = np.asarray(y_pred, dtype=np.int64)
    # label 0 = fake, label 1 = genuine
    tp_g = int(((y_pred == 1) & (y_true == 1)).sum())
    fp_g = int(((y_pred == 1) & (y_true == 0)).sum())
    fn_g = int(((y_pred == 0) & (y_true == 1)).sum())
    tn_g = int(((y_pred == 0) & (y_true == 0)).sum())

    def prf(tp, fp, fn):
        p = tp / (tp + fp) if (tp + fp) else 0.0
        r = tp / (tp + fn) if (tp + fn) else 0.0
        f = 2 * p * r / (p + r) if (p + r) else 0.0
        return p, r, f

    pg, rg, f1g = prf(tp_g, fp_g, fn_g)
    pf, rf, f1f = prf(tn_g, fn_g, fp_g)
    total = len(y_true)
    acc = (tp_g + tn_g) / total if total else 0.0
    sup_f = int((y_true == 0).sum())
    sup_g = int((y_true == 1).sum())

    return {
        "total": total,
        "accuracy": round(acc, 4),
        "genuine": {"precision": round(pg, 4), "recall": round(rg, 4), "f1": round(f1g, 4), "support": sup_g},
        "fake": {"precision": round(pf, 4), "recall": round(rf, 4), "f1": round(f1f, 4), "support": sup_f},
        "macro_avg": {
            "precision": round((pg + pf) / 2, 4),
            "recall": round((rg + rf) / 2, 4),
            "f1": round((f1g + f1f) / 2, 4),
        },
        "weighted_avg": {
            "precision": round((pg * sup_g + pf * sup_f) / total, 4),
            "recall": round((rg * sup_g + rf * sup_f) / total, 4),
            "f1": round((f1g * sup_g + f1f * sup_f) / total, 4),
        },
        "confusion_matrix": {
            "labels": ["fake", "genuine"],
            "matrix": [[tn_g, fp_g], [fn_g, tp_g]],
        },
    }


def print_report(title, rep):
    print(f"\n=== {title} (n={rep['total']}) ===")
    print(f"Accuracy: {rep['accuracy']*100:.2f}%")
    print(f"{'Class':12s} {'Precision':>10s} {'Recall':>10s} {'F1-Score':>10s} {'Support':>10s}")
    for key, label in (("fake", "Fake"), ("genuine", "Genuine")):
        m = rep[key]
        print(f"{label:12s} {m['precision']*100:9.2f}% {m['recall']*100:9.2f}% {m['f1']*100:9.2f}% {m['support']:10d}")
    for key, label in (("macro_avg", "Macro avg"), ("weighted_avg", "Weighted avg")):
        m = rep[key]
        print(f"{label:12s} {m['precision']*100:9.2f}% {m['recall']*100:9.2f}% {m['f1']*100:9.2f}% {rep['total']:10d}")
    cm = rep["confusion_matrix"]["matrix"]
    print("Confusion Matrix (rows=actual [fake, genuine], cols=pred [fake, genuine]):")
    print(f"  Actual Fake   : [{cm[0][0]:4d}, {cm[0][1]:4d}]")
    print(f"  Actual Genuine: [{cm[1][0]:4d}, {cm[1][1]:4d}]")


def evaluate_tta(model, records, eval_tf, batch_size=32, threshold=0.5):
    model.eval()
    y_true = []
    probs = []
    with torch.no_grad():
        for r in records:
            im = r["img256"]
            w, h = im.size
            crops = [
                eval_tf(im),
                eval_tf(transforms.functional.center_crop(im, (int(h * 0.90), int(w * 0.90)))),
                eval_tf(transforms.functional.hflip(im)),
            ]
            batch = torch.stack(crops).to(DEVICE)
            logits = model(batch)
            prob = torch.sigmoid(logits.mean()).item()
            probs.append(prob)
            y_true.append(r["label"])
    preds = [1 if p >= threshold else 0 for p in probs]
    return np.array(y_true), np.array(probs), np.array(preds)


def train_and_evaluate():
    t_start = time.time()
    print(f"Device: {DEVICE} | Seed: {SEED}")
    print("Scanning and pre-loading dataset images (alpha composited on white)...")

    raw_train = scan_folder(TRAIN_DIR)
    test_records = scan_folder(TEST_DIR)
    clean_train, removed_info = clean_train_only(raw_train)

    # Identify exact train-test overlaps ONLY for transparent dual reporting (NOT deleted from test)
    train_md5s = {r["md5"] for r in clean_train}
    test_deleak = [r for r in test_records if r["md5"] not in train_md5s]
    print(f"Test set untouched: {len(test_records)} images | de-leaked subset (for reporting): {len(test_deleak)}")

    # Internal stratified train/val split for early stopping & hyperparameter selection (test/ NOT touched)
    tr_split, val_split = stratified_split(clean_train, val_ratio=0.15, seed=SEED)
    print(f"Internal split -> train: {len(tr_split)} | val: {len(val_split)}")

    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(224, scale=(0.75, 1.0), ratio=(0.85, 1.18)),
        transforms.RandomHorizontalFlip(p=0.5),
        transforms.RandomRotation(degrees=12),
        transforms.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.2, hue=0.02),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])
    eval_tf = transforms.Compose([
        transforms.Resize((224, 224)),
        transforms.ToTensor(),
        transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])

    tr_ds = CachedImageDataset([(r["img256"], r["label"], r["path"]) for r in tr_split], train_tf)
    val_ds = CachedImageDataset([(r["img256"], r["label"], r["path"]) for r in val_split], eval_tf)

    tr_loader = DataLoader(tr_ds, batch_size=32, shuffle=True)
    val_loader = DataLoader(val_ds, batch_size=32, shuffle=False)

    # Class balancing via pos_weight (fake=0, genuine=1)
    n_fake = sum(1 for r in tr_split if r["label"] == 0)
    n_gen = sum(1 for r in tr_split if r["label"] == 1)
    pos_weight = torch.tensor([n_fake / max(1, n_gen)], dtype=torch.float32, device=DEVICE)
    print(f"Class balance (train split): fake={n_fake}, genuine={n_gen} | pos_weight={pos_weight.item():.3f}")

    # Progressive fine-tuning: unfreeze upper MobileNetV2 blocks (idx >= 7)
    model = FakeProductCNN(pretrained=True, unfreeze_from=7, dropout=0.35).to(DEVICE)

    backbone_params = [p for n, p in model.model.features.named_parameters() if p.requires_grad]
    head_params = list(model.model.classifier.parameters())
    print(f"Trainable params: backbone={sum(p.numel() for p in backbone_params):,}, head={sum(p.numel() for p in head_params):,}")

    criterion = nn.BCEWithLogitsLoss(pos_weight=pos_weight)

    # Stage 1: Warm up head (3 epochs)
    print("\n--- Stage 1: Head warmup (backbone frozen, 3 epochs) ---")
    for p in backbone_params:
        p.requires_grad = False
    opt1 = torch.optim.AdamW(head_params, lr=1e-3, weight_decay=1e-2)
    for epoch in range(1, 4):
        model.train()
        tot_loss, correct, total = 0.0, 0, 0
        for x, y in tr_loader:
            x = x.to(DEVICE)
            y = y.float().unsqueeze(1).to(DEVICE)
            opt1.zero_grad()
            out = model(x)
            loss = criterion(out, y)
            loss.backward()
            opt1.step()
            tot_loss += loss.item() * x.size(0)
            correct += ((torch.sigmoid(out) >= 0.5).float() == y).sum().item()
            total += x.size(0)
        print(f"  Warmup {epoch}/3 - train_loss={tot_loss/total:.4f} - train_acc={correct/total*100:.2f}%", flush=True)

    # Stage 2: Fine-tune upper MobileNetV2 blocks + head with differential LR + CosineAnnealingLR
    print("\n--- Stage 2: Fine-tuning upper MobileNetV2 blocks (max 18 epochs, patience 5) ---")
    for p in backbone_params:
        p.requires_grad = True
    epochs = 18
    patience = 5
    optimizer = torch.optim.AdamW([
        {"params": backbone_params, "lr": 1.2e-4, "weight_decay": 1e-2},
        {"params": head_params, "lr": 5e-4, "weight_decay": 1e-2},
    ])
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs, eta_min=1e-6)

    best_score = -1.0
    best_val_loss = float("inf")
    best_epoch = 0
    best_state = None
    no_improve = 0
    history = []

    for epoch in range(1, epochs + 1):
        model.train()
        tr_loss, tr_correct, tr_total = 0.0, 0, 0
        for x, y in tr_loader:
            x = x.to(DEVICE)
            y = y.float().unsqueeze(1).to(DEVICE)
            optimizer.zero_grad()
            out = model(x)
            loss = criterion(out, y)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            optimizer.step()
            tr_loss += loss.item() * x.size(0)
            tr_correct += ((torch.sigmoid(out) >= 0.5).float() == y).sum().item()
            tr_total += x.size(0)
        scheduler.step()

        # Validation evaluation (strictly internal val_split, NOT test/)
        model.eval()
        va_loss, va_preds, va_true = 0.0, [], []
        with torch.no_grad():
            for x, y in val_loader:
                x = x.to(DEVICE)
                yf = y.float().unsqueeze(1).to(DEVICE)
                out = model(x)
                va_loss += criterion(out, yf).item() * x.size(0)
                va_preds.extend((torch.sigmoid(out) >= 0.5).long().squeeze(1).cpu().tolist())
                va_true.extend(y.tolist())
        va_loss /= len(val_split)
        va_rep = compute_metrics(va_true, va_preds)
        va_macro_f1 = va_rep["macro_avg"]["f1"]
        history.append({
            "epoch": epoch,
            "train_loss": round(tr_loss / tr_total, 4),
            "train_acc": round(tr_correct / tr_total, 4),
            "val_loss": round(va_loss, 4),
            "val_acc": va_rep["accuracy"],
            "val_macro_f1": va_macro_f1,
        })
        print(
            f"  Epoch {epoch:2d}/{epochs} - tr_loss={tr_loss/tr_total:.4f} tr_acc={tr_correct/tr_total*100:5.2f}% "
            f"| val_loss={va_loss:.4f} val_acc={va_rep['accuracy']*100:5.2f}% val_macro_F1={va_macro_f1*100:5.2f}%",
            flush=True,
        )

        # Select best checkpoint by internal val macro-F1 (tie-break by lower val_loss)
        if va_macro_f1 > best_score + 1e-4 or (abs(va_macro_f1 - best_score) <= 1e-4 and va_loss < best_val_loss):
            best_score = va_macro_f1
            best_val_loss = va_loss
            best_epoch = epoch
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
            no_improve = 0
        else:
            no_improve += 1
            if no_improve >= patience:
                print(f"  Early stopping at epoch {epoch} (best epoch {best_epoch}, val_macro_F1={best_score*100:.2f}%)")
                break

    model.load_state_dict(best_state)

    # Tune decision threshold ONLY on internal val_split (never test/)
    _, val_probs, _ = evaluate_tta(model, val_split, eval_tf, threshold=0.5)
    val_y = np.array([r["label"] for r in val_split])
    best_thresh, best_th_f1 = 0.5, -1.0
    for th in np.arange(0.35, 0.66, 0.025):
        preds_th = (val_probs >= th).astype(int)
        f1_th = compute_metrics(val_y, preds_th)["macro_avg"]["f1"]
        if f1_th > best_th_f1:
            best_th_f1 = f1_th
            best_thresh = round(float(th), 3)
    print(f"\nBest threshold on internal val split (TTA): {best_thresh} (val macro-F1={best_th_f1*100:.2f}%)")

    # Save improved model weights cleanly
    torch.save(model.state_dict(), MODEL_PATH)
    print(f"Saved model weights to: {os.path.abspath(MODEL_PATH)}")

    # Save threshold metadata next to model for AI/predict.py
    meta = {
        "architecture": "MobileNetV2 (unfreeze_from=7, dropout=0.35)",
        "normalization": {"mean": IMAGENET_MEAN, "std": IMAGENET_STD},
        "threshold": best_thresh,
        "best_epoch": best_epoch,
        "best_val_macro_f1": round(best_th_f1, 4),
    }
    meta_path = os.path.join(BASE_DIR, "model_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    # FINAL HONEST EVALUATION ON 100% UNTOUCHED HELD-OUT TEST SET
    y_te, p_te, pred_te_05 = evaluate_tta(model, test_records, eval_tf, threshold=0.5)
    rep_05 = compute_metrics(y_te, pred_te_05)
    pred_te_th = (p_te >= best_thresh).astype(int)
    rep_th = compute_metrics(y_te, pred_te_th)

    y_dl, p_dl, pred_dl = evaluate_tta(model, test_deleak, eval_tf, threshold=best_thresh)
    rep_dl = compute_metrics(y_dl, pred_dl)

    print_report("HELD-OUT TEST SET (UNTOUCHED, TTA, thr=0.50)", rep_05)
    print_report(f"HELD-OUT TEST SET (UNTOUCHED, TTA, val-tuned thr={best_thresh})", rep_th)
    print_report(f"HELD-OUT TEST SET (DE-LEAKED SUBSET, TTA, thr={best_thresh})", rep_dl)

    full_report = {
        "meta": meta,
        "dataset": {
            "raw_train": len(raw_train),
            "clean_train": len(clean_train),
            "train_split": len(tr_split),
            "val_split": len(val_split),
            "removed_from_train": removed_info,
            "test_untouched": len(test_records),
            "test_deleaked": len(test_deleak),
        },
        "history": history,
        "test_untouched_tta_050": rep_05,
        "test_untouched_tta_tuned": rep_th,
        "test_deleaked_tta_tuned": rep_dl,
        "elapsed_seconds": round(time.time() - t_start, 1),
    }
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(full_report, f, indent=2)
    print(f"\nSaved full evaluation report to: {REPORT_PATH}")
    print(f"Total elapsed time: {time.time() - t_start:.1f}s")


if __name__ == "__main__":
    train_and_evaluate()
