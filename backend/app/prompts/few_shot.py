"""
Few-shot examples
Examples for consistent model responses.
"""

import json

# ============================================================================
# End-state examples
# ============================================================================

EXAMPLE_END_STATES_GOOD = {
    "input": {
        "context": "A 40-person SaaS company has USD 5 million in ARR and an acquisition offer at an USD 80 million valuation. It serves small and midsize firms and faces strong competition.",
        "stakeholders": [
            {"name": "CEO", "leverage": 9, "resistance": 5, "relationship": 8, "hidden_agenda": "Wants financial independence"},
            {"name": "CTO", "leverage": 7, "resistance": 8, "relationship": 7, "hidden_agenda": "Fears losing influence over technical decisions after acquisition"},
            {"name": "Investor", "leverage": 8, "resistance": 7, "relationship": 6, "hidden_agenda": "Wants an exit within three years"}
        ]
    },
    "output": {
        "end_states": [
            {
                "id": "end-state-1",
                "label": "Acquisition and integration as a business unit",
                "description": "The private equity buyer acquires the company. The original team retains operating authority for two years, and the founder leads the business unit as it integrates.",
                "probability": 0.30,
                "desirability": 0.6,
                "time_to_reach": "6 to 9 months",
                "key_indicators": [
                    "Transaction closes",
                    "Founder proceeds exceed USD 20 million",
                    "More than half of employee option value realized",
                    "Operating authority retained for two years"
                ],
                "stakeholder_favorability": {
                    "CEO": 0.7,
                    "CTO": 0.4,
                    "Investor": 0.9
                }
            },
            {
                "id": "end-state-2",
                "label": "Independent IPO",
                "description": "The company declines the offer, reaches USD 50 million ARR within three years, and goes public at a market value above USD 500 million. The founder retains control.",
                "probability": 0.15,
                "desirability": 0.95,
                "time_to_reach": "36 to 48 months",
                "key_indicators": [
                    "ARR above USD 50 million",
                    "IPO complete",
                    "Market value above USD 500 million",
                    "Founder holds more than 30 percent"
                ],
                "stakeholder_favorability": {
                    "CEO": 0.95,
                    "CTO": 0.9,
                    "Investor": 0.7
                }
            },
            {
                "id": "end-state-3",
                "label": "Profitable midsize company",
                "description": "The company declines the offer and grows at 30 percent annually. It remains independent at USD 20 million ARR with an EBITDA margin above 20 percent.",
                "probability": 0.35,
                "desirability": 0.7,
                "time_to_reach": "24 to 36 months",
                "key_indicators": [
                    "ARR above USD 20 million",
                    "EBITDA margin above 20 percent",
                    "Fewer than 200 employees",
                    "Continued independent operation"
                ],
                "stakeholder_favorability": {
                    "CEO": 0.6,
                    "CTO": 0.8,
                    "Investor": 0.5
                }
            },
            {
                "id": "end-state-4",
                "label": "Distressed sale",
                "description": "Funding falls through after the offer is declined. A cash shortfall forces a sale below USD 50 million within two years. Founders and staff lose value and engineers leave.",
                "probability": 0.20,
                "desirability": 0.1,
                "time_to_reach": "18 to 24 months",
                "key_indicators": [
                    "Funding fails",
                    "Valuation below USD 50 million",
                    "Founders depart",
                    "More than 60 percent of the core team leaves"
                ],
                "stakeholder_favorability": {
                    "CEO": 0.1,
                    "CTO": 0.2,
                    "Investor": 0.1
                }
            }
        ],
        "reasoning": "The outcomes cover accepting the acquisition and three possible results of declining it: an IPO, stable growth, or a distressed sale. These are illustrative estimates."
    }
}

EXAMPLE_END_STATES_BAD = {
    "comment": "Poor example showing common errors",
    "output": {
        "end_states": [
            {
                "label": "Success",  # ❌ Too vague
                "probability": 0.6
            },
            {
                "label": "Partial success",  # ❌ No explicit criteria
                "probability": 0.3
            },
            {
                "label": "Failure",  # ❌ Lacks detail
                "probability": 0.1
            }
        ]
    }
}

# ============================================================================
# Path examples
# ============================================================================

