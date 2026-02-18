"""Transcript compression utilities for token optimization."""

import time
from typing import Literal, Optional
import tiktoken
from backend.models import TranscriptEvent


def get_transcript_window(
    events: list[TranscriptEvent],
    lookback_minutes: float,
    speaker_filter: Optional[Literal["A", "B"]] = None,
) -> tuple[list[TranscriptEvent], dict]:
    """Extract transcript events within a time window.
    
    Args:
        events: All transcript events
        lookback_minutes: How many minutes to look back from most recent
        speaker_filter: Optional filter for speaker A or B
        
    Returns:
        Tuple of (filtered list of transcript events, metadata dict)
    """
    metadata = {
        "total_events_available": len(events),
        "lookback_minutes_requested": lookback_minutes,
        "speaker_filter": speaker_filter,
        "earliest_ts": None,
        "latest_ts": None,
        "window_start_ts": None,
        "window_end_ts": None,
        "window_events": 0,
        "final_events_in_buffer": 0,
    }
    
    if not events:
        print("[TRANSCRIPT_WINDOW] No events in buffer")
        return [], metadata
    
    # Count final events in buffer
    final_events = [e for e in events if e.is_final]
    metadata["final_events_in_buffer"] = len(final_events)
    
    # Get timestamp range of buffer
    metadata["earliest_ts"] = events[0].ts
    metadata["latest_ts"] = events[-1].ts
    buffer_duration_minutes = (events[-1].ts - events[0].ts) / 60.0
    
    print(f"[TRANSCRIPT_WINDOW] Buffer: {len(events)} total events, {len(final_events)} final events")
    print(f"[TRANSCRIPT_WINDOW] Buffer time range: {buffer_duration_minutes:.2f} minutes")
    
    # Get current timestamp from most recent event
    current_ts = events[-1].ts
    cutoff_ts = current_ts - (lookback_minutes * 60)
    metadata["window_start_ts"] = cutoff_ts
    metadata["window_end_ts"] = current_ts
    
    # Filter by time and speaker
    filtered = []
    for event in events:
        if event.ts >= cutoff_ts:
            if speaker_filter is None or event.stream == speaker_filter:
                # Only include final transcripts (not interim)
                if event.is_final:
                    filtered.append(event)
    
    metadata["window_events"] = len(filtered)
    
    # Log window extraction details
    actual_lookback = (current_ts - cutoff_ts) / 60.0 if filtered else 0
    print(f"[TRANSCRIPT_WINDOW] Requested lookback: {lookback_minutes}m, Actual: {actual_lookback:.2f}m")
    print(f"[TRANSCRIPT_WINDOW] Speaker filter: {speaker_filter or 'All'}")
    print(f"[TRANSCRIPT_WINDOW] Extracted {len(filtered)} events")
    
    # Log first and last lines of window
    if filtered:
        print(f"[TRANSCRIPT_WINDOW] First line: [{filtered[0].stream}] {filtered[0].text[:60]}...")
        print(f"[TRANSCRIPT_WINDOW] Last line: [{filtered[-1].stream}] {filtered[-1].text[:60]}...")
    else:
        print(f"[TRANSCRIPT_WINDOW] WARNING: Empty window! Buffer has events but none match criteria.")
        if buffer_duration_minutes < lookback_minutes:
            print(f"[TRANSCRIPT_WINDOW] NOTE: Requested {lookback_minutes}m but only {buffer_duration_minutes:.2f}m available")
    
    return filtered, metadata


def compress_transcript_window(
    events: list[TranscriptEvent],
    max_tokens: int = 1200
) -> tuple[str, dict]:
    """Compress transcript to fit within token limit.
    
    Strategy:
    1. Count tokens of full transcript
    2. If under limit, return as-is
    3. If over limit:
       - Keep last 5 exchanges (most recent context)
       - Keep first 2 exchanges (conversation start)
       - Omit middle with placeholder
       - Preserve speaker labels
    
    Args:
        events: Transcript events to compress
        max_tokens: Maximum tokens allowed (default 1200)
        
    Returns:
        Tuple of (compressed transcript string, compression metadata dict)
    """
    metadata = {
        "events_count": len(events),
        "full_tokens": 0,
        "compressed_tokens": 0,
        "was_compressed": False,
    }
    
    if not events:
        print("[COMPRESS] No events to compress")
        return "No transcript available.", metadata
    
    # Initialize tiktoken encoder (using gpt-4 tokenizer as proxy)
    encoding = tiktoken.encoding_for_model("gpt-4")
    
    # Format full transcript
    full_transcript = _format_transcript(events)
    full_tokens = len(encoding.encode(full_transcript))
    metadata["full_tokens"] = full_tokens
    
    print(f"[COMPRESS] Input: {len(events)} events, {full_tokens} tokens")
    
    # If under limit, return full transcript
    if full_tokens <= max_tokens:
        metadata["compressed_tokens"] = full_tokens
        print(f"[COMPRESS] No compression needed (under {max_tokens} token limit)")
        return full_transcript, metadata
    
    metadata["was_compressed"] = True
    
    # Compress by keeping first/last exchanges
    # Keep last 5 exchanges (10 events = 5 A + 5 B alternating, roughly)
    last_n = min(10, len(events))
    last_events = events[-last_n:]
    
    # Keep first 2 exchanges (4 events)
    first_n = min(4, len(events) - last_n)
    first_events = events[:first_n] if first_n > 0 else []
    
    # Calculate omitted count
    omitted_count = len(events) - len(first_events) - len(last_events)
    
    # Build compressed transcript
    if first_events:
        compressed = _format_transcript(first_events)
        compressed += f"\n\n[...{omitted_count} lines omitted for brevity...]\n\n"
        compressed += _format_transcript(last_events)
    else:
        # Very short transcript, just use last events
        compressed = _format_transcript(last_events)
    
    # Verify compressed version fits
    compressed_tokens = len(encoding.encode(compressed))
    
    # If still too long, truncate more aggressively
    if compressed_tokens > max_tokens:
        # Just use last 5 events
        compressed = _format_transcript(events[-5:])
        compressed = f"[Earlier transcript truncated]\n\n{compressed}"
        compressed_tokens = len(encoding.encode(compressed))
    
    metadata["compressed_tokens"] = compressed_tokens
    print(f"[COMPRESS] Compressed to {compressed_tokens} tokens (kept {len(first_events)} + {len(last_events)} events)")
    
    return compressed, metadata


def _format_transcript(events: list[TranscriptEvent]) -> str:
    """Format transcript events into readable text.
    
    Args:
        events: List of transcript events
        
    Returns:
        Formatted transcript string
    """
    lines = []
    for event in events:
        # Format: [Speaker A] text
        speaker_label = "Speaker A" if event.stream == "A" else "Speaker B"
        lines.append(f"[{speaker_label}] {event.text}")
    
    return "\n".join(lines)


def count_tokens(text: str) -> int:
    """Count tokens in text using tiktoken.
    
    Args:
        text: Text to count tokens for
        
    Returns:
        Number of tokens
    """
    encoding = tiktoken.encoding_for_model("gpt-4")
    return len(encoding.encode(text))
