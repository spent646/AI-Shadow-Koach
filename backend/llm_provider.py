"""LLM Provider abstraction for 4 Signals analysis."""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple
import json
import time
import re
import random


class LLMProvider(ABC):
    """Abstract interface for LLM providers."""
    
    @abstractmethod
    def analyze_transcript(self, final_lines: List[Dict], context: Optional[Dict] = None) -> Dict:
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
        self.timeout = 30.0
        self.max_retries = 1
        
        # Try to import Google Generative AI SDK
        try:
            import google.generativeai as genai
            self.genai = genai
            self.available = True
            
            if self.api_key:
                genai.configure(api_key=self.api_key)
            else:
                print("Warning: GEMINI_API_KEY not set. Gemini provider will not work.")
                self.available = False
        except ImportError:
            self.available = False
            print("Warning: google-generativeai not installed. Install with: pip install google-generativeai")
    
    def analyze_transcript(self, final_lines: List[Dict], context: Optional[Dict] = None) -> Dict:
        """Analyze transcript and return 4 signals.
        
        Args:
            final_lines: List of final transcript events
            context: Optional context
            
        Returns:
            4 signals analysis dict
        """
        if not self.available or not self.api_key:
            return self._create_error_response("Gemini provider not available or API key missing")
        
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
            except Exception as e:
                if attempt < self.max_retries:
                    print(f"[GEMINI] Attempt {attempt + 1} failed: {e}. Retrying...")
                    time.sleep(1.0)  # Brief pause before retry
                else:
                    print(f"[GEMINI] All attempts failed: {e}")
                    return self._create_error_response(f"Gemini API error: {str(e)}")
    
    def _call_gemini_api(self, prompt: str) -> Dict:
        """Make API call to Gemini.
        
        Args:
            prompt: Full prompt text
            
        Returns:
            Parsed JSON response
        """
        # Configure generation with JSON mode
        generation_config = {
            "temperature": 0.7,
            "top_p": 0.95,
            "top_k": 40,
            "max_output_tokens": 2048,
            "response_mime_type": "application/json"
        }
        
        # Create model instance
        model = self.genai.GenerativeModel(
            model_name=self.model,
            generation_config=generation_config
        )
        
        # Generate response
        response = model.generate_content(prompt)
        
        if not response or not response.text:
            raise ValueError("Empty response from Gemini")
        
        # Parse and validate JSON
        return self._parse_and_validate_json(response.text)
    
    def _parse_and_validate_json(self, response_text: str) -> Dict:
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
        text = re.sub(r'^```json\s*', '', text, flags=re.MULTILINE)
        text = re.sub(r'^```\s*$', '', text, flags=re.MULTILINE)
        
        # Strip leading/trailing whitespace
        text = text.strip()
        
        # Try to find JSON object
        start = text.find('{')
        end = text.rfind('}')
        if start != -1 and end != -1:
            text = text[start:end+1]
        
        return text
    
    def _format_transcript(self, final_lines: List[Dict]) -> str:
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
    
    def _create_error_response(self, error_message: str) -> Dict:
        """Create error response in valid format.
        
        Args:
            error_message: Error description
            
        Returns:
            Error response dict
        """
        return {
            "reasoning": {
                "severity": "low",
                "bullets": ["Analysis unavailable due to error"],
                "evidence": [],
                "socratic_question": "What went wrong with the analysis?"
            },
            "accountability": {
                "severity": "low",
                "bullets": ["No analysis available"],
                "evidence": [],
                "socratic_question": ""
            },
            "language": {
                "severity": "low",
                "bullets": ["No analysis available"],
                "evidence": [],
                "socratic_question": ""
            },
            "drift": {
                "severity": "low",
                "bullets": ["No analysis available"],
                "evidence": [],
                "socratic_question": ""
            },
            "best_next_question": f"Unable to analyze: {error_message}",
            "confidence": 0.0,
            "socratic_questions": [],
            "error": error_message
        }
    
    def _create_placeholder_response(self) -> Dict:
        """Create placeholder response when no transcript available.
        
        Returns:
            Placeholder response dict
        """
        return {
            "reasoning": {
                "severity": "low",
                "bullets": ["Waiting for conversation to begin..."],
                "evidence": [],
                "socratic_question": "What topic would you like to explore?"
            },
            "accountability": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": ""
            },
            "language": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": ""
            },
            "drift": {
                "severity": "low",
                "bullets": ["No conversation yet"],
                "evidence": [],
                "socratic_question": ""
            },
            "best_next_question": "Start speaking to begin the analysis.",
            "confidence": 0.0,
            "socratic_questions": []
        }
    
    def answer_question(self, question: str, transcript_context: List[Dict]) -> Tuple[str, str]:
        """Answer user's question using transcript context.
        
        Args:
            question: User's question about the conversation
            transcript_context: List of recent transcript events
            
        Returns:
            Tuple of (answer, context_summary)
        """
        if not self.available or not self.api_key:
            return ("Gemini provider not available. Please check API key configuration.", "No context")
        
        # Check if we have enough context
        if not transcript_context or len(transcript_context) == 0:
            return ("Not enough conversation context yet. Please wait for the conversation to develop.", "No transcript available")
        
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
            generation_config = {
                "temperature": 0.7,
                "top_p": 0.95,
                "top_k": 40,
                "max_output_tokens": 512
            }
            
            model = self.genai.GenerativeModel(
                model_name=self.model,
                generation_config=generation_config
            )
            
            response = model.generate_content(prompt)
            
            if not response or not response.text:
                return ("Unable to generate answer. Please try again.", "Error")
            
            answer = response.text.strip()
            
            # Generate context summary
            context_summary = f"{len(transcript_context)} events from recent conversation"
            
            return (answer, context_summary)
            
        except Exception as e:
            print(f"[GEMINI] Error in answer_question: {e}")
            return (f"Error generating answer: {str(e)}", "Error")
