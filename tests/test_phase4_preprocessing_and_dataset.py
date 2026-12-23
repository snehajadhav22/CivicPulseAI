"""
Phase 4 - Step 1 & Step 2 automated tests:
Multilingual NLP preprocessing (EN/HI/MR), Devanagari matras & danda preservation,
empty/invalid input safety, deterministic priority rubric, CSV dataset validation,
synthetic data marking, and zero train/val/test leakage.
"""

from pathlib import Path
import pandas as pd
import pytest

from ml_pipeline.build_dataset import (
    validate_complaints_dataframe,
    validate_duplicate_pairs_dataframe,
    verify_no_split_leakage,
)
from ml_pipeline.preprocessing import (
    ALLOWED_PRIORITIES,
    CORE_CATEGORIES,
    PRIORITY_RUBRIC,
    PRIORITY_RUBRIC_PRECEDENCE,
    assign_priority_from_rubric,
    clean_text,
    preprocess_complaint,
    tokenize_text,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_english_preprocessing_removes_pii_and_stopwords():
    raw = "Urgent! Water pipe leaking at Dadar https://example.com call +91 9876543210 or test@example.com."
    cleaned = clean_text(raw, language="en")
    assert "https://example.com" not in cleaned
    assert "9876543210" not in cleaned
    assert "test@example.com" not in cleaned
    assert "water pipe leaking" in cleaned

    tokens = tokenize_text(raw, language="en", remove_stopwords=True)
    assert "at" not in tokens
    assert "or" not in tokens
    assert "water" in tokens and "leaking" in tokens


def test_hindi_text_and_matras_preserved_without_stemming():
    raw = "मुख्य सड़क पर कचरे का ढेर है और पानी की पाइपलाइन टूट गई है।"
    cleaned = clean_text(raw, language="hi", preserve_punctuation=True)
    assert "सड़क" in cleaned
    assert "कचरे" in cleaned
    assert "पाइपलाइन" in cleaned
    assert "।" in cleaned

    tokens = tokenize_text(raw, language="hi", remove_stopwords=True)
    # Matras & full Devanagari words must stay intact (no character-splitting or stemming)
    assert "मुख्य" in tokens
    assert "सड़क" in tokens
    assert "कचरे" in tokens
    assert "पाइपलाइन" in tokens
    assert "और" not in tokens
    assert "का" not in tokens


def test_marathi_text_matras_and_punctuation_preserved():
    raw = "मुख्य चौकाजवळचा पथदिवा तीन दिवसांपासून बंद आहे! कचऱ्याची कुंडी भरली आहे।"
    cleaned = clean_text(raw, language="mr", preserve_punctuation=True)
    assert "चौकाजवळचा" in cleaned
    assert "कचऱ्याची" in cleaned
    assert "दिवसांपासून" in cleaned
    assert "!" in cleaned and "।" in cleaned

    tokens = tokenize_text(raw, language="mr", remove_stopwords=True)
    assert "चौकाजवळचा" in tokens
    assert "कचऱ्याची" in tokens
    assert "कुंडी" in tokens
    assert "आहे" not in tokens


def test_empty_and_invalid_descriptions_handled_safely():
    for bad in [None, "", "   \t\n  ", "!!!...", "short", 12345]:
        res = preprocess_complaint(bad)
        assert res["is_valid"] is False
        assert isinstance(res["tokens"], list)
        assert isinstance(res["cleaned_text"], str)


def test_priority_rubric_is_documented_and_deterministic():
    assert len(PRIORITY_RUBRIC_PRECEDENCE) == 3
    assert set(PRIORITY_RUBRIC.keys()) == set(ALLOWED_PRIORITIES)
    for tier, info in PRIORITY_RUBRIC.items():
        assert info["rule"]
        assert info["summary"]
        assert len(info["examples"]) >= 3

    p_high, r_high = assign_priority_from_rubric(
        "Drainage", immediate_safety_risk=True, public_health_hazard=True
    )
    assert p_high == "High"
    assert "immediate safety risk" in r_high

    p_med, _ = assign_priority_from_rubric("Roads and Potholes", duration_days=4, minor_only=False)
    assert p_med == "Medium"

    p_low, _ = assign_priority_from_rubric("Streetlights", duration_days=1, minor_only=True)
    assert p_low == "Low"

    # Deterministic repeat check
    assert assign_priority_from_rubric("Drainage", immediate_safety_risk=True) == assign_priority_from_rubric(
        "Drainage", immediate_safety_risk=True
    )

    with pytest.raises(ValueError):
        assign_priority_from_rubric("Unknown Category")


def test_priority_rubric_precedence_and_duration_validation():
    # Precedence: High -> Low -> Medium
    p_high_override, _ = assign_priority_from_rubric(
        "Drainage",
        immediate_safety_risk=True,
        duration_days=0,
        minor_only=True,
    )
    assert p_high_override == "High"

    for days in (0, 1, 2):
        p_low, _ = assign_priority_from_rubric("Streetlights", duration_days=days, minor_only=True)
        assert p_low == "Low"

    # Exactly duration_days == 3 transitions minor_only=True from Low to Medium
    p_med_at_3, _ = assign_priority_from_rubric("Streetlights", duration_days=3, minor_only=True)
    assert p_med_at_3 == "Medium"

    for days in (0, 1, 2, 3):
        p_med_non_minor, _ = assign_priority_from_rubric("Garbage and Sanitation", duration_days=days, minor_only=False)
        assert p_med_non_minor == "Medium"

    for bad_days in (-1, -10, True, False, "2", 1.5, None):
        with pytest.raises(ValueError):
            assign_priority_from_rubric("Drainage", duration_days=bad_days, minor_only=True)


def test_generated_datasets_and_leakage_free_splits_are_valid():
    comp_path = DATA_DIR / "civicpulse_complaints_dataset.csv"
    dup_path = DATA_DIR / "civicpulse_duplicate_pairs.csv"
    assert comp_path.is_file()
    assert dup_path.is_file()

    df_all = pd.read_csv(comp_path)
    summary = validate_complaints_dataframe(df_all)
    assert summary["total_rows"] == 4050
    assert summary["by_language"] == {"en": 1350, "hi": 1350, "mr": 1350}
    assert summary["by_city"] == {"Mumbai": 1350, "Pune": 1350, "Nashik": 1350}
    assert summary["by_priority"] == {"High": 1350, "Medium": 1350, "Low": 1350}
    assert set(summary["by_category"].keys()) == set(CORE_CATEGORIES)

    df_dup = pd.read_csv(dup_path)
    dup_summary = validate_duplicate_pairs_dataframe(df_dup)
    assert dup_summary["total_pairs"] == 900

    train_df = pd.read_csv(DATA_DIR / "complaints_train.csv")
    val_df = pd.read_csv(DATA_DIR / "complaints_val.csv")
    test_df = pd.read_csv(DATA_DIR / "complaints_test.csv")
    dup_train = pd.read_csv(DATA_DIR / "duplicate_pairs_train.csv")
    dup_val = pd.read_csv(DATA_DIR / "duplicate_pairs_val.csv")
    dup_test = pd.read_csv(DATA_DIR / "duplicate_pairs_test.csv")

    assert len(train_df) == 2700
    assert len(val_df) == 675
    assert len(test_df) == 675
    assert len(train_df) + len(val_df) + len(test_df) == len(df_all)
    assert bool((df_all["is_synthetic"] == True).all())  # noqa: E712
    assert bool((df_dup["is_synthetic"] == True).all())  # noqa: E712

    # Explicitly check template_group_id disjointness across splits
    assert not (set(train_df["template_group_id"]) & set(val_df["template_group_id"]))
    assert not (set(train_df["template_group_id"]) & set(test_df["template_group_id"]))
    assert not (set(val_df["template_group_id"]) & set(test_df["template_group_id"]))

    verify_no_split_leakage(train_df, val_df, test_df, dup_train, dup_val, dup_test)


def test_dataset_validator_catches_invalid_labels_and_duplicates():
    df_valid = pd.read_csv(DATA_DIR / "civicpulse_complaints_dataset.csv").head(5).copy()

    bad_cat = df_valid.copy()
    bad_cat.loc[0, "category"] = "InventedCategory"
    with pytest.raises(ValueError, match="Invalid category labels"):
        validate_complaints_dataframe(bad_cat)

    bad_dup = pd.concat([df_valid.iloc[[0]], df_valid], ignore_index=True)
    with pytest.raises(ValueError, match="duplicate"):
        validate_complaints_dataframe(bad_dup)
