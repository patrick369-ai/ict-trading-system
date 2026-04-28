"""Sanity tests: imports, config files, knowledge base."""

from pathlib import Path

from ict_trader import __version__


def test_version() -> None:
    """Version is defined."""
    assert __version__ == "0.1.0"


def test_config_files_exist() -> None:
    """All expected config files exist."""
    config_dir = Path(__file__).parent.parent.parent / "config"
    expected = [
        "system.yaml",
        "llm.yaml",
        "broker.yaml",
        "risk_params.yaml",
        "trading_mode.yaml",
        "instruments.yaml",
        "ranker.yaml",
        "notification.yaml",
        "schedule.yaml",
    ]
    for f in expected:
        assert (config_dir / f).exists(), f"Missing config: {f}"


def test_knowledge_base_loaded() -> None:
    """Knowledge base directory structure is intact."""
    kb = Path(__file__).parent.parent.parent / "knowledge"
    assert kb.exists()
    assert (kb / "concepts").exists()
    assert (kb / "sops").exists()
    assert (kb / "events.yaml").exists()
    # Floor counts after Decision #27 taxonomy v2.1 reorg (corpus grows over time
    # as new atoms / SOPs are authored — only assert that the floor isn't violated).
    concepts = list((kb / "concepts").rglob("*.yaml"))
    sops = list((kb / "sops").rglob("*.yaml"))
    assert len(concepts) >= 34, f"Expected ≥34 concept YAMLs, found {len(concepts)}"
    assert len(sops) >= 30, f"Expected ≥30 SOP YAMLs, found {len(sops)}"
