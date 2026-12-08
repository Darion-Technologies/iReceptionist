from pathlib import Path

import pytest

from ireceptionist.config import (
    ClientConfig,
    ClientConfigNotFoundError,
    build_agent_instructions,
    format_inr_lakhs,
    load_client_config,
    resolve_client_by_did,
    save_client_config,
)


def test_load_demo_realty_config() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    assert cfg.client_id == "darion_demo_realty"
    assert cfg.agency.name == "Darion Signature Estates"
    assert cfg.qualification.min_budget_inr == 4_500_000
    assert len(cfg.inventory) == 3
    assert cfg.voice_pipeline.tts_provider == "sarvam"


def test_load_missing_client_raises() -> None:
    with pytest.raises(ClientConfigNotFoundError):
        load_client_config("non_existent_client", Path("configs/clients"))


def test_format_inr_lakhs_and_crores() -> None:
    assert format_inr_lakhs(4_500_000) == "₹45.0 Lakhs"
    assert format_inr_lakhs(24_000_000) == "₹2.40 Cr"


def test_build_agent_instructions_includes_inventory_and_guardrails() -> None:
    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    prompt = build_agent_instructions(cfg)
    assert "Darion Signature Estates" in prompt
    assert "Darion Meadows" in prompt
    assert "₹45.0 Lakhs" in prompt
    assert "record_qualified_lead" in prompt
    assert "check_calendar_availability" in prompt
    assert "book_site_visit" in prompt


def test_resolve_client_by_did_and_vertical_prompt(tmp_path: Path) -> None:
    base_cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    save_client_config(base_cfg, tmp_path)

    clinic_cfg = ClientConfig.model_validate(
        {
            "client_id": "careplus_clinic",
            "vertical": "clinic",
            "agency": {
                "name": "CarePlus Dental",
                "city": "Bengaluru",
                "failover_agent_name": "Dr. Rao",
                "failover_agent_phone": "+919845001122",
            },
            "integrations": {"telephony_did": "+918041112233"},
        }
    )
    save_client_config(clinic_cfg, tmp_path)

    matched = resolve_client_by_did("8041112233", tmp_path, "darion_demo_realty")
    assert matched.client_id == "careplus_clinic"

    unmatched = resolve_client_by_did("+914099999999", tmp_path, "darion_demo_realty")
    assert unmatched.client_id == "darion_demo_realty"

    clinic_prompt = build_agent_instructions(clinic_cfg)
    assert "patient reception coordinator" in clinic_prompt
    assert "RERA" not in clinic_prompt


def test_build_agent_instructions_caller_id_and_returning_memory() -> None:
    from ireceptionist.integrations import ReturningCallerProfile

    cfg = load_client_config("darion_demo_realty", Path("configs/clients"))
    profile = ReturningCallerProfile(
        caller_name="Pawan Darivemula",
        caller_phone="+917702856454",
        preferred_locations=["Tellapur"],
        asset_category="gated_villas",
    )
    unverified_prompt = build_agent_instructions(
        cfg,
        caller_phone="+917702856454",
        returning_caller=profile,
    )
    assert "Pawan Darivemula" not in unverified_prompt
    assert "Prior interest on file" not in unverified_prompt
    prompt = build_agent_instructions(
        cfg,
        caller_phone="+917702856454",
        returning_caller=profile,
        caller_identity_verified=True,
    )
    assert "+917702856454" in prompt
    assert "preferred number" in prompt
    assert "Pawan Darivemula" in prompt
    assert "DO NOT ask for their name again" in prompt
