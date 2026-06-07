#!/usr/bin/env python3
"""
使用 bert-base-chinese 微调多分类（标签为 categories.id，仅出现在训练集中的叶子类）。

依赖: pip install -r requirements-ml.txt

示例::
    venv\\Scripts\\python.exe scripts\\train_category_classifier.py \\
        --train-file data\\category_train.tsv \\
        --output-dir models\\category_classifier \\
        --epochs 3 --batch-size 16
"""
from __future__ import annotations

import os

os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
for p in (BACKEND, ROOT):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)


def _read_tsv(path: Path) -> tuple[list[str], list[int]]:
    texts: list[str] = []
    cat_ids: list[int] = []
    with path.open(encoding="utf-8") as f:
        for line_no, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t", 1)
            if len(parts) < 2:
                print(f"跳过畸形行 {line_no}: {line[:80]}", file=sys.stderr)
                continue
            try:
                cid = int(parts[0].strip())
            except ValueError:
                continue
            title = parts[1].strip().replace("\t", " ")
            if not title:
                continue
            texts.append(title)
            cat_ids.append(cid)
    return texts, cat_ids


def main() -> int:
    ap = argparse.ArgumentParser(description="BERT 微调：商品标题 -> 叶子分类 id")
    ap.add_argument(
        "--train-file",
        type=Path,
        default=ROOT / "data" / "category_train.tsv",
        help="prepare_category_training_data.py 生成的 TSV",
    )
    ap.add_argument(
        "--output-dir",
        type=Path,
        default=ROOT / "models" / "category_classifier",
    )
    ap.add_argument("--model-name", default="bert-base-chinese")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--batch-size", type=int, default=16)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--max-length", type=int, default=128)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--cpu", action="store_true", help="强制使用 CPU")
    args = ap.parse_args()

    if not args.train_file.is_file():
        print(f"训练文件不存在: {args.train_file}", file=sys.stderr)
        return 1

    try:
        import numpy as np
        import torch
        from datasets import Dataset
        from transformers import (
            AutoModelForSequenceClassification,
            AutoTokenizer,
            DataCollatorWithPadding,
            Trainer,
            TrainingArguments,
        )
    except ImportError as exc:
        print(
            "缺少依赖，请先安装: pip install -r requirements-ml.txt\n"
            f"原始错误: {exc}",
            file=sys.stderr,
        )
        return 1

    texts, cat_ids = _read_tsv(args.train_file)
    if len(texts) < 2:
        print("训练样本少于 2 条。", file=sys.stderr)
        return 2
    if len(texts) < 32:
        print(f"样本较少 ({len(texts)})，建议至少几百条再训练。", file=sys.stderr)

    unique_ids = sorted(set(cat_ids))
    if len(unique_ids) < 2:
        print("标签种类不足 2，退出。", file=sys.stderr)
        return 2

    label2id = {str(cid): i for i, cid in enumerate(unique_ids)}
    id2label = {i: str(cid) for i, cid in enumerate(unique_ids)}

    labels_idx = [label2id[str(c)] for c in cat_ids]
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)

    n = len(texts)
    indices = list(range(n))
    random.shuffle(indices)
    va_n = max(1, n // 10)
    va_n = min(va_n, n - 1)
    tr_idx = indices[: n - va_n]
    va_idx = indices[n - va_n :]
    has_eval = len(va_idx) > 0 and len(tr_idx) > 0

    tokenizer = AutoTokenizer.from_pretrained(args.model_name)

    def build_subset(idxs: list[int]) -> dict:
        return {
            "text": [texts[i] for i in idxs],
            "labels": [labels_idx[i] for i in idxs],
        }

    train_ds = Dataset.from_dict(build_subset(tr_idx))
    eval_ds = Dataset.from_dict(build_subset(va_idx)) if has_eval else None

    def tokenize_fn(examples):
        return tokenizer(
            examples["text"],
            truncation=True,
            max_length=args.max_length,
        )

    train_tok = train_ds.map(tokenize_fn, batched=True, remove_columns=["text"])
    if has_eval:
        eval_tok = eval_ds.map(tokenize_fn, batched=True, remove_columns=["text"])
    else:
        eval_tok = None

    model = AutoModelForSequenceClassification.from_pretrained(
        args.model_name,
        num_labels=len(unique_ids),
        id2label=id2label,
        label2id=label2id,
    )

    args.output_dir.mkdir(parents=True, exist_ok=True)
    label_map_path = args.output_dir / "bert_category_label_map.json"
    with label_map_path.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "model_type": "bert-base-chinese-multiclass",
                "num_labels": len(unique_ids),
                "label2id": label2id,
                "id2label": {str(k): v for k, v in id2label.items()},
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    use_cuda = (not args.cpu) and torch.cuda.is_available()
    training_args = TrainingArguments(
        output_dir=str(args.output_dir),
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        per_device_eval_batch_size=args.batch_size,
        learning_rate=args.lr,
        warmup_steps=min(500, max(1, len(train_tok) // args.batch_size)),
        weight_decay=0.01,
        logging_steps=max(1, len(train_tok) // (args.batch_size * 10)),
        eval_strategy="epoch" if has_eval else "no",
        save_strategy="epoch",
        load_best_model_at_end=bool(has_eval),
        metric_for_best_model="eval_loss" if has_eval else None,
        greater_is_better=False,
        save_total_limit=2,
        report_to=[],
        fp16=use_cuda,
    )

    data_collator = DataCollatorWithPadding(tokenizer)

    def compute_metrics(eval_pred):
        logits, labels = eval_pred
        preds = np.argmax(logits, axis=-1)
        acc = float((preds == labels).mean())
        return {"accuracy": acc}

    trainer = Trainer(
        model=model,
        args=training_args,
        train_dataset=train_tok,
        eval_dataset=eval_tok if has_eval else None,
        data_collator=data_collator,
        compute_metrics=compute_metrics if has_eval else None,
    )
    trainer.train()

    trainer.save_model(str(args.output_dir))
    tokenizer.save_pretrained(str(args.output_dir))
    print(f"模型已保存到: {args.output_dir}")
    print(f"标签映射: {label_map_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
