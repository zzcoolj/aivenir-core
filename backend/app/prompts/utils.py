"""Prompt formatting helpers."""




import re
from typing import List, Dict, Any
from datetime import datetime


_REQUIRED_MATCH_CHECKS = (
    "same_actor",
    "same_direction",
    "same_status",
    "same_timing",
    "defining_mechanism_supported",
    "event_in_window",
)


def has_complete_match_checks(data: Dict[str, Any]) -> bool:
    """Fail closed unless every defining evidence-match dimension is true."""
    checks = data.get("match_checks")
    return isinstance(checks, dict) and all(
        checks.get(key) is True for key in _REQUIRED_MATCH_CHECKS
    )


def infer_output_language(text: str) -> str:
    """Return an explicit prompt language for the three supported UI locales.

    The model must not infer this from a multilingual prompt: provider changes
    can otherwise turn the same English scenario into another language.
    """
    text = text or ""
    cjk_count = sum("\u4e00" <= char <= "\u9fff" for char in text)
    letter_count = sum(char.isalpha() for char in text)
    if cjk_count >= 4 and cjk_count / max(letter_count, 1) >= 0.05:
        return "Chinese"

    words = re.findall(r"[a-zàâçéèêëîïôûùüÿœæ]+", text.lower())
    french_markers = {
        "au", "aux", "avec", "ce", "cette", "dans", "des", "du",
        "elle", "est", "la", "le", "les", "pour", "que", "qui", "sur", "une",
    }
    french_score = sum(word in french_markers for word in words)
    accent_count = sum(char in "àâçéèêëîïôûùüÿœæ" for char in text.lower())
    if french_score >= 4 or accent_count >= 2:
        return "French"

    return "English"


def format_stakeholders_summary(stakeholders: List[Dict[str, Any]]) -> str:
    """Format stakeholders summary."""

















    if not stakeholders:
        return "No stakeholders provided"

    lines = []
    for s in stakeholders:
        name = s.get("name", "Unknown")
        leverage = s.get("leverage", 0)
        resistance = s.get("resistance", 0)
        relationship = s.get("relationship", 0)
        hidden_agenda = s.get("hidden_agenda", "")

        line = (
            f"- **{name}**: "
            f"leverage={leverage}/10, "
            f"resistance={resistance}/10, "
            f"relationship={relationship}/10"
        )
        lines.append(line)

        if hidden_agenda:
            lines.append(f"  incentive or hidden agenda: {hidden_agenda}")

    return "\n".join(lines)


def format_end_states_summary(end_states: List[Dict[str, Any]]) -> str:
    """Format end states summary."""








    if not end_states:
        return "(No remaining end states)"

    lines = []
    for i, es in enumerate(end_states, 1):
        es_id = es.get("id", f"end-state-{i}")
        label = es.get("label", "Unknown")
        description = es.get("description", "")
        probability = es.get("probability", 0)
        time_to_reach = es.get("time_to_reach", "Unknown")

        lines.append(f"{i}. [ID: {es_id}] **{label}** (Probability: {probability:.1%}, Time: {time_to_reach})")
        if description:
            lines.append(f"   {description}")

    return "\n".join(lines)


def format_reality_timeline(reality_checkpoints: List[Dict[str, Any]]) -> str:
    """Format reality timeline."""








    if not reality_checkpoints:
        return "(No observed events)"

    lines = ["# Observed events (timeline)\n"]

    for checkpoint in reality_checkpoints:
        date = checkpoint.get("marked_at", "Unknown time")
        node_label = checkpoint.get("node_label", "Unknown node")
        outcome = checkpoint.get("outcome", "Unknown")
        user_notes = checkpoint.get("user_notes", "")

        if isinstance(date, datetime):
            date_str = date.strftime("%Y-%m-%d")
        else:
            date_str = str(date)

        lines.append(f"- **{date_str}**: {node_label} → {outcome}")
        if user_notes:
            lines.append(f"  Notes: {user_notes}")

    return "\n".join(lines)


def format_pruned_branches(pruned_branch_ids: List[str], all_nodes: Dict[str, Any]) -> str:
    """Format pruned branches."""









    if not pruned_branch_ids:
        return "(No excluded branches)"

    lines = []
    for branch_id in pruned_branch_ids:
        node = all_nodes.get(branch_id)
        if node:
            label = node.get("label", "Unknown")
            lines.append(f"- {label} (ID: {branch_id})")
        else:
            lines.append(f"- Unknown branch (ID: {branch_id})")

    return "\n".join(lines)


def format_key_indicators(indicators: List[str]) -> str:
    """Format key indicators."""








    if not indicators:
        return "(No specific indicators)"

    return ", ".join(f'"{ind}"' for ind in indicators)


def truncate_text(text: str, max_length: int = 500) -> str:
    """Truncate text."""









    if len(text) <= max_length:
        return text

    return text[:max_length] + "...(truncated)"


def validate_json_structure(data: Dict[str, Any], required_keys: List[str]) -> List[str]:
    """Validate json structure."""









    errors = []

    for key in required_keys:
        if key not in data:
            errors.append(f"Missing required key: {key}")

    return errors
