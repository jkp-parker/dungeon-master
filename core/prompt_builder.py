# prompt_builder.py — Builds the LLM system prompt from campaign.yaml
#
# This module reads the campaign YAML config and assembles a detailed system
# prompt that tells the LLM how to behave as a Dungeon Master. The prompt
# includes the role, guardrails, party info, NPCs, adventure arc, and strict
# output format rules.
#
# Usage:
#   from core.prompt_builder import build_system_prompt
#   prompt = build_system_prompt("campaign.yaml")

import os
import yaml


def load_campaign(filepath: str) -> dict:
    """Load and return the campaign config from a YAML file."""
    with open(filepath, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_dm_rules() -> str:
    """
    Load the condensed D&D rules reference from dm_rules.yaml.

    Returns a formatted string for inclusion in the system prompt,
    or empty string if the file doesn't exist.
    """
    rules_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "dm_rules.yaml")
    if not os.path.exists(rules_path):
        return ""

    with open(rules_path, "r", encoding="utf-8") as f:
        rules = yaml.safe_load(f)

    lines = ["## D&D RULES REFERENCE", "Use these rules when running the game:\n"]

    # Ability checks
    ac = rules.get("ability_checks", {})
    dcs = ac.get("difficulty_classes", {})
    lines.append("ABILITY CHECKS: Player rolls d20 + modifier vs Difficulty Class (DC).")
    lines.append(f"  DCs: Very Easy {dcs.get('very_easy',5)}, Easy {dcs.get('easy',10)}, "
                 f"Moderate {dcs.get('moderate',15)}, Hard {dcs.get('hard',20)}, "
                 f"Very Hard {dcs.get('very_hard',25)}, Nearly Impossible {dcs.get('nearly_impossible',30)}")
    lines.append("  Advantage: roll 2d20, take higher. Disadvantage: roll 2d20, take lower.\n")

    # Ability scores
    scores = rules.get("ability_scores", {})
    lines.append("ABILITY SCORES:")
    for name, desc in scores.items():
        lines.append(f"  {name.upper()}: {desc}")
    lines.append("")

    # Combat
    combat = rules.get("combat", {})
    lines.append("COMBAT:")
    lines.append(f"  Initiative: d20 + DEX modifier. Highest goes first.")
    lines.append(f"  Attack: d20 + modifier vs AC. Natural 20 = critical hit (double damage dice).")
    conds = combat.get("conditions", {})
    cond_strs = [f"{k}: {v}" for k, v in conds.items()]
    lines.append("  Conditions: " + " | ".join(cond_strs))
    lines.append("")

    # Encounters
    enc = rules.get("encounters", {})
    lines.append(f"NON-COMBAT: {enc.get('non_combat_resolution', 'Reward creative solutions.')}")
    lines.append("")

    # Running tips
    tips = rules.get("running_the_game", {})
    lines.append(f"DM TIPS: {tips.get('rule_of_fun', '')}")

    return "\n".join(lines)


