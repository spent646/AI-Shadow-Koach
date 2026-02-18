"""In-memory storage for analysis results."""

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal, Optional


TOOL_TYPES = Literal["socratic", "factcheck", "goodfaith", "steelman", "fallacy", "changemind"]


@dataclass
class AnalysisResult:
    """A single analysis result from a tool."""
    
    id: str
    tool: str
    timestamp: float
    lookback_minutes: float
    speaker_filter: Optional[Literal["A", "B"]]
    result: dict[str, Any]
    
    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "id": self.id,
            "tool": self.tool,
            "timestamp": self.timestamp,
            "lookback_minutes": self.lookback_minutes,
            "speaker_filter": self.speaker_filter,
            "result": self.result,
        }


class ResultsStore:
    """Thread-safe in-memory storage for analysis results.
    
    Each tool maintains its own list of results. Results are pinned
    until explicitly removed.
    """
    
    def __init__(self):
        """Initialize empty results store."""
        self.results: dict[str, list[AnalysisResult]] = {
            "socratic": [],
            "factcheck": [],
            "goodfaith": [],
            "steelman": [],
            "fallacy": [],
            "changemind": [],
        }
        self.lock = threading.Lock()
    
    def add_result(
        self,
        tool: str,
        lookback_minutes: float,
        speaker_filter: Optional[Literal["A", "B"]],
        result: dict[str, Any],
    ) -> str:
        """Add a new result to a tool's result list.
        
        Args:
            tool: Tool name (socratic, factcheck, etc.)
            lookback_minutes: Lookback window used
            speaker_filter: Speaker filter applied (A, B, or None)
            result: Analysis result dictionary
            
        Returns:
            ID of the created result
            
        Raises:
            ValueError: If tool name is invalid
        """
        if tool not in self.results:
            raise ValueError(f"Invalid tool: {tool}")
        
        result_id = str(uuid.uuid4())
        analysis_result = AnalysisResult(
            id=result_id,
            tool=tool,
            timestamp=time.time(),
            lookback_minutes=lookback_minutes,
            speaker_filter=speaker_filter,
            result=result,
        )
        
        with self.lock:
            # Insert at beginning (newest first)
            self.results[tool].insert(0, analysis_result)
        
        return result_id
    
    def get_results(self, tool: str) -> list[dict[str, Any]]:
        """Get all results for a tool.
        
        Args:
            tool: Tool name
            
        Returns:
            List of results (newest first)
            
        Raises:
            ValueError: If tool name is invalid
        """
        if tool not in self.results:
            raise ValueError(f"Invalid tool: {tool}")
        
        with self.lock:
            return [r.to_dict() for r in self.results[tool]]
    
    def delete_result(self, tool: str, result_id: str) -> bool:
        """Delete a specific result.
        
        Args:
            tool: Tool name
            result_id: ID of result to delete
            
        Returns:
            True if deleted, False if not found
            
        Raises:
            ValueError: If tool name is invalid
        """
        if tool not in self.results:
            raise ValueError(f"Invalid tool: {tool}")
        
        with self.lock:
            for i, result in enumerate(self.results[tool]):
                if result.id == result_id:
                    self.results[tool].pop(i)
                    return True
        
        return False
    
    def clear_tool(self, tool: str) -> int:
        """Clear all results for a tool.
        
        Args:
            tool: Tool name
            
        Returns:
            Number of results cleared
            
        Raises:
            ValueError: If tool name is invalid
        """
        if tool not in self.results:
            raise ValueError(f"Invalid tool: {tool}")
        
        with self.lock:
            count = len(self.results[tool])
            self.results[tool].clear()
        
        return count
    
    def get_all_results(self) -> dict[str, list[dict[str, Any]]]:
        """Get all results for all tools.
        
        Returns:
            Dictionary mapping tool names to result lists
        """
        with self.lock:
            return {
                tool: [r.to_dict() for r in results]
                for tool, results in self.results.items()
            }
