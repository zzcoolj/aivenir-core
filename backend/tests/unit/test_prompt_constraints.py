"""Regression checks for safety-critical generation prompt constraints."""

from app.prompts.templates import PROMPT_GENERATE_PATHS, render_prompt


def test_path_prompt_requires_steps_to_match_its_target_end_state():
    prompt = render_prompt(
        PROMPT_GENERATE_PATHS,
        context="Scenario",
        stakeholders_summary="Stakeholder",
        end_state_label="Restricted one-client launch",
        end_state_description="Only one client enters production.",
        end_state_indicators="[\"one client\"]",
        end_state_time_to_reach="nine months",
        num_paths=2,
        max_depth=4,
        output_language="English",
    )

    assert "must remain causally compatible with the target end state" in prompt
    assert "dual-client production launch" in prompt
