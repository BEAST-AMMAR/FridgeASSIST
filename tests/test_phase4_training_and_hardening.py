import pytest
import os
import torch
import torch.nn as nn
from pathlib import Path
import yaml

from src.dataset.dataloader import extract_item_group, get_grouped_split_indices
from src.train import FreshnessTrainer, DEFAULT_CONFIG
from src.evaluate import ModelEvaluator
from src.ml.calibration import compute_ece


class TestGroupedSplitAndLeakagePrevention:
    """Verifies that dataset partitioning strictly prevents item-level data leakage (FA-10)."""

    def test_extract_item_group_normalization(self):
        cases = [
            ("data/processed/fresh/apple_01_aug2.jpg", "apple_01"),
            ("data/processed/rotten/banana_frame04.png", "banana"),
            ("data/processed/fresh/cucumber_rot90.jpg", "cucumber"),
            ("data/processed/fresh/fresh_apple_v1.jpg", "fresh_apple"),
            ("data/processed/rotten/orange_flip_crop.png", "orange"),
        ]
        for path, expected_group in cases:
            assert extract_item_group(path) == expected_group

    def test_grouped_split_zero_overlap(self):
        # 5 distinct items, each with 4 burst/augmentation frames (20 total images)
        synthetic_paths = []
        for item in ["apple_01", "apple_02", "banana_01", "cucumber_01", "orange_01"]:
            for aug in ["_aug1.jpg", "_aug2.jpg", "_rot15.jpg", "_crop.jpg"]:
                synthetic_paths.append(f"data/test/{item}{aug}")

        train_indices, val_indices = get_grouped_split_indices(synthetic_paths, train_ratio=0.8, seed=42)

        # All indices must be accounted for
        assert len(train_indices) + len(val_indices) == len(synthetic_paths)
        assert set(train_indices).isdisjoint(set(val_indices))

        # Crucial: Item groups in train must be completely disjoint from val
        train_groups = {extract_item_group(synthetic_paths[i]) for i in train_indices}
        val_groups = {extract_item_group(synthetic_paths[i]) for i in val_indices}

        overlap = train_groups.intersection(val_groups)
        assert len(overlap) == 0, f"Found data leakage across split: {overlap}"
        assert len(val_groups) > 0


class TestTrainerSpoilageWeighting:
    """Verifies that the trainer penalizes false negatives on spoiled produce (FA-11)."""

    def test_loss_criterion_weights(self):
        cfg = DEFAULT_CONFIG.copy()
        cfg['spoilage_weight'] = 2.5
        cfg['epochs'] = 1

        trainer = FreshnessTrainer(cfg)
        assert isinstance(trainer.criterion, nn.CrossEntropyLoss)
        assert trainer.criterion.weight is not None
        assert float(trainer.criterion.weight[1]) == 2.5
        assert float(trainer.criterion.weight[0]) == 1.0

    def test_validate_epoch_spoiled_recall(self):
        cfg = DEFAULT_CONFIG.copy()
        trainer = FreshnessTrainer(cfg)

        # Create dummy dataloader with 4 samples: 2 fresh (0), 2 spoiled (1)
        dummy_images = torch.randn(4, 3, 224, 224)
        dummy_labels = torch.tensor([0, 0, 1, 1])
        dummy_paths = ["p1", "p2", "p3", "p4"]

        class DummyDataset(torch.utils.data.Dataset):
            def __len__(self):
                return 4

            def __getitem__(self, idx):
                return dummy_images[idx], dummy_labels[idx], dummy_paths[idx]

        val_loader = torch.utils.data.DataLoader(DummyDataset(), batch_size=4)
        metrics = trainer.validate_epoch(val_loader)

        assert "recall_spoiled" in metrics
        assert 0.0 <= metrics["recall_spoiled"] <= 1.0
        assert "loss" in metrics
        assert "accuracy" in metrics


class TestEvaluationAndCalibrationMetrics:
    """Verifies advanced evaluation metrics computation including ROC-AUC, Brier score, and ECE (FA-12, FA-14)."""

    def test_compute_ece(self):
        # Perfect calibration test
        probs = [0.1, 0.2, 0.8, 0.9]
        labels = [0, 0, 1, 1]
        ece = compute_ece(probs, labels, n_bins=5)
        assert 0.0 <= ece <= 0.2

    def test_evaluator_metrics_structure(self, tmp_path):
        # Save a dummy model checkpoint
        from src.models.cnn_model import create_model
        from src.utils import save_model

        model = create_model("FreshnessCNN", num_classes=2)
        model_path = str(tmp_path / "test_model.pt")
        save_model(model, model_path)

        evaluator = ModelEvaluator(model_path=model_path)

        # Create dummy test dataset
        dummy_images = torch.randn(6, 3, 224, 224)
        dummy_labels = torch.tensor([0, 0, 0, 1, 1, 1])
        dummy_paths = [f"path_{i}" for i in range(6)]

        class DummyTestDataset(torch.utils.data.Dataset):
            def __len__(self):
                return 6

            def __getitem__(self, idx):
                return dummy_images[idx], dummy_labels[idx], dummy_paths[idx]

        test_loader = torch.utils.data.DataLoader(DummyTestDataset(), batch_size=3)
        res = evaluator.evaluate(test_loader)

        metrics = res["metrics"]
        assert "spoilage_recall" in metrics
        assert "roc_auc" in metrics
        assert "brier_score" in metrics
        assert "ece_uncalibrated" in metrics
        assert "ece_calibrated" in metrics

        # Test saving results to json
        results_dir = str(tmp_path / "results")
        evaluator.save_results(results_dir)
        saved_file = Path(results_dir) / "evaluation_results.json"
        assert saved_file.exists()


class TestProductionHardeningArtifacts:
    """Verifies that production packaging configuration adheres to security best practices (FA-08, FA-18)."""

    def test_dockerfile_security_and_entrypoint(self):
        dockerfile_path = Path("Dockerfile")
        assert dockerfile_path.exists()
        content = dockerfile_path.read_text()

        # Non-root user execution
        assert "USER appuser" in content or "useradd" in content
        # Port 8000 exposed
        assert "EXPOSE 8000" in content
        # Production uvicorn ASGI launch
        assert "uvicorn" in content and "src.main:app" in content

    def test_docker_compose_valid_yaml_and_services(self):
        compose_path = Path("docker-compose.yml")
        assert compose_path.exists()

        with open(compose_path, "r") as f:
            compose_data = yaml.safe_load(f)

        assert "services" in compose_data
        services = compose_data["services"]
        assert "fridgeassist-db" in services
        assert "fridgeassist-api" in services

        # Check PostgreSQL configuration
        db_service = services["fridgeassist-db"]
        assert "postgres" in db_service.get("image", "")

        # Check API service port binding
        api_service = services["fridgeassist-api"]
        assert "8000:8000" in api_service.get("ports", [])

    def test_env_example_completeness(self):
        env_path = Path(".env.example")
        assert env_path.exists()
        content = env_path.read_text()

        required_keys = [
            "DATABASE_URL",
            "STORAGE_ROOT",
            "DEVICE_MAX_DRIFT_SECONDS",
            "CORS_ORIGINS",
        ]
        for key in required_keys:
            assert f"{key}=" in content
        assert "JWT_SECRET_KEY=" in content or "JWT_SECRET=" in content
