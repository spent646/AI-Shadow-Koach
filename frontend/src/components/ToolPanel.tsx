import { useState } from 'react';
import { useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { api } from '../services/api';
import { AnalysisResult, ToolType } from '../types';
import { ResultCard } from './ResultCard';

interface ToolPanelProps {
  id: string;
  toolName: ToolType;
  title: string;
  results: AnalysisResult[];
  onResultsChange: () => void;
  renderResult: (result: any, fullResult?: AnalysisResult) => React.ReactNode;
  isCollapsed: boolean;
  onToggleCollapse: () => void;
  onParkItem: (result: AnalysisResult) => void;
}

export function ToolPanel({
  id,
  toolName,
  title,
  results,
  onResultsChange,
  renderResult,
  isCollapsed,
  onToggleCollapse,
  onParkItem,
}: ToolPanelProps) {
  const [lookback, setLookback] = useState(3);
  const [speakerFilter, setSpeakerFilter] = useState<'A' | 'B' | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [showDebug, setShowDebug] = useState(false);
  const [lastMeta, setLastMeta] = useState<any>(null);

  // Drag and drop setup
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
  };

  const handleRun = async () => {
    setIsLoading(true);
    setError(null);
    setLastMeta(null);

    try {
      console.log(`[${toolName.toUpperCase()}] Running analysis:`, {
        lookback_minutes: lookback,
        speaker_filter: speakerFilter,
      });

      const response = await api.runAnalysis(toolName, {
        lookback_minutes: lookback,
        speaker_filter: speakerFilter,
      });

      console.log(`[${toolName.toUpperCase()}] Response:`, response);

      // Check for error in response
      if (response.error) {
        setError(response.error);
        setLastMeta(response.meta || null);
      } else {
        // Store metadata for debug display
        setLastMeta(response.meta || null);
        onResultsChange();
      }
    } catch (err: any) {
      console.error(`[${toolName.toUpperCase()}] Error:`, err);
      setError(err.message || 'Analysis failed');
    } finally {
      setIsLoading(false);
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api.deleteResult(toolName, id);
      onResultsChange();
    } catch (err: any) {
      setError(err.message || 'Delete failed');
    }
  };

  const handleClear = async () => {
    if (!window.confirm('Clear all results for this tool?')) {
      return;
    }

    try {
      await api.clearResults(toolName);
      onResultsChange();
    } catch (err: any) {
      setError(err.message || 'Clear failed');
    }
  };

  return (
    <div
      ref={setNodeRef}
      style={{
        ...style,
        border: '1px solid #444',
        borderRadius: '8px',
        padding: '16px',
        backgroundColor: '#111',
      }}
    >
      {/* Header with drag handle and collapse button */}
      <div
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: isCollapsed ? 0 : '16px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flex: 1 }}>
          <div
            {...attributes}
            {...listeners}
            style={{
              cursor: 'grab',
              padding: '4px 8px',
              color: '#888',
              fontSize: '1.2rem',
              userSelect: 'none',
            }}
            title="Drag to reorder"
          >
            ⋮⋮
          </div>
          <h3
            onClick={onToggleCollapse}
            style={{
              margin: 0,
              color: '#fff',
              cursor: 'pointer',
              flex: 1,
            }}
          >
            {title}
          </h3>
        </div>
        <span
          onClick={onToggleCollapse}
          style={{
            fontSize: '1.2rem',
            color: '#aaa',
            cursor: 'pointer',
            padding: '4px 8px',
          }}
        >
          {isCollapsed ? '▶' : '▼'}
        </span>
      </div>

      {/* Body (collapsible) */}
      {!isCollapsed && (
        <>
          {/* Controls */}
          <div style={{
            display: 'flex',
            gap: '12px',
            marginBottom: '16px',
            flexWrap: 'wrap',
          }}>
            <div>
              <label style={{ fontSize: '0.85rem', color: '#aaa', marginRight: '8px' }}>
                Lookback:
              </label>
              <select
                value={lookback}
                onChange={(e) => setLookback(Number(e.target.value))}
                style={{
                  padding: '4px 8px',
                  backgroundColor: '#222',
                  color: 'white',
                  border: '1px solid #444',
                  borderRadius: '4px',
                }}
              >
                <option value={1}>1 minute</option>
                <option value={3}>3 minutes</option>
                <option value={5}>5 minutes</option>
                <option value={10}>10 minutes</option>
                <option value={15}>15 minutes</option>
                <option value={20}>20 minutes</option>
                <option value={30}>30 minutes</option>
              </select>
            </div>

            <div>
              <label style={{ fontSize: '0.85rem', color: '#aaa', marginRight: '8px' }}>
                Speaker:
              </label>
              <select
                value={speakerFilter || ''}
                onChange={(e) => setSpeakerFilter(e.target.value as 'A' | 'B' | null || null)}
                style={{
                  padding: '4px 8px',
                  backgroundColor: '#222',
                  color: 'white',
                  border: '1px solid #444',
                  borderRadius: '4px',
                }}
              >
                <option value="">All</option>
                <option value="A">Speaker A (Mic)</option>
                <option value="B">Speaker B (Loopback)</option>
              </select>
            </div>

            <button
              onClick={handleRun}
              disabled={isLoading}
              style={{
                padding: '6px 16px',
                backgroundColor: isLoading ? '#555' : '#007bff',
                color: 'white',
                border: 'none',
                borderRadius: '4px',
                cursor: isLoading ? 'not-allowed' : 'pointer',
                fontWeight: 'bold',
              }}
            >
              {isLoading ? 'Running...' : 'Run'}
            </button>

            {/* Debug toggle button */}
            <button
              onClick={() => setShowDebug(!showDebug)}
              style={{
                padding: '6px 12px',
                backgroundColor: '#333',
                color: '#aaa',
                border: '1px solid #555',
                borderRadius: '4px',
                cursor: 'pointer',
                fontSize: '0.8rem',
              }}
              title="Show debug info"
            >
              {showDebug ? '🔍 Hide Debug' : '🔍 Debug'}
            </button>

            {results.length > 0 && (
              <button
                onClick={handleClear}
                style={{
                  padding: '6px 16px',
                  backgroundColor: '#dc3545',
                  color: 'white',
                  border: 'none',
                  borderRadius: '4px',
                  cursor: 'pointer',
                }}
              >
                Clear All
              </button>
            )}
          </div>

          {/* Debug info display */}
          {showDebug && lastMeta && (
            <div style={{
              fontSize: '0.75rem',
              backgroundColor: '#1a1a1a',
              padding: '8px',
              borderRadius: '4px',
              marginBottom: '12px',
              fontFamily: 'monospace',
              color: '#888',
              border: '1px solid #333',
            }}>
              <div style={{ fontWeight: 'bold', marginBottom: '4px', color: '#aaa' }}>Last Run Debug Info:</div>
              <div>Buffer: {lastMeta.final_events_in_buffer || 0} final events</div>
              {lastMeta.earliest_ts && lastMeta.latest_ts && (
                <div>
                  Buffer duration: {((lastMeta.latest_ts - lastMeta.earliest_ts) / 60).toFixed(1)} minutes
                </div>
              )}
              <div>Requested lookback: {lastMeta.lookback_minutes_requested || 0} minutes</div>
              <div>Speaker filter: {lastMeta.speaker_filter || 'All'}</div>
              <div>Window events: {lastMeta.window_events || 0}</div>
              {lastMeta.full_tokens && (
                <div>Tokens: {lastMeta.full_tokens} {lastMeta.was_compressed ? `→ ${lastMeta.compressed_tokens} (compressed)` : '(uncompressed)'}</div>
              )}
            </div>
          )}

          {/* Speaker Legend */}
          <div style={{
            fontSize: '0.75rem',
            color: '#666',
            marginBottom: '12px',
            fontStyle: 'italic',
          }}>
            Legend: A = Mic (you) | B = Loopback (system audio)
          </div>

          {error && (
            <div style={{
              padding: '12px',
              backgroundColor: '#dc3545',
              color: 'white',
              borderRadius: '4px',
              marginBottom: '16px',
            }}>
              Error: {error}
            </div>
          )}

          {/* Results */}
          <div>
            {results.length === 0 ? (
              <div style={{ padding: '20px', textAlign: 'center', color: '#666' }}>
                No results yet. Click "Run" to analyze.
              </div>
            ) : (
              results.map((result) => {
                const renderedContent = renderResult(result.result, result);
                return (
                  <ResultCard
                    key={result.id}
                    result={result}
                    onDelete={handleDelete}
                    onPark={() => onParkItem(result)}
                  >
                    {renderedContent}
                  </ResultCard>
                );
              })
            )}
          </div>
        </>
      )}
    </div>
  );
}
