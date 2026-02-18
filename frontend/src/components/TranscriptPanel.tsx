import { useState } from 'react';
import { TranscriptEvent } from '../types';

interface TranscriptPanelProps {
  events: TranscriptEvent[];
}

export function TranscriptPanel({ events }: TranscriptPanelProps) {
  const [isCollapsed, setIsCollapsed] = useState(false);
  const [showDebug, setShowDebug] = useState(false);

  // Keep last 100 events for DISPLAY, but App.tsx keeps ALL events for analysis
  const recentEvents = events.slice(-100);

  // Calculate buffer stats
  const finalEvents = events.filter(e => e.is_final);
  const bufferDurationMinutes = events.length > 0
    ? (events[events.length - 1].ts - events[0].ts) / 60
    : 0;

  const formatTime = (ts: number) => {
    const date = new Date(ts * 1000);
    return date.toLocaleTimeString();
  };

  return (
    <details open={!isCollapsed} style={{ marginTop: '20px' }}>
      <summary
        onClick={(e) => {
          e.preventDefault();
          setIsCollapsed(!isCollapsed);
        }}
        style={{
          cursor: 'pointer',
          fontWeight: 'bold',
          fontSize: '1.1rem',
          marginBottom: '10px',
          padding: '10px',
          backgroundColor: '#222',
          borderRadius: '4px',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <span>
          Transcript ({recentEvents.length} shown, {finalEvents.length} total final events, 
          {bufferDurationMinutes > 0 ? ` ${bufferDurationMinutes.toFixed(1)}m duration` : ''})
        </span>
        <button
          onClick={(e) => {
            e.stopPropagation();
            setShowDebug(!showDebug);
          }}
          style={{
            padding: '4px 8px',
            backgroundColor: '#333',
            color: '#aaa',
            border: '1px solid #555',
            borderRadius: '4px',
            cursor: 'pointer',
            fontSize: '0.7rem',
          }}
        >
          {showDebug ? '🔍 Hide Stats' : '🔍 Stats'}
        </button>
      </summary>
      
      {showDebug && !isCollapsed && (
        <div style={{
          fontSize: '0.75rem',
          backgroundColor: '#1a1a1a',
          padding: '8px',
          borderRadius: '4px',
          marginBottom: '8px',
          fontFamily: 'monospace',
          color: '#888',
          border: '1px solid #333',
        }}>
          <div style={{ fontWeight: 'bold', marginBottom: '4px', color: '#aaa' }}>Buffer Stats:</div>
          <div>Total events in memory: {events.length}</div>
          <div>Final events: {finalEvents.length}</div>
          <div>Interim events: {events.length - finalEvents.length}</div>
          {events.length > 0 && (
            <>
              <div>Earliest timestamp: {formatTime(events[0].ts)}</div>
              <div>Latest timestamp: {formatTime(events[events.length - 1].ts)}</div>
              <div>Duration: {bufferDurationMinutes.toFixed(2)} minutes</div>
            </>
          )}
          <div style={{ marginTop: '4px', color: '#666', fontStyle: 'italic' }}>
            (Displaying last {recentEvents.length} events, full buffer used for analysis)
          </div>
        </div>
      )}

      <div style={{
        maxHeight: '400px',
        overflowY: 'auto',
        backgroundColor: '#0a0a0a',
        padding: '12px',
        borderRadius: '4px',
        fontSize: '0.9rem',
      }}>
        {recentEvents.map((event, idx) => (
          <div
            key={`${event.ts}-${idx}`}
            style={{
              marginBottom: '8px',
              opacity: event.is_final ? 1 : 0.6,
              fontStyle: event.is_final ? 'normal' : 'italic',
              color: event.stream === 'A' ? '#4ade80' : '#60a5fa',
            }}
          >
            <span style={{ color: '#888', fontSize: '0.85rem' }}>
              {formatTime(event.ts)}
            </span>
            {' '}
            <span style={{ fontWeight: 'bold' }}>
              [{event.stream === 'A' ? 'MIC' : 'LOOP'}]
            </span>
            {' '}
            {event.text}
          </div>
        ))}
      </div>
    </details>
  );
}
