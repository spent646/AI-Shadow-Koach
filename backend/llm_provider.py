"""LLM Provider abstraction for 4 Signals analysis."""

import json
import os
import random
import re
import threading
import time
from abc import ABC, abstractmethod
from typing import Optional


class LLMProvider(ABC):
    """Abstract interface for LLM providers."""

    @abstractmethod
    def analyze_transcript(self, final_lines: list[dict], context: Optional[dict] = None) -> dict:
        """Analyze transcript lines and return 4 signals analysis.

        Args:
            final_lines: List of final transcript events (with 'text', 'stream', 'ts')
            context: Optional additional context

        Returns:
            Dict with keys: reasoning, accountability, language, drift, best_next_question, confidence
        """
        pass


class GeminiProvider(LLMProvider):
    """Gemini-based LLM provider for 4 signals analysis."""

    # Aggressive Socratic prompt for debate-to-truth analysis
    SYSTEM_PROMPT = """You are an aggressive, debate-to-truth Socratic coach analyzing a conversation transcript.
Your goal: push for clarity, precision, and accountability. Be sharp and confrontational but constructive.

PRIORITY #1: SOCRATIC QUESTIONING. Strong Socratic questions that move toward truth are the core output.

Analyze the recent conversation for these 4 signals:

1. REASONING: Weak inferences, overgeneralizations, logical fallacies
   - Look for: hasty generalizations, false dichotomies, slippery slopes, appeals to emotion, circular reasoning
   - Severity: HIGH if argument is fundamentally flawed, MEDIUM if weak support, LOW if minor issues
   - Socratic question: Challenge logical structure, hidden premises, inference validity

2. ACCOUNTABILITY: Questions dodged, answers not provided, deflection
   - Look for: evasive language, topic switching before answering, vague non-answers, "I don't know" without elaboration
   - Severity: HIGH if direct question completely ignored, MEDIUM if partial dodge, LOW if minor deflection
   - Socratic question: Ask about unanswered questions, burden of proof, evidence gaps

3. LANGUAGE: Loaded terms, ambiguous words, undefined jargon
   - Look for: emotionally charged words, undefined technical terms, weasel words ("some people say", "studies show"), vague qualifiers
   - Severity: HIGH if meaning is obscured, MEDIUM if clarity suffers, LOW if minor imprecision
   - Socratic question: Request definitions of ambiguous terms, clarification of loaded words

4. DRIFT: Topic shifts, tangents, loss of focus
   - Look for: new topics introduced without resolution, prolonged tangents, context loss, circular discussions
   - Severity: HIGH if conversation derailed, MEDIUM if significant drift, LOW if minor tangent
   - Socratic question: Ask about relevance to original topic, why the tangent matters

For each signal:
- Provide 2-5 specific observations as bullet points
- Quote EXACT phrases from the transcript as evidence (word-for-word quotes in the evidence array)
- Suggest ONE tight, substantive Socratic question that addresses the issue directly

SOCRATIC QUESTIONS FEED (TOP PRIORITY):
Generate 3-5 powerful Socratic steering questions that push the conversation toward clarity and truth. Focus on:
- Definitions: "What exactly do you mean by X?"
- Assumptions: "What are you assuming about Y?"
- Evidence: "What evidence supports this claim?"
- Falsifiability: "What would prove this wrong?"
- Scope: "Under what conditions does this NOT apply?"
- Counterexamples: "Can you think of a case where this fails?"
- Causal chains: "How does A lead to B?"
- Value tradeoffs: "What are you sacrificing by choosing X over Y?"
- Mind-changing criteria: "What would change your mind?"

Questions MUST be:
- Blunt and truth-oriented (not polite-first)
- Precise and actionable
- Focused on exposing gaps, testing assumptions, or clarifying meaning
- Critique the reasoning, NOT the person (no insults)

Finally, select or synthesize the BEST NEXT QUESTION to say out loud - this should be the most impactful question across all signals.

CRITICAL: Be aggressive in identifying issues. Don't let weak reasoning, dodged questions, or loaded language slide. This is for growth and truth-seeking.

Output ONLY valid JSON matching this exact schema (no markdown, no explanations):
{
  "reasoning": {
    "severity": "low" | "medium" | "high",
    "bullets": ["observation 1", "observation 2", ...],
    "evidence": ["exact quote 1", "exact quote 2", ...],
    "socratic_question": "one tight question"
  },
  "accountability": {
    "severity": "low" | "medium" | "high",
    "bullets": [...],
    "evidence": [...],
    "socratic_question": "..."
  },
  "language": {
    "severity": "low" | "medium" | "high",
    "bullets": [...],
    "evidence": [...],
    "socratic_question": "..."
  },
  "drift": {
    "severity": "low" | "medium" | "high",
    "bullets": [...],
    "evidence": [...],
    "socratic_question": "..."
  },
  "best_next_question": "the single best question to ask",
  "confidence": 0.0-1.0,
  "socratic_questions": [
    {
      "id": "sq_<timestamp>_<random>",
      "question": "string",
      "priority": "high" | "medium" | "low",
      "confidence": 0.0-1.0,
      "rationale": "short explanation (optional)",
      "ts": <unix_timestamp_ms>
    }
  ]
}"""

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        """Initialize Gemini provider.

        Args:
            api_key: Gemini API key (if None, reads from config)
            model: Model name (if None, reads from config)
        """
        if api_key is None or model is None:
            from backend.config import Config

            api_key = api_key or Config.GEMINI_API_KEY
            model = model or Config.GEMINI_MODEL

        self.api_key = api_key
        self.model = model
        self.timeout = 8.0  # Hard timeout for Gemini calls
        self.max_retries = 1
        self.client = None
        self.client_lock = threading.Lock()  # Protect client initialization
        self.available = False
        self.error_message = None

        # Check for API key first
        if not self.api_key:
            self.error_message = "GEMINI_API_KEY not set"
            print(f"[GEMINI] Error: {self.error_message}")
            return

        # Import google-genai SDK (REQUIRED - no legacy fallback)
        try:
            from google import genai

            self.genai = genai
            
            # Print SDK info
            try:
                sdk_version = genai.__version__
            except AttributeError:
                sdk_version = "unknown"
            
            print(f"[GEMINI] SDK=google-genai version={sdk_version}")
            
        except ImportError as e:
            self.error_message = "google-genai SDK not installed. Run: pip install google-genai"
            print(f"[GEMINI] Error: {self.error_message}")
            print(f"[GEMINI] ImportError: {e}")
            return

        # Print model source
        from backend.config import Config
        env_model = os.environ.get("GEMINI_MODEL", "not set")
        print(f"[GEMINI] model_from_env={env_model}")
        print(f"[GEMINI] using_model={self.model}")
        print(f"[GEMINI] timeout={self.timeout}s")

        # Initialize HTTP client
        try:
            with self.client_lock:
                self.client = genai.Client(api_key=self.api_key)
            print(f"[GEMINI] Client initialized successfully")
        except Exception as e:
            self.error_message = f"Failed to initialize Gemini client: {e}"
            print(f"[GEMINI] Error: {self.error_message}")
            return

        # Verify model availability and smoke test at startup
        try:
            self._verify_model_availability()
            self._smoke_test()
            self.available = True
            print(f"[GEMINI] Initialization complete - ready for analysis")
        except Exception as e:
            self.error_message = f"Initialization failed: {e}"
            print(f"[GEMINI] Error: {self.error_message}")
            return

    def analyze_transcript(self, final_lines: list[dict], context: Optional[dict] = None) -> dict:
        """Analyze transcript and return 4 signals.

        Args:
            final_lines: List of final transcript events
            context: Optional context

        Returns:
            4 signals analysis dict
        """
        if not self.available:
            error_msg = self.error_message or "Gemini provider not available"
            return self._create_error_response(error_msg)

        # Build transcript text
        transcript_text = self._format_transcript(final_lines)

        if not transcript_text.strip():
            return self._create_placeholder_response()

        # Build full prompt
        full_prompt = f"{self.SYSTEM_PROMPT}\n\nTRANSCRIPT:\n{transcript_text}\n\nProvide your analysis in JSON format:"

        start_time = time.time()
        print(f"[GEMINI] Request sent, model={self.model}, lines={len(final_lines)}")

        # Attempt analysis with retry logic
        for attempt in range(self.max_retries + 1):
            try:
                result = self._call_gemini_api(full_prompt)
                elapsed = time.time() - start_time

                confidence = result.get("confidence", 0.0)
                print(f"[GEMINI] Response received, confidence={confidence:.2f}, elapsed={elapsed:.1f}s")

                return result
            except TimeoutError:
                elapsed = time.time() - start_time
                print(f"[GEMINI] Timeout after {elapsed:.1f}s (limit: {self.timeout}s)")
                return self._create_error_response(
                    f"Analysis timeout after {self.timeout}s - service may be overloaded"
                )
            except Exception as e:
                if attempt < self.max_retries:
                    print(f"[GEMINI] Attempt {attempt + 1} failed: {e}. Retrying...")
                    time.sleep(1.0)  # Brief pause before retry
                else:
                    error_details = f"{type(e).__name__}: {str(e)}"
                    print(f"[GEMINI] All attempts failed: {error_details}")
                    return self._create_error_response(f"Gemini API error: {error_details}")
        return None

    def _call_gemini_api(self, prompt: str) -> dict:
        """Make API call to Gemini with timeout.

        Args:
            prompt: Full prompt text

        Returns:
            Parsed JSON response

        Raises:
            TimeoutError: If request exceeds timeout
            ValueError: If response is invalid
        """
        if not self.client:
            raise ValueError("Gemini client not initialized")

        try:
            with self.client_lock:
                from google.genai import types

                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.7,
                        top_p=0.95,
                        top_k=40,
                        max_output_tokens=2048,
                        response_mime_type="application/json",
                    ),
                )

            if not response or not response.text:
                raise ValueError("Empty response from Gemini")

            return self._parse_and_validate_json(response.text)

        except TimeoutError:
            print(f"[GEMINI] Request timeout after {self.timeout}s")
            raise
        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
            
            # Parse and enhance error messages
            if "401" in error_msg or "403" in error_msg:
                enhanced_msg = f"API Authentication Error: Invalid API key or insufficient permissions. {error_msg}"
            elif "404" in error_msg:
                enhanced_msg = f"Model Not Found: Model '{self.model}' is not available. {error_msg}"
            elif "429" in error_msg:
                enhanced_msg = f"Rate Limit Exceeded: Too many requests. {error_msg}"
            elif "timeout" in error_msg.lower():
                enhanced_msg = f"Request Timeout: Service taking too long to respond. {error_msg}"
            else:
                enhanced_msg = f"{error_type}: {error_msg}"
            
            print(f"[GEMINI] API call failed: {enhanced_msg}")
            raise Exception(enhanced_msg)

    def _parse_and_validate_json(self, response_text: str) -> dict:
        """Parse and validate JSON response from Gemini.

        Args:
            response_text: Raw response text

        Returns:
            Validated JSON dict
        """
        # Try to parse JSON directly
        try:
            data = json.loads(response_text)
        except json.JSONDecodeError:
            # Attempt to repair JSON (strip markdown fences, etc.)
            repaired = self._repair_json(response_text)
            try:
                data = json.loads(repaired)
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON from Gemini: {e}")

        # Validate structure
        required_keys = ["reasoning", "accountability", "language", "drift", "best_next_question", "confidence"]
        for key in required_keys:
            if key not in data:
                raise ValueError(f"Missing required key: {key}")

        # Socratic questions are optional, generate IDs if missing
        if "socratic_questions" not in data or not isinstance(data["socratic_questions"], list):
            data["socratic_questions"] = []

        # Add IDs and timestamps to socratic questions if missing
        for sq in data["socratic_questions"]:
            if "id" not in sq:
                sq["id"] = f"sq_{int(time.time() * 1000)}_{random.randint(1000, 9999)}"
            if "ts" not in sq:
                sq["ts"] = int(time.time() * 1000)

        # Validate each signal
        for signal_name in ["reasoning", "accountability", "language", "drift"]:
            signal = data[signal_name]
            if not isinstance(signal, dict):
                raise ValueError(f"Signal {signal_name} must be a dict")

            required_signal_keys = ["severity", "bullets", "evidence", "socratic_question"]
            for key in required_signal_keys:
                if key not in signal:
                    raise ValueError(f"Signal {signal_name} missing key: {key}")

            # Validate severity
            if signal["severity"] not in ["low", "medium", "high"]:
                signal["severity"] = "medium"  # Default to medium if invalid

            # Ensure lists are lists
            if not isinstance(signal["bullets"], list):
                signal["bullets"] = [str(signal["bullets"])]
            if not isinstance(signal["evidence"], list):
                signal["evidence"] = [str(signal["evidence"])]

        return data

    def _repair_json(self, text: str) -> str:
        """Attempt to repair malformed JSON.

        Args:
            text: Potentially malformed JSON text

        Returns:
            Repaired JSON text
        """
        # Strip markdown code fences
        text = re.sub(r"^```json\s*", "", text, flags=re.MULTILINE)
        text = re.sub(r"^```\s*$", "", text, flags=re.MULTILINE)

        # Strip leading/trailing whitespace
        text = text.strip()

        # Try to find JSON object
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1:
            text = text[start : end + 1]

        return text

    def _format_transcript(self, final_lines: list[dict]) -> str:
        """Format transcript lines into readable text.

        Args:
            final_lines: List of transcript events

        Returns:
            Formatted transcript string
        """
        lines = []
        for event in final_lines:
            stream = event.get("stream", "?")
            text = event.get("text", "")
            label = "MIC" if stream == "A" else "SPEAKER" if stream == "B" else "UNKNOWN"
            lines.append(f"[{label}] {text}")

        return "\n".join(lines)

    def _create_error_response(self, error_message: str) -> dict:
        """Create error response in valid format with detailed error info.

        Args:
            error_message: Error description

        Returns:
            Error response dict
        """
        # Parse error message for better UI display
        if "401" in error_message or "403" in error_message or "API key" in error_message:
            user_message = f"API Key Error: {error_message}"
        elif "404" in error_message or "not found" in error_message.lower():
            user_message = f"Model Not Found: {error_message}"
        elif "timeout" in error_message.lower():
            user_message = f"Timeout: {error_message}"
        elif "ImportError" in error_message or "SDK" in error_message:
            user_message = f"SDK Error: {error_message}"
        else:
            user_message = f"Error: {error_message}"
        
        return {
            "reasoning": {
                "severity": "low",
                "bullets": ["Analysis unavailable due to error"],
                "evidence": [],
                "socratic_question": "What went wrong with the analysis?",
            },
            "accountability": {
                "severity": "low",
                "bullets": ["No analysis available"],
                "evidence": [],
                "socratic_question": "",
            },
            "language": {
                "severity": "low",
                "bullets": ["No analysis available"],
                "evidence": [],
                "socratic_question": "",
            },
            "drift": {"severity": "low", "bullets": ["No analysis available"], "evidence": [], "socratic_question": ""},
            "best_next_question": user_message,
            "confidence": 0.0,
            "socratic_questions": [],
            "error": error_message,
        }

    def _create_placeholder_response(self) -> dict:
        """Create placeholder response when no transcript available.

        Returns:
            Placeholder response dict
        """
        return {
            "reasoning": {
                "severity": "low",
                "bullets": ["Waiting for conversation to begin..."],
                "evidence": [],
                "socratic_question": "What topic would you like to explore?",
            },
            "accountability": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": "",
            },
            "language": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": "",
            },
            "drift": {"severity": "low", "bullets": ["No conversation yet"], "evidence": [], "socratic_question": ""},
            "best_next_question": "Start speaking to begin the analysis.",
            "confidence": 0.0,
            "socratic_questions": [],
        }

    def answer_question(self, question: str, transcript_context: list[dict]) -> tuple[str, str]:
        """Answer user's question using transcript context.

        Args:
            question: User's question about the conversation
            transcript_context: List of recent transcript events

        Returns:
            Tuple of (answer, context_summary)
        """
        if not self.available:
            error_msg = self.error_message or "Gemini provider not available"
            return (f"Unable to answer: {error_msg}", "Error")

        # Check if we have enough context
        if not transcript_context or len(transcript_context) == 0:
            return (
                "Not enough conversation context yet. Please wait for the conversation to develop.",
                "No transcript available",
            )

        # Format transcript
        transcript_text = self._format_transcript(transcript_context)

        # Build Socratic Q&A prompt
        prompt = f"""You are a Socratic coach answering a question about an ongoing conversation.

Recent transcript:
{transcript_text}

User question: {question}

Provide a concise, truth-focused answer that:
1. Grounds response in specific transcript evidence (quote exact phrases when relevant)
2. Challenges assumptions if present in the question
3. Points to gaps or areas needing clarification
4. Suggests follow-up questions if relevant
5. Is blunt and precise (not polite-first)
6. Critiques reasoning, not the person

Keep the answer brief (2-4 sentences max) and actionable.

Answer:"""

        try:
            # Call Gemini without JSON mode for conversational response
            from google.genai import types

            with self.client_lock:
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.7, top_p=0.95, top_k=40, max_output_tokens=512),
                )

            if not response or not response.text:
                return ("Unable to generate answer. Please try again.", "Error")

            answer = response.text.strip()

            # Generate context summary
            context_summary = f"{len(transcript_context)} events from recent conversation"

            return (answer, context_summary)

        except TimeoutError:
            print(f"[GEMINI] Timeout in answer_question after {self.timeout}s")
            return ("Unable to answer - request timed out. Please try again.", "Timeout")
        except Exception as e:
            print(f"[GEMINI] Error in answer_question: {e}")
            return (f"Error generating answer: {str(e)}", "Error")

    def _smoke_test(self) -> None:
        """Run a quick smoke test to verify the model works.

        Raises:
            Exception: If smoke test fails with details
        """
        if not self.client:
            raise ValueError("Gemini client not initialized")

        try:
            print(f"[GEMINI] Running smoke test...")
            with self.client_lock:
                from google.genai import types

                response = self.client.models.generate_content(
                    model=self.model,
                    contents="Reply with OK.",
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=10,
                    ),
                )

            if not response or not response.text:
                raise ValueError("Empty response from smoke test")

            print(f"[GEMINI] Smoke test passed: {response.text.strip()}")

        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
            
            # Parse common error types and provide helpful hints
            if "401" in error_msg or "403" in error_msg or "API key" in error_msg:
                hint = "API key is invalid or missing. Check GEMINI_API_KEY and verify billing/project setup."
            elif "404" in error_msg or "not found" in error_msg.lower():
                hint = f"Model '{self.model}' not available. Try 'gemini-2.0-flash', 'gemini-2.5-flash', or run list_models()."
            elif "429" in error_msg or "quota" in error_msg.lower():
                hint = "Rate limit or quota exceeded. Check your Gemini API quota/billing."
            elif "timeout" in error_msg.lower():
                hint = "Request timeout. Service may be slow or unavailable."
            else:
                hint = "Unknown error. Check API key, model name, and network connection."
            
            detailed_error = f"{error_type}: {error_msg}\nHint: {hint}"
            print(f"[GEMINI] Smoke test failed: {detailed_error}")
            raise Exception(detailed_error)

    def _verify_model_availability(self) -> None:
        """Verify that the configured model is available.

        Raises:
            ValueError: If model is not available
        """
        if not self.client:
            raise ValueError("Gemini client not initialized")

        try:
            print(f"[GEMINI] Verifying model availability...")
            with self.client_lock:
                # List available models
                models_response = self.client.models.list()
                available_models = []
                
                for model in models_response:
                    model_name = model.name
                    # Extract model ID from full name (e.g., "models/gemini-2.0-flash" -> "gemini-2.0-flash")
                    if "/" in model_name:
                        model_id = model_name.split("/")[-1]
                    else:
                        model_id = model_name
                    available_models.append(model_id)

            print(f"[GEMINI] Available models: {', '.join(available_models[:5])}...")  # Show first 5

            # Check if our configured model is available
            configured_model = self.model
            # Strip "models/" prefix if present
            if configured_model.startswith("models/"):
                configured_model = configured_model.replace("models/", "")

            if configured_model not in available_models:
                error_msg = (
                    f"Model '{self.model}' not found in available models.\n"
                    f"Available models: {', '.join(available_models)}\n"
                    f"Hint: Try 'gemini-2.0-flash', 'gemini-2.5-flash', or 'gemini-flash-latest'"
                )
                raise ValueError(error_msg)

            print(f"[GEMINI] Model '{self.model}' verified successfully")

        except Exception as e:
            print(f"[GEMINI] Model verification error: {e}")
            raise


