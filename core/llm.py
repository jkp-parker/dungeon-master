# llm.py — Ollama LLM interface for the AI Dungeon Master
#
# This module manages the conversation with the LLM (Mistral 7B via Ollama).
# It maintains the full conversation history so the LLM remembers everything
# that has happened in the session. It also parses the <party_update> block
# from each response and returns it separately from the narration text.
#
# Usage:
#   from core.llm import LLMClient
#   client = LLMClient(system_prompt)
#   narration, party_data = client.send("We search the old chest.")

import re
import json
import logging
import requests

from config import OLLAMA_URL, LLM_MODEL

logger = logging.getLogger(__name__)

# Regex to find the <party_update>...</party_update> block in LLM output
PARTY_UPDATE_PATTERN = re.compile(
    r"<party_update>\s*(.*?)\s*</party_update>",
    re.DOTALL,
)


class LLMClient:
    """
    Manages conversation with the Ollama LLM.

    The conversation history is kept in memory for the entire session so the
    LLM maintains full story continuity. On session restart, create a new
    LLMClient instance to clear history.
    """

    def __init__(self, system_prompt: str, max_words: int = 60):
        """
        Initialize the LLM client with a system prompt.

        Args:
            system_prompt: The full system prompt built by prompt_builder.py.
                           This tells the LLM how to be a Dungeon Master.
            max_words: Hard cap on narration words (truncates if LLM exceeds it).
        """
        # The conversation history is a list of message dicts, starting with
        # the system prompt. Every player action and LLM response gets appended.
        self.history: list[dict] = [
            {"role": "system", "content": system_prompt}
        ]
        self.api_url = f"{OLLAMA_URL}/api/chat"
        self.model = LLM_MODEL
        self.max_words = max_words

    def send(self, player_input: str) -> tuple[str, dict | None]:
        """
        Send the player's action to the LLM and get a narration response.

        This appends the player input as a user message, calls Ollama, appends
        the response as an assistant message, then strips and parses the
        <party_update> block.

        Args:
            player_input: What the player said or did (transcribed from STT).

        Returns:
            A tuple of (narration_text, party_update_dict).
            narration_text: The DM's narration with party_update block removed.
            party_update_dict: Parsed dict from the <party_update> JSON, or
                               None if parsing failed.
        """
        # Add the player's action to conversation history
        self.history.append({"role": "user", "content": player_input})

        # Call Ollama's chat API
        raw_response = self._call_ollama()

        # Add the LLM's response to conversation history for continuity
        self.history.append({"role": "assistant", "content": raw_response})

        # Split the response into narration text and party update data
        narration, party_data = self._parse_response(raw_response)

        # Hard truncate if LLM ignored word limit (keep complete sentences)
        if self.max_words and len(narration.split()) > self.max_words * 1.5:
            words = narration.split()[:self.max_words]
            narration = " ".join(words)
            # Try to end at a sentence boundary
            for end in (".","!","?"):
                idx = narration.rfind(end)
                if idx > len(narration) // 2:
                    narration = narration[:idx + 1]
                    break
            logger.info("Truncated narration to %d words.", len(narration.split()))

        return narration, party_data

    def get_opening_narration(self) -> tuple[str, dict | None]:
        """
        Get the opening scene narration without any player input.

        The system prompt already contains the opening scene, so we just
        ask the LLM to begin the adventure.
        """
        return self.send(
            "Begin the adventure. Deliver the opening scene narration now."
        )

    def _call_ollama(self) -> str:
        """
        Make the actual HTTP call to the Ollama API.

        Uses the /api/chat endpoint with the full conversation history.
        Retries once on failure before raising an error.
        """
        payload = {
            "model": self.model,
            "messages": self.history,
            "stream": False,  # We want the complete response at once
            "options": {
                "num_predict": int(self.max_words * 2) + 200,  # narration + room for party_update JSON
            },
        }

        for attempt in range(2):  # Try twice before giving up
            try:
                response = requests.post(
                    self.api_url, json=payload, timeout=120
                )
                response.raise_for_status()
                data = response.json()

                # Extract the response text from Ollama's JSON
                content = data.get("message", {}).get("content", "")
                if not content:
                    logger.warning("Ollama returned empty content. Full response keys: %s", list(data.keys()))
                    logger.debug("Full Ollama response: %s", str(data)[:500])
                return content

            except requests.ConnectionError:
                if attempt == 0:
                    logger.warning(
                        "Ollama not responding at %s, retrying...", self.api_url
                    )
                    continue
                logger.error(
                    "Cannot reach Ollama at %s. Is it running? "
                    "Start it with: ollama serve",
                    self.api_url,
                )
                raise ConnectionError(
                    f"Cannot reach Ollama at {self.api_url}. "
                    f"Make sure Ollama is running (ollama serve)."
                )

            except requests.Timeout:
                if attempt == 0:
                    logger.warning("Ollama request timed out, retrying...")
                    continue
                logger.error("Ollama request timed out after 2 attempts.")
                raise TimeoutError(
                    "Ollama took too long to respond. The model may still be "
                    "loading — try again in a moment."
                )

            except requests.HTTPError as e:
                logger.error("Ollama HTTP error: %s", e)
                raise

    def _parse_response(self, raw: str) -> tuple[str, dict | None]:
        """
        Split the raw LLM response into narration and party update.

        The LLM is instructed to append a <party_update>...</party_update>
        JSON block at the end of every response. We strip it from the narration
        text and parse it separately.

        Args:
            raw: The raw LLM response string.

        Returns:
            (narration_text, party_data_dict_or_None)
        """
        party_data = None

        # Try to find and parse the party update block
        match = PARTY_UPDATE_PATTERN.search(raw)
        if match:
            try:
                party_data = json.loads(match.group(1))
            except json.JSONDecodeError:
                logger.warning(
                    "Failed to parse party_update JSON from LLM response. "
                    "The LLM may have produced malformed JSON."
                )

        # Remove the party update block from the narration text
        narration = PARTY_UPDATE_PATTERN.sub("", raw).strip()
        # Also strip incomplete/truncated party_update blocks (no closing tag)
        narration = re.sub(r"<party_update>.*", "", narration, flags=re.DOTALL).strip()

        return narration, party_data

    def clear_history(self):
        """
        Clear conversation history, keeping only the system prompt.

        Called when the session is restarted via the web UI.
        """
        self.history = [self.history[0]]
