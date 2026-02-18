import { useState } from 'react';
import { AnalysisResult, ToolType } from '../types';

export interface ParkedItem {
  id: string;
  toolType: ToolType;
  result: AnalysisResult;
  claimContent?: {
    claim: string;
    speaker: 'A' | 'B';
    verifiability: 'High' | 'Medium' | 'Low';
    verification_method: string;
    currently_supported: boolean;
  };
}

interface ParkingLotProps {
  items: ParkedItem[];
  onRemove: (id: string) => void;
  isCollapsed: boolean;
  onToggleCollapse: () => void;
  renderFunction: (toolType: ToolType, result: any) => React.ReactNode;
}

export function ParkingLot({ items, onRemove, isCollapsed, onToggleCollapse, renderFunction }: ParkingLotProps) {
  const [copied, setCopied] = useState<string | null>(null);

  const handleCopy = (item: ParkedItem) => {
    if (item.claimContent) {
      // Copy individual claim as formatted text
      const claimText = `Claim: ${item.claimContent.claim}
Speaker: ${item.claimContent.speaker === 'A' ? 'A (Mic)' : 'B (Loopback)'}
Verifiability: ${item.claimContent.verifiability}
Verification Method: ${item.claimContent.verification_method}
Status: ${item.claimContent.currently_supported ? 'Supported' : 'Unsupported'}`;
      navigator.clipboard.writeText(claimText);
    } else {
      // Copy full result as JSON
      navigator.clipboard.writeText(JSON.stringify(item.result.result, null, 2));
    }
    setCopied(item.id);
    setTimeout(() => setCopied(null), 2000);
  };

  const formatTime = (ts: number) => {
    const date = new Date(ts * 1000);
    return date.toLocaleTimeString();
  };

  const getToolTitle = (toolType: ToolType) => {
    const titles: Record<ToolType, string> = {
      socratic: 'Socratic Question',
      factcheck: 'Fact-Check',
      goodfaith: 'Good Faith',
      steelman: 'Steelman',
      fallacy: 'Fallacy',
      changemind: 'Change Mind',
    };
    return titles[toolType];
  };

  return (
    <div style={{
      border: '1px solid #444',
      borderRadius: '8px',
      padding: '16px',
      backgroundColor: '#111',
      marginBottom: '20px',
    }}>
      <div
        onClick={onToggleCollapse}
        style={{
          cursor: 'pointer',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          marginBottom: isCollapsed ? 0 : '16px',
        }}
      >
        <h3 style={{ margin: 0, color: '#fff' }}>
          📌 Parking Lot ({items.length})
        </h3>
        <span style={{ fontSize: '1.2rem', color: '#aaa' }}>
          {isCollapsed ? '▶' : '▼'}
        </span>
      </div>

      {!isCollapsed && (
        <div>
          {items.length === 0 ? (
            <div style={{ padding: '20px', textAlign: 'center', color: '#666' }}>
              No parked items. Use the "Park" button on any result to save it here.
            </div>
          ) : (
            items.map((item) => (
              <div
                key={item.id}
                style={{
                  border: '1px solid #333',
                  borderRadius: '8px',
                  padding: '16px',
                  marginBottom: '12px',
                  backgroundColor: '#1a1a1a',
                }}
              >
                <div style={{
                  display: 'flex',
                  justifyContent: 'space-between',
                  marginBottom: '8px',
                  fontSize: '0.85rem',
                  color: '#888',
                }}>
                  <span style={{ color: '#60a5fa', fontWeight: 'bold' }}>
                    {getToolTitle(item.toolType)}
                  </span>
                  <span>{formatTime(item.result.timestamp)}</span>
                </div>

                <div
                  style={{ marginBottom: '12px' }}
                >
                  {item.claimContent ? (
                    // Render individual claim
                    <div>
                      <p style={{ fontWeight: 'bold', marginBottom: '8px' }}>{item.claimContent.claim}</p>
                      <p style={{ fontSize: '0.85rem', color: '#aaa', marginBottom: '4px' }}>
                        Speaker: {item.claimContent.speaker === 'A' ? 'A (Mic)' : 'B (Loopback)'} | Verifiability: {item.claimContent.verifiability}
                      </p>
                      <p style={{ fontSize: '0.85rem', color: '#aaa', marginBottom: '4px' }}>
                        {item.claimContent.verification_method}
                      </p>
                      <p style={{ fontSize: '0.85rem', color: item.claimContent.currently_supported ? '#28a745' : '#dc3545' }}>
                        {item.claimContent.currently_supported ? 'Supported' : 'Unsupported'}
                      </p>
                    </div>
                  ) : (
                    // Render full result
                    renderFunction(item.toolType, item.result.result)
                  )}
                </div>

                <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
                  <button
                    onClick={() => handleCopy(item)}
                    style={{
                      padding: '4px 12px',
                      fontSize: '0.85rem',
                      cursor: 'pointer',
                      backgroundColor: copied === item.id ? '#28a745' : '#444',
                      color: 'white',
                      border: 'none',
                      borderRadius: '4px',
                    }}
                  >
                    {copied === item.id ? 'Copied!' : 'Copy'}
                  </button>
                  <button
                    onClick={() => onRemove(item.id)}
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
            ))
          )}
        </div>
      )}
    </div>
  );
}
