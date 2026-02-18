import { useState } from 'react';
import { AnalysisResult } from '../types';

interface ResultCardProps {
  result: AnalysisResult;
  onDelete: (id: string) => void;
  onPark?: () => void;
  children: React.ReactNode;
}

export function ResultCard({ result, onDelete, onPark, children }: ResultCardProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    navigator.clipboard.writeText(JSON.stringify(result.result, null, 2));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const formatTime = (ts: number) => {
    const date = new Date(ts * 1000);
    return date.toLocaleTimeString();
  };

  return (
    <div style={{
      border: '1px solid #333',
      borderRadius: '8px',
      padding: '16px',
      marginBottom: '12px',
      backgroundColor: '#1a1a1a',
    }}>
      <div style={{
        display: 'flex',
        justifyContent: 'space-between',
        marginBottom: '12px',
        fontSize: '0.85rem',
        color: '#888',
      }}>
        <span>{formatTime(result.timestamp)}</span>
        <span>Lookback: {result.lookback_minutes}m</span>
        {result.speaker_filter && <span>Speaker: {result.speaker_filter}</span>}
      </div>

      <div style={{ marginBottom: '12px' }}>
        {children}
      </div>

      <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
        {onPark && (
          <button
            onClick={onPark}
            style={{
              padding: '4px 12px',
              fontSize: '0.85rem',
              cursor: 'pointer',
              backgroundColor: '#6c757d',
              color: 'white',
              border: 'none',
              borderRadius: '4px',
            }}
            title="Park this item to Parking Lot"
          >
            📌 Park
          </button>
        )}
        <button
          onClick={handleCopy}
          style={{
            padding: '4px 12px',
            fontSize: '0.85rem',
            cursor: 'pointer',
            backgroundColor: copied ? '#28a745' : '#444',
            color: 'white',
            border: 'none',
            borderRadius: '4px',
          }}
        >
          {copied ? 'Copied!' : 'Copy'}
        </button>
        <button
          onClick={() => onDelete(result.id)}
          style={{
            padding: '4px 12px',
            fontSize: '0.85rem',
            cursor: 'pointer',
            backgroundColor: '#dc3545',
            color: 'white',
            border: 'none',
            borderRadius: '4px',
          }}
        >
          ✕
        </button>
      </div>
    </div>
  );
}
