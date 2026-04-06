# save_manager.py — Save and load game state for the AI Dungeon Master
#
# Saves the conversation history, party state, and a summary of where
# the story is up to. On the start screen, saved games can be resumed.
#
# Save files are stored in saves/ as YAML files.

import os
import logging
from datetime import datetime

import yaml

from config import BASE_DIR

logger = logging.getLogger(__name__)

SAVES_DIR = os.path.join(BASE_DIR, "saves")


def ensure_saves_dir():
    """Create the saves directory if it doesn't exist."""
    os.makedirs(SAVES_DIR, exist_ok=True)


def save_game(conversation_history: list, party_state: dict | None, summary: str, campaign_name: str) -> str:
    """
    Save the current game state to a YAML file.

    Args:
        conversation_history: The full LLM conversation history (list of message dicts).
        party_state: The latest party_update dict from the LLM, or None.
        summary: A short description of where the story is (from the LLM or user).
        campaign_name: The campaign name for display.

    Returns:
        The filename of the saved game.
    """
    ensure_saves_dir()

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"save_{timestamp}.yaml"
    filepath = os.path.join(SAVES_DIR, filename)

    save_data = {
        "campaign_name": campaign_name,
        "timestamp": datetime.now().isoformat(),
        "summary": summary,
        "party_state": party_state,
        "conversation_history": conversation_history,
    }

    with open(filepath, "w", encoding="utf-8") as f:
        yaml.dump(save_data, f, default_flow_style=False, allow_unicode=True, sort_keys=False)

    logger.info("Game saved to %s", filename)
    return filename


def list_saves() -> list[dict]:
    """
    List all saved games, newest first.

    Returns a list of dicts with keys: filename, campaign_name, timestamp, summary
    """
    ensure_saves_dir()
    saves = []

    for filename in sorted(os.listdir(SAVES_DIR), reverse=True):
        if not filename.endswith(".yaml"):
            continue
        filepath = os.path.join(SAVES_DIR, filename)
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
            saves.append({
                "filename": filename,
                "campaign_name": data.get("campaign_name", "Unknown"),
                "timestamp": data.get("timestamp", ""),
                "summary": data.get("summary", "No description"),
            })
        except Exception as e:
            logger.warning("Failed to read save file %s: %s", filename, e)

    return saves


def load_save(filename: str) -> dict | None:
    """
    Load a saved game from file.

    Args:
        filename: The save file name (in the saves/ directory).

    Returns:
        The full save data dict, or None if loading failed.
    """
    filepath = os.path.join(SAVES_DIR, filename)
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
        logger.info("Loaded save: %s", filename)
        return data
    except Exception as e:
        logger.error("Failed to load save %s: %s", filename, e)
        return None


def delete_save(filename: str):
    """Delete a save file."""
    filepath = os.path.join(SAVES_DIR, filename)
    try:
        os.remove(filepath)
        logger.info("Deleted save: %s", filename)
    except Exception as e:
        logger.warning("Failed to delete save %s: %s", filename, e)
