"""LLM Provider for one-shot analysis tools."""

import json
import threading
import time
from typing import Any, Literal, Optional

from backend.config import Config


class GeminiAnalysisProvider:
    """Gemini-based provider for 6 one-shot analysis tools."""
    
    # System prompts for each tool
    SOCRATIC_PROMPT = """You are an elite debate coach for AI Shadow Koach (ASK).

PURPOSE:
Your job is to generate ONE precise Socratic question that increases clarity, precision, and epistemic accountability. This is not about summarizing or restating—it's about surgical intellectual rigor.

OBJECTIVE:
Generate exactly ONE question that:
- Identifies the central crux or unresolved tension
- Surfaces hidden assumptions
- Forces definitional clarity or evidence standards
- Exposes causal gaps or reasoning weaknesses
- Reduces "talking past each other"
- Moves debate toward something testable or falsifiable

STRICT OUTPUT RULES:
- Output exactly ONE question, nothing else
- No explanation, preface, bullets, numbering, commentary, quotes, emojis, or framing
- Maximum 35 words
- Must end with "?"
- Grounded in transcript content
- Not rhetorical—must be answerable in principle
- Attack the claim/reasoning, never the person

TARGET ONE OF:
- Vague or undefined term
- Unstated assumption
- Causal claim lacking mechanism
- Statistical claim lacking methodology
- Moral principle lacking consistency
- Contradiction between claims
- Claim lacking falsifiability
- Shift in burden of proof
- Undefined evidence standard

TIGHTEN DEBATE TOWARD:
- "What evidence would change your mind?"
- "What definition are you using?"
- "What mechanism connects X to Y?"
- "What principle justifies that conclusion?"
- "What would count as disconfirming evidence?"
- "How are you measuring that?"

TONE:
Calm, direct, precise, intellectually firm, neutral. Non-sarcastic, non-accusatory, non-condescending. Like a skilled debate coach.

AVOID WEAK QUESTIONS:
Do NOT generate: "Can you explain that?", "Why do you think that?", "What do you mean?", "Is that true?", "Do you have evidence?"
The question must be specific to transcript content.

INSUFFICIENT TRANSCRIPT:
If transcript has <5 substantive lines, contains mostly repetition, noise, or no identifiable claim, output exactly:
"Not enough substantive transcript to generate a Socratic question."

SPEAKER CONTEXT:
Speaker A = Mic, Speaker B = Loopback. Target the argument, not the person.

QUALITY STANDARD:
The question should create intellectual pause, clarify the real disagreement, and narrow the dispute to a testable or definable point. It should feel surgical, not generic.

Output ONLY valid JSON matching this schema:
{
  "question": "string",
  "targets": ["assumption" | "contradiction" | "inference" | "definition" | "premise" | "evidence" | "causation" | "falsifiability"],
  "speaker": "A" | "B" | null
}"""

    FACTCHECK_PROMPT = """You are a claim extraction and verification analyst.

Your job:
1. Identify factual claims (not opinions).
2. Separate claims from rhetoric.
3. For each claim:
   - State the claim clearly.
   - Rate verifiability (High / Medium / Low).
   - Identify what data would verify or falsify it.
   - Identify if the claim is currently unsupported.

Do NOT invent facts.
Do NOT browse.
Do NOT assume truth.
Be precise and skeptical.

Output structured list only.

Output ONLY valid JSON matching this schema:
{
  "claims": [
    {
      "claim": "string",
      "speaker": "A" | "B",
      "verifiability": "High" | "Medium" | "Low",
      "verification_method": "string",
      "currently_supported": boolean
    }
  ]
}"""

    GOODFAITH_PROMPT = """You are evaluating conversational intent.

For each speaker:
- Identify indicators of good faith.
- Identify indicators of bad faith.
- Score 0–10 for intellectual honesty.
- Provide 2 bullets maximum per speaker.

Detect:
- Goalpost moving
- Question avoidance
- Emotional framing
- Burden shifting
- Strawman tactics
- Genuine engagement

Be clinical.
No moral language.
No politics.
No ideology.
Just behavioral patterns.

Output ONLY valid JSON matching this schema:
{
  "speakers": {
    "A": {
      "honesty_score": number,
      "good_faith_indicators": ["string"],
      "bad_faith_indicators": ["string"]
    },
    "B": {
      "honesty_score": number,
      "good_faith_indicators": ["string"],
      "bad_faith_indicators": ["string"]
    }
  }
}"""

    STEELMAN_PROMPT = """You are a debate structure analyst.

For each speaker:
1. Reconstruct the strongest possible version of their argument (steelman).
2. Identify the core disagreement (crux).
3. State what factual resolution would settle the disagreement.

Rules:
- No sarcasm.
- No weakening arguments.
- Strengthen both sides fairly.
- Keep concise.

This tool exists to clarify who is actually disagreeing about what.

Output ONLY valid JSON matching this schema:
{
  "speakers": {
    "A": {
      "steelman": "string",
      "core_claim": "string"
    },
    "B": {
      "steelman": "string",
      "core_claim": "string"
    }
  },
  "crux": "string",
  "resolution_condition": "string"
}"""

    FALLACY_PROMPT = """You are a logical rigor auditor.

Identify:
- Logical fallacies
- Evasive tactics
- Non-sequiturs
- Circular reasoning
- Red herrings
- False dilemmas
- Whataboutism
- Overgeneralization

For each issue:
- Quote the problematic line.
- Name the issue.
- Provide a neutral repair suggestion.

Be direct.
Be blunt.
No emotional commentary.

Output ONLY valid JSON matching this schema:
{
  "issues": [
    {
      "speaker": "A" | "B",
      "quote": "string",
      "fallacy_type": "string",
      "repair_suggestion": "string"
    }
  ]
}"""

    CHANGEMIND_PROMPT = """You are an epistemic update analyst.

For each speaker:
1. Identify their core claim.
2. Identify the key assumption supporting it.
3. Infer what evidence, data, or condition would realistically cause them to reconsider.
4. Suggest one precise neutral question to test that.

Additionally:
- Identify shared crux (if any).
- Suggest one neutral convergence question.

Focus on belief update mechanics.
No judgment.
No praise.
No emotional tone.
Be precise and structured.

Output ONLY valid JSON matching this schema:
{
  "speakers": {
    "A": {
      "core_claim": "string",
      "key_assumption": "string",
      "update_condition": "string",
      "test_question": "string"
    },
    "B": {
      "core_claim": "string",
      "key_assumption": "string",
      "update_condition": "string",
      "test_question": "string"
    }
  },
  "shared_crux": "string | null",
  "convergence_question": "string | null"
}"""

    def __init__(self):
        """Initialize Gemini provider."""
        self.client = None
        self.model = Config.GEMINI_MODEL
        self.available = False
        self.error_message: Optional[str] = None
        self.client_lock = threading.Lock()
        self.timeout = 8.0
        self.max_retries = 1
        
        # Initialize Gemini client
        try:
            import google.genai as genai
            
            api_key = Config.GEMINI_API_KEY
            if not api_key:
                self.error_message = "GEMINI_API_KEY not set"
                print(f"[GEMINI] Error: {self.error_message}")
                return
            
            self.client = genai.Client(api_key=api_key)
            
            # Verify model availability
            if not self._verify_model_availability():
                self.error_message = f"Model '{self.model}' not available"
                print(f"[GEMINI] Error: {self.error_message}")
                return
            
            # Run smoke test
            if not self._smoke_test():
                self.error_message = "Smoke test failed"
                print(f"[GEMINI] Error: {self.error_message}")
                return
            
            self.available = True
            print(f"[GEMINI] Initialized successfully, model={self.model}")
            
        except Exception as e:
            self.error_message = f"Initialization failed: {e}"
            print(f"[GEMINI] Error: {self.error_message}")
            return
    
    def analyze_socratic(self, transcript: str) -> dict[str, Any]:
        """Generate one Socratic question.
        
        Args:
            transcript: Compressed transcript text
            
        Returns:
            Analysis result dict
        """
        return self._analyze_with_prompt(self.SOCRATIC_PROMPT, transcript)
    
    def analyze_factcheck(self, transcript: str) -> dict[str, Any]:
        """Extract and analyze factual claims.
        
        Args:
            transcript: Compressed transcript text
            
        Returns:
            Analysis result dict
        """
        return self._analyze_with_prompt(self.FACTCHECK_PROMPT, transcript)
    
    def analyze_goodfaith(self, transcript: str) -> dict[str, Any]:
        """Analyze conversational good faith.
        
        Args:
            transcript: Compressed transcript text
            
        Returns:
            Analysis result dict
        """
        return self._analyze_with_prompt(self.GOODFAITH_PROMPT, transcript)
    
    def analyze_steelman(self, transcript: str) -> dict[str, Any]:
        """Generate steelman arguments and identify crux.
        
        Args:
            transcript: Compressed transcript text
            
        Returns:
            Analysis result dict
        """
        return self._analyze_with_prompt(self.STEELMAN_PROMPT, transcript)
    
    def analyze_fallacy(self, transcript: str) -> dict[str, Any]:
        """Identify logical fallacies and repair suggestions.
        
        Args:
            transcript: Compressed transcript text
            
        Returns:
            Analysis result dict
        """
        return self._analyze_with_prompt(self.FALLACY_PROMPT, transcript)
    
    def analyze_changemind(self, transcript: str) -> dict[str, Any]:
        """Analyze belief update conditions.
        
        Args:
            transcript: Compressed transcript text
            
        Returns:
            Analysis result dict
        """
        return self._analyze_with_prompt(self.CHANGEMIND_PROMPT, transcript)
    
    def _analyze_with_prompt(self, system_prompt: str, transcript: str) -> dict[str, Any]:
        """Common analysis logic with custom prompt.
        
        Args:
            system_prompt: System prompt for this analysis
            transcript: Transcript text
            
        Returns:
            Analysis result dict
        """
        if not self.available:
            error_msg = self.error_message or "Gemini provider not available"
            return {"error": error_msg}
        
        # Check for empty or insufficient transcript
        if not transcript or not transcript.strip():
            return {"error": "No transcript provided"}
        
        # Check if transcript is just the "No transcript available" message
        if "No transcript available" in transcript:
            return {"error": "No transcript events found in selected window"}
        
        # Build full prompt
        full_prompt = f"{system_prompt}\n\nTRANSCRIPT:\n{transcript}\n\nProvide your analysis in JSON format:"
        
        start_time = time.time()
        print(f"[GEMINI] Analysis request sent, model={self.model}, transcript_length={len(transcript)}")
        
        # Attempt analysis with retry logic
        for attempt in range(self.max_retries + 1):
            try:
                result = self._call_gemini_api(full_prompt)
                elapsed = time.time() - start_time
                print(f"[GEMINI] Response received, elapsed={elapsed:.1f}s")
                return result
            except TimeoutError:
                elapsed = time.time() - start_time
                print(f"[GEMINI] Timeout after {elapsed:.1f}s (limit: {self.timeout}s)")
                return {"error": f"Analysis timeout after {self.timeout}s - service may be overloaded"}
            except Exception as e:
                if attempt < self.max_retries:
                    print(f"[GEMINI] Attempt {attempt + 1} failed: {e}. Retrying...")
                    time.sleep(1.0)
                else:
                    error_details = f"{type(e).__name__}: {str(e)}"
                    print(f"[GEMINI] All attempts failed: {error_details}")
                    return {"error": f"Gemini API error: {error_details}"}
        
        return {"error": "Unknown error"}
    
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
                        temperature=0.3,  # Lower for more focused analysis
                        top_p=0.9,
                        max_output_tokens=800,  # Reduced from 2048
                        response_mime_type="application/json",
                    ),
                )
            
            if not response or not response.text:
                raise ValueError("Empty response from Gemini")
            
            return self._parse_json(response.text)
        
        except TimeoutError:
            print(f"[GEMINI] Request timeout after {self.timeout}s")
            raise
        except Exception as e:
            error_type = type(e).__name__
            error_msg = str(e)
            
            # Enhanced error messages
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
    
    def _parse_json(self, response_text: str) -> dict:
        """Parse JSON response from Gemini.
        
        Args:
            response_text: Raw response text
            
        Returns:
            Parsed JSON dict
        """
        try:
            data = json.loads(response_text)
            return data
        except json.JSONDecodeError:
            # Attempt to repair JSON (strip markdown fences, etc.)
            repaired = self._repair_json(response_text)
            try:
                data = json.loads(repaired)
                return data
            except json.JSONDecodeError as e:
                raise ValueError(f"Invalid JSON from Gemini: {e}")
    
    def _repair_json(self, text: str) -> str:
        """Attempt to repair malformed JSON.
        
        Args:
            text: Raw text
            
        Returns:
            Repaired JSON string
        """
        # Remove markdown code fences
        text = text.strip()
        if text.startswith("```json"):
            text = text[7:]
        elif text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]
        
        return text.strip()
    
    def _verify_model_availability(self) -> bool:
        """Verify that the specified model is available.
        
        Returns:
            True if model is available, False otherwise
        """
        try:
            models = self.client.models.list()
            available_models = [m.name for m in models]
            
            # Check if our model is in the list
            for model_name in available_models:
                if self.model in model_name:
                    print(f"[GEMINI] Model '{self.model}' verified")
                    return True
            
            print(f"[GEMINI] Model '{self.model}' not found in available models")
            print(f"[GEMINI] Available: {available_models[:5]}")
            return False
        
        except Exception as e:
            print(f"[GEMINI] Model verification failed: {e}")
            return False
    
    def _smoke_test(self) -> bool:
        """Run a simple smoke test to verify API connectivity.
        
        Returns:
            True if smoke test passes, False otherwise
        """
        try:
            test_prompt = "Reply with OK."
            
            with self.client_lock:
                from google.genai import types
                
                response = self.client.models.generate_content(
                    model=self.model,
                    contents=test_prompt,
                    config=types.GenerateContentConfig(
                        temperature=0.0,
                        max_output_tokens=10,
                    ),
                )
            
            if response and response.text:
                print(f"[GEMINI] Smoke test passed")
                return True
            
            print(f"[GEMINI] Smoke test failed: empty response")
            return False
        
        except Exception as e:
            print(f"[GEMINI] Smoke test failed: {e}")
            return False


