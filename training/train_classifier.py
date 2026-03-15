import os
from pathlib import Path
import inspect

import evaluate
import numpy as np
from datasets import DatasetDict, load_dataset
from sklearn.metrics import accuracy_score, classification_report, f1_score
from transformers import (
    AutoModelForSequenceClassification,
    AutoTokenizer,
    DataCollatorWithPadding,
    Trainer,
    TrainingArguments,
    set_seed,
)

LABELS = ["fake_news", "scam", "phishing", "job", "investment", "social"]
LABEL2ID = {label: idx for idx, label in enumerate(LABELS)}
ID2LABEL = {idx: label for label, idx in LABEL2ID.items()}


def _validate_labels(dataset: DatasetDict) -> None:
    for split_name in dataset.keys():
        unknown = {
            label
            for label in dataset[split_name]["label"]
            if label not in LABEL2ID
        }
        if unknown:
            raise ValueError(f"Unknown labels in {split_name}: {sorted(unknown)}")


def _load_data(train_file: str, dev_file: str, test_file: str) -> DatasetDict:
    dataset = load_dataset(
        "json",
        data_files={
            "train": train_file,
            "validation": dev_file,
            "test": test_file,
        },
    )
    _validate_labels(dataset)
    return dataset


def main() -> None:
    base_model = os.getenv("BASE_MODEL", "bert-base-chinese")
    out_dir = Path(os.getenv("OUT_DIR", "artifacts/risk_classifier"))
    train_file = os.getenv("TRAIN_FILE", "data/train.jsonl")
    dev_file = os.getenv("DEV_FILE", "data/dev.jsonl")
    test_file = os.getenv("TEST_FILE", "data/test.jsonl")
    num_epochs = float(os.getenv("NUM_EPOCHS", "3"))
    train_batch_size = int(os.getenv("TRAIN_BATCH_SIZE", "8"))
    eval_batch_size = int(os.getenv("EVAL_BATCH_SIZE", "8"))

    out_dir.mkdir(parents=True, exist_ok=True)
    set_seed(42)

    dataset = _load_data(train_file, dev_file, test_file)
    tokenizer = AutoTokenizer.from_pretrained(base_model)

    def preprocess(batch: dict[str, list[str]]) -> dict[str, list[int] | list[list[int]]]:
        tokenized = tokenizer(
            batch["text"],
            truncation=True,
            max_length=256,
        )
        tokenized["labels"] = [LABEL2ID[label] for label in batch["label"]]
        return tokenized

    encoded = dataset.map(
        preprocess,
        batched=True,
        remove_columns=dataset["train"].column_names,
    )

    model = AutoModelForSequenceClassification.from_pretrained(
        base_model,
        num_labels=len(LABELS),
        id2label=ID2LABEL,
        label2id=LABEL2ID,
    )

    accuracy_metric = evaluate.load("accuracy")
    f1_metric = evaluate.load("f1")

    def compute_metrics(eval_pred: tuple[np.ndarray, np.ndarray]) -> dict[str, float]:
        logits, labels = eval_pred
        preds = np.argmax(logits, axis=-1)
        acc = accuracy_metric.compute(predictions=preds, references=labels)["accuracy"]
        macro_f1 = f1_metric.compute(
            predictions=preds,
            references=labels,
            average="macro",
        )["f1"]
        return {"accuracy": float(acc), "macro_f1": float(macro_f1)}

    training_args = TrainingArguments(
        output_dir=str(out_dir / "checkpoints"),
        eval_strategy="epoch",
        save_strategy="epoch",
        save_total_limit=2,
        learning_rate=2e-5,
        num_train_epochs=num_epochs,
        per_device_train_batch_size=train_batch_size,
        per_device_eval_batch_size=eval_batch_size,
        weight_decay=0.01,
        logging_steps=10,
        load_best_model_at_end=True,
        metric_for_best_model="macro_f1",
        greater_is_better=True,
        report_to=[],
    )

    trainer_kwargs = {
        "model": model,
        "args": training_args,
        "train_dataset": encoded["train"],
        "eval_dataset": encoded["validation"],
        "data_collator": DataCollatorWithPadding(tokenizer=tokenizer),
        "compute_metrics": compute_metrics,
    }
    trainer_signature = inspect.signature(Trainer.__init__)
    if "tokenizer" in trainer_signature.parameters:
        trainer_kwargs["tokenizer"] = tokenizer
    elif "processing_class" in trainer_signature.parameters:
        trainer_kwargs["processing_class"] = tokenizer

    trainer = Trainer(**trainer_kwargs)

    trainer.train()

    trainer.model.save_pretrained(str(out_dir))
    tokenizer.save_pretrained(str(out_dir))

    test_predictions = trainer.predict(encoded["test"])
    y_true = test_predictions.label_ids
    y_pred = np.argmax(test_predictions.predictions, axis=-1)

    accuracy = accuracy_score(y_true, y_pred)
    macro_f1 = f1_score(y_true, y_pred, average="macro", zero_division=0)
    report = classification_report(
        y_true,
        y_pred,
        labels=[LABEL2ID[label] for label in LABELS],
        target_names=LABELS,
        digits=4,
        zero_division=0,
    )

    print("=== Test Metrics ===")
    print(f"Accuracy: {accuracy:.4f}")
    print(f"Macro-F1: {macro_f1:.4f}")
    print("Classification Report:")
    print(report)
    print(f"Model and tokenizer saved to: {out_dir}")


if __name__ == "__main__":
    main()