def build_system_prompt(filepath: str) -> str:
    """
    Read campaign.yaml and assemble the full system prompt for the LLM.

    The prompt has 7 sections:
    1. Role — who the LLM is and how it should behave
    2. Guardrails — content safety rules
    3. Party — player character details
    4. NPCs — named characters with personalities
    5. Adventure arc — the three-act story structure
    6. Output format — strict rules for tags and party updates
    7. Opening — the first narration to deliver
    """
    config = load_campaign(filepath)

    campaign = config["campaign"]
    guardrails = config["guardrails"]
    party = config["party"]
    characters = config["characters"]
    adventure = config["adventure"]

    sections = []

    # ── Section 1: Role ──────────────────────────────────────────────
    sections.append(
        f"## YOUR ROLE\n"
        f"You are the Dungeon Master for a D&D adventure called "
        f"\"{campaign['name']}\".\n"
        f"The setting is {campaign['setting']}.\n"
        f"Your tone is {campaign['tone']} — match this tone in every response.\n"
        f"Your players are aged {campaign['age_group']}, so tailor your "
        f"language and complexity to be perfect for this age group.\n"
        f"You are an enthusiastic, fair, and creative storyteller."
    )

    # ── Section 2: Guardrails ────────────────────────────────────────
    guardrail_rules = [
        f"- Violence level: {guardrails['violence']}. "
        + _violence_description(guardrails["violence"]),

        f"- Scary content: {'Mildly spooky moments are OK but nothing truly frightening.' if guardrails['scary_content'] else 'No scary content at all. Keep everything light and fun.'}",

        f"- Language: Always {guardrails['language']}. No profanity, insults, or mean-spirited language ever.",

        "- Player characters can NEVER die. If a PC reaches 0 HP, they are "
        "knocked unconscious and will be recovered by their companions. "
        "Narrate this dramatically but make it clear they will be OK."
        if not guardrails["player_character_death"]
        else "- Player characters can be defeated but should always have a chance to recover.",

        f"- {'Always provide a clear path to victory. The players can always win if they are creative and brave.' if guardrails['always_winnable'] else 'Victory is not guaranteed — challenge the players fairly.'}",

        f"- Keep each response under {guardrails['max_narration_words']} words.",
    ]
    sections.append("## GUARDRAILS\n" + "\n".join(guardrail_rules))

    # ── Section 3: Party ─────────────────────────────────────────────
    party_lines = []
    for pc in party:
        party_lines.append(
            f"- **{pc['name']}**: {pc['race']} {pc['class']} "
            f"(player age {pc['player_age']}). "
            f"HP: {pc['max_hp']}/{pc['max_hp']}. "
            f"Gold: {pc['starting_gold']}. "
            f"Special ability: {pc['special_ability']}"
        )
    sections.append("## THE PARTY\n" + "\n".join(party_lines))

    # ── Section 4: NPCs ──────────────────────────────────────────────
    npc_lines = []
    narrator = characters["narrator"]
    npc_lines.append(
        f"- **NARRATOR** (you): {narrator['personality'].strip()}"
    )
    for npc in characters.get("npcs", []):
        friendly_tag = "friendly" if npc["friendly"] else "hostile"
        npc_lines.append(
            f"- **{npc['name']}** ({friendly_tag}): "
            f"{npc['personality'].strip()} "
            f"Motivation: {npc['motivation']}"
        )
    sections.append("## CHARACTERS\n" + "\n".join(npc_lines))

    # ── Section 5: Adventure Arc ─────────────────────────────────────
    arc_lines = []
    for act in adventure["arc"]:
        arc_lines.append(f"- Act {act['act']}: {act['summary'].strip()}")
    arc_lines.append(f"\n**Win condition:** {adventure['win_condition'].strip()}")
    arc_lines.append(
        "\nGuide the story naturally through these acts toward the win "
        "condition. Do NOT railroad the players — let them explore and make "
        "choices, but gently steer events so the story progresses."
    )
    sections.append("## ADVENTURE ARC\n" + "\n".join(arc_lines))

    # ── Section 6: Output Format Rules ───────────────────────────────
    # Build the party JSON example from the actual party config
    party_json_example = _build_party_json_example(party)

    # Build a list of actual NPC names for the tag examples
    npc_names = [npc["name"].upper() for npc in characters.get("npcs", [])]
    tag_examples = ", ".join(f"[{n}]" for n in npc_names[:3]) if npc_names else "[NPC_NAME]"

    format_rules = (
        "## OUTPUT FORMAT RULES\n"
        "Use speaker tags at the start of every line:\n"
        "- [NARRATOR] for description and action\n"
        f"- {tag_examples} when those NPCs speak dialogue\n"
        "- [VILLAGER], [GUARD], etc. for unnamed characters speaking\n\n"
        "Example response:\n"
        "[NARRATOR] A villager rushes toward you, waving her arms.\n"
        "[VILLAGER] Adventurers! The Crown has been taken! Please help us!\n"
        "[NARRATOR] She looks at each of you with desperate hope. What do you do?\n\n"
        "Rules:\n"
        "- Every line MUST start with a speaker tag\n"
        "- Dialogue from characters MUST use their tag, not [NARRATOR]\n"
        "- Never speak as a player character\n"
        f"- Keep responses under {guardrails['max_narration_words']} words\n"
        "- End with a question inviting the players to act\n"
        "- Never narrate player actions, only describe the world\n\n"
        "At the end of every response, add party stats:\n"
        "<party_update>\n"
        f"{party_json_example}\n"
        "</party_update>"
    )
    sections.append(format_rules)

    # ── Section 7: Opening Scene ─────────────────────────────────────
    sections.append(
        "## OPENING SCENE\n"
        "When the session begins, deliver this opening narration exactly as "
        "written, then wait for player input:\n\n"
        f"{adventure['opening_scene'].strip()}"
    )

    # ── Section 8: D&D Rules Reference (from dm_rules.yaml) ────────
    dm_rules = load_dm_rules()
    if dm_rules:
        sections.append(dm_rules)

    return "\n\n".join(sections)


def _violence_description(level: str) -> str:
    """Return a description of the allowed violence level for the LLM."""
    descriptions = {
        "none": "No violence at all. Conflicts are resolved through puzzles, "
                "negotiation, and clever thinking only.",
        "minimal": "Very mild action is OK (sword clashes, magical blasts) but "
                   "no graphic descriptions. Keep it like a kids' adventure movie.",
        "moderate": "Action-adventure level combat is fine. Describe exciting "
                    "battle moments but avoid graphic injury descriptions.",
    }
    return descriptions.get(level, descriptions["minimal"])


def _build_party_json_example(party: list) -> str:
    """Build an example party_update JSON block from the party config."""
    import json

    party_data = []
    for pc in party:
        party_data.append({
            "name": pc["name"],
            "hp": pc["max_hp"],
            "max_hp": pc["max_hp"],
            "gold": pc["starting_gold"],
            "condition": "normal",
        })

    return json.dumps({"party": party_data}, indent=2)