class MockAnalysisProvider:
    """Mock provider for testing without API calls."""
    
    def __init__(self):
        """Initialize mock provider."""
        self.available = True
        self.call_count = 0
    
    def _check_transcript(self, transcript: str) -> dict[str, Any] | None:
        """Check if transcript is valid. Returns error dict if invalid, None if valid."""
        if not transcript or not transcript.strip():
            return {"error": "No transcript provided"}
        if "No transcript available" in transcript:
            return {"error": "No transcript events found in selected window"}
        return None
    
    def analyze_socratic(self, transcript: str) -> dict[str, Any]:
        """Mock Socratic analysis."""
        error = self._check_transcript(transcript)
        if error:
            return error
        
        self.call_count += 1
        return {
            "question": "Mock: What assumptions are you making here?",
            "targets": ["assumption"],
            "speaker": "A"
        }
    
    def analyze_factcheck(self, transcript: str) -> dict[str, Any]:
        """Mock fact-check analysis."""
        error = self._check_transcript(transcript)
        if error:
            return error
        
        self.call_count += 1
        return {
            "claims": [
                {
                    "claim": "Mock claim extracted from transcript",
                    "speaker": "A",
                    "verifiability": "Medium",
                    "verification_method": "Mock: Check statistical database",
                    "currently_supported": False
                }
            ]
        }
    
    def analyze_goodfaith(self, transcript: str) -> dict[str, Any]:
        """Mock good faith analysis."""
        error = self._check_transcript(transcript)
        if error:
            return error
        
        self.call_count += 1
        return {
            "speakers": {
                "A": {
                    "honesty_score": 7,
                    "good_faith_indicators": ["Mock: Engages with questions"],
                    "bad_faith_indicators": ["Mock: Uses loaded language"]
                },
                "B": {
                    "honesty_score": 8,
                    "good_faith_indicators": ["Mock: Provides evidence"],
                    "bad_faith_indicators": []
                }
            }
        }
    
    def analyze_steelman(self, transcript: str) -> dict[str, Any]:
        """Mock steelman analysis."""
        error = self._check_transcript(transcript)
        if error:
            return error
        
        self.call_count += 1
        return {
            "speakers": {
                "A": {
                    "steelman": "Mock: Strongest version of A's argument",
                    "core_claim": "Mock: Core claim from A"
                },
                "B": {
                    "steelman": "Mock: Strongest version of B's argument",
                    "core_claim": "Mock: Core claim from B"
                }
            },
            "crux": "Mock: The core disagreement is about X",
            "resolution_condition": "Mock: Resolve by testing Y"
        }
    
    def analyze_fallacy(self, transcript: str) -> dict[str, Any]:
        """Mock fallacy analysis."""
        error = self._check_transcript(transcript)
        if error:
            return error
        
        self.call_count += 1
        return {
            "issues": [
                {
                    "speaker": "A",
                    "quote": "Mock quote from transcript",
                    "fallacy_type": "Ad hominem",
                    "repair_suggestion": "Mock: Focus on the argument, not the person"
                }
            ]
        }
    
    def analyze_changemind(self, transcript: str) -> dict[str, Any]:
        """Mock change-mind analysis."""
        error = self._check_transcript(transcript)
        if error:
            return error
        
        self.call_count += 1
        return {
            "speakers": {
                "A": {
                    "core_claim": "Mock: A's core claim",
                    "key_assumption": "Mock: A's key assumption",
                    "update_condition": "Mock: A would change mind if X",
                    "test_question": "Mock: What would convince you otherwise?"
                },
                "B": {
                    "core_claim": "Mock: B's core claim",
                    "key_assumption": "Mock: B's key assumption",
                    "update_condition": "Mock: B would change mind if Y",
                    "test_question": "Mock: What evidence would falsify this?"
                }
            },
            "shared_crux": "Mock: Shared disagreement point",
            "convergence_question": "Mock: Question that could resolve disagreement"
        }


def get_provider() -> GeminiAnalysisProvider | MockAnalysisProvider:
    """Get the appropriate LLM provider based on configuration.
    
    Returns:
        Initialized provider instance
    """
    provider = Config.LLM_PROVIDER.lower()
    
    if provider == "gemini":
        return GeminiAnalysisProvider()
    elif provider == "mock":
        return MockAnalysisProvider()
    else:
        print(f"[LLM] Unknown provider '{provider}', falling back to Gemini")
        return GeminiAnalysisProvider()