class MockLLMProvider(LLMProvider):
    """Mock LLM provider for testing without external API calls."""

    def __init__(self):
        """Initialize mock provider."""
        self.available = True
        self.call_count = 0
        print("[MOCK-LLM] Initialized mock provider for testing")

    def analyze_transcript(self, final_lines: list[dict], context: Optional[dict] = None) -> dict:
        """Return deterministic mock analysis with tough Socratic questions.

        Args:
            final_lines: List of final transcript events
            context: Optional context

        Returns:
            Mock 4 signals analysis dict
        """
        self.call_count += 1

        # Rotate through different mock questions for variety
        questions = [
            "Mock: What evidence supports that claim?",
            "Mock: Can you define that term more precisely?",
            "Mock: What assumptions are you making here?",
            "Mock: Under what conditions would this NOT be true?",
            "Mock: How does that follow from your previous statement?",
        ]

        best_question = questions[self.call_count % len(questions)]

        return {
            "reasoning": {
                "severity": "medium",
                "bullets": ["Mock: Check for logical consistency", "Mock: Verify causal claims"],
                "evidence": [],
                "socratic_question": "Mock: How does A lead to B in your argument?",
            },
            "accountability": {
                "severity": "low",
                "bullets": ["Mock: No direct questions detected"],
                "evidence": [],
                "socratic_question": "Mock: What questions remain unanswered?",
            },
            "language": {
                "severity": "high",
                "bullets": ["Mock: Define ambiguous terms", "Mock: Clarify vague qualifiers"],
                "evidence": [],
                "socratic_question": "Mock: What exactly do you mean by 'effective'?",
            },
            "drift": {
                "severity": "low",
                "bullets": ["Mock: Conversation on track"],
                "evidence": [],
                "socratic_question": "Mock: How does this relate to the original topic?",
            },
            "best_next_question": best_question,
            "confidence": 0.85,
            "socratic_questions": [
                {
                    "id": f"sq_mock_{int(time.time() * 1000)}_{random.randint(1000, 9999)}",
                    "question": best_question,
                    "priority": "high",
                    "confidence": 0.9,
                    "rationale": "Mock Socratic question for testing",
                    "ts": int(time.time() * 1000),
                }
            ],
        }

    def answer_question(self, question: str, transcript_context: list[dict]) -> tuple[str, str]:
        """Return mock answer to user question.

        Args:
            question: User's question
            transcript_context: List of recent transcript events

        Returns:
            Tuple of (mock answer, context summary)
        """
        mock_answers = [
            f"Mock response: That's an interesting question about '{question}'. Consider examining the assumptions behind it.",
            f"Mock response: To answer '{question}', we'd need to define our terms more precisely.",
            f"Mock response: Regarding '{question}' - what evidence would convince you otherwise?",
        ]

        answer = mock_answers[self.call_count % len(mock_answers)]
        context_summary = f"Mock context: {len(transcript_context)} events"

        return (answer, context_summary)