EXAMPLE_PATHS_GOOD = {
    "input": {
        "context": "The SaaS company has USD 5 million in ARR and declines the acquisition to grow independently.",
        "end_state": {
            "label": "Profitable midsize company",
            "description": "USD 20 million in ARR and an EBITDA margin above 20 percent",
            "time_to_reach": "24 to 36 months"
        },
        "stakeholders": [
            {"name": "CEO", "leverage": 9, "resistance": 5, "relationship": 8},
            {"name": "CTO", "leverage": 7, "resistance": 3, "relationship": 7}
        ]
    },
    "output": {
        "paths": [
            {
                "id": "path-1",
                "path_label": "Product-led growth",
                "strategy_type": "product-led",
                "steps": [
                    {
                        "id": "step-1-1",
                        "step_number": 1,
                        "label": "Introduce a free trial",
                        "description": "Provide a 14-day trial with a goal of tripling signup conversion.",
                        "probability": 0.8,
                        "estimated_duration": "2 to 3 months",
                        "is_key_decision": False,
                        "stakeholder_impacts": {
                            "CEO": 0.7,
                            "CTO": 0.6
                        }
                    },
                    {
                        "id": "step-1-2",
                        "step_number": 2,
                        "label": "Build a customer success team",
                        "description": "Hire eight people to bring churn below five percent.",
                        "probability": 0.7,
                        "estimated_duration": "4 to 6 months",
                        "is_key_decision": True,
                        "alternative_if_fail": "Outsource customer support",
                        "dependencies": ["step-1-1"],
                        "stakeholder_impacts": {
                            "CEO": 0.8,
                            "CTO": 0.5
                        }
                    },
                    {
                        "id": "step-1-3",
                        "step_number": 3,
                        "label": "Build a premium feature package",
                        "description": "Launch enterprise features to attract larger buyers and raise ARPU by 50 percent.",
                        "probability": 0.65,
                        "estimated_duration": "6 to 9 months",
                        "is_key_decision": False,
                        "dependencies": ["step-1-2"],
                        "stakeholder_impacts": {
                            "CEO": 0.9,
                            "CTO": 0.7
                        }
                    }
                ],
                "cumulative_probability": 0.364,
                "key_risks": ["Product delay", "Churn remains high", "Competitors copy features"],
                "key_advantages": ["Sustainable growth", "Limited reliance on new funding", "High retention"]
            },
            {
                "id": "path-2",
                "path_label": "Sales-led growth",
                "strategy_type": "sales-led",
                "steps": [
                    {
                        "id": "step-2-1",
                        "step_number": 1,
                        "label": "Build a 15-person sales team",
                        "description": "Hire experienced sales staff with a goal of signing at least 20 midsize customers.",
                        "probability": 0.6,
                        "estimated_duration": "3 to 4 months",
                        "is_key_decision": True,
                        "alternative_if_fail": "Use channel partners",
                        "stakeholder_impacts": {
                            "CEO": 0.9,
                            "CTO": 0.4
                        }
                    },
                    {
                        "id": "step-2-2",
                        "step_number": 2,
                        "label": "Develop enterprise customization",
                        "description": "Support private deployment and custom work for large customers.",
                        "probability": 0.5,
                        "estimated_duration": "6 to 8 months",
                        "is_key_decision": False,
                        "dependencies": ["step-2-1"],
                        "stakeholder_impacts": {
                            "CEO": 0.7,
                            "CTO": 0.3
                        }
                    }
                ],
                "cumulative_probability": 0.30,
                "key_risks": ["High sales cost", "Custom work makes standardization harder", "Reliance on top salespeople"],
                "key_advantages": ["Higher contract value", "Healthy cash flow", "Fast growth"]
            }
        ],
        "reasoning": "Product-led growth prioritizes retention. Sales-led expansion can grow faster with higher delivery risk. The weights illustrate how to compare paths and may overlap."
    }
}

# ============================================================================
# Few-Shot Prompt Builder
# ============================================================================

def build_few_shot_prompt(base_template: str, examples: list) -> str:
    """
    Prepend examples to a base template.

    Args:
        base_template: Base prompt template
        examples: List of examples

    Returns:
        Prompt with examples

    Example:
        prompt = build_few_shot_prompt(
            PROMPT_GENERATE_END_STATES,
            examples=[EXAMPLE_END_STATES_GOOD]
        )
    """
    few_shot_section = "# Examples of format and quality\n\n"

    for i, example in enumerate(examples, 1):
        few_shot_section += f"## Example {i}\n\n"

        # Input
        if "input" in example:
            inp = example["input"]
            few_shot_section += f"**Input situation**: {inp.get('context', 'N/A')}\n\n"

            if "stakeholders" in inp:
                few_shot_section += "**Stakeholders**:\n"
                for s in inp["stakeholders"]:
                    few_shot_section += f"- {s['name']}: leverage={s['leverage']}, resistance={s['resistance']}, relationship={s['relationship']}\n"
                few_shot_section += "\n"

        # Output
        if "output" in example:
            few_shot_section += f"**Output**:\n```json\n{json.dumps(example['output'], ensure_ascii=False, indent=2)}\n```\n\n"

        # Note
        if "comment" in example:
            few_shot_section += f"**Note**: {example['comment']}\n\n"

    few_shot_section += "---\n\n# Your task\n\n"

    return few_shot_section + base_template


def get_example_by_quality(quality: str = "good") -> dict:
    """
    Get an example by quality rating.

    Args:
        quality: "good"or"bad"

    Returns:
        Example dictionary
    """
    if quality == "good":
        return EXAMPLE_END_STATES_GOOD
    elif quality == "bad":
        return EXAMPLE_END_STATES_BAD
    else:
        raise ValueError(f"Unknown quality: {quality}")
