import { useState } from 'react';

interface ClaimCardProps {
  claim: {
    claim: string;
    speaker: 'A' | 'B';
    verifiability: 'High' | 'Medium' | 'Low';
    verification_method: string;
    currently_supported: boolean;
  };
  onDelete: () => void;
  onPark: () => void;
}

export function ClaimCard({ claim, onDelete, onPark }: ClaimCardProps) {
  const [copied, setCopied] = useState(false);
  const [parked, setParked] = useState(false);

  const handleCopy = () => {
    const claimText = `Claim: ${claim.claim}
Speaker: ${claim.speaker === 'A' ? 'A (Mic)' : 'B (Loopback)'}
Verifiability: ${claim.verifiability}
Verification Method: ${claim.verification_method}
Status: ${claim.currently_supported ? 'Supported' : 'Unsupported'}`;
    
    navigator.clipboard.writeText(claimText);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handlePark = () => {
    onPark();
    setParked(true);
    setTimeout(() => setParked(false), 2000);
  };

  return (
    <div
      style={{
        marginBottom: '12px',
        paddingBottom: '12px',
        borderBottom: '1px solid #333',
      }}
    >
      <p style={{ fontWeight: 'bold', marginBottom: '8px' }}>{claim.claim}</p>
      <p style={{ fontSize: '0.85rem', color: '#aaa', marginBottom: '4px' }}>
        Speaker: {claim.speaker === 'A' ? 'A (Mic)' : claim.speaker === 'B' ? 'B (Loopback)' : claim.speaker} | Verifiability: {claim.verifiability}
      </p>
      <p style={{ fontSize: '0.85rem', color: '#aaa', marginBottom: '4px' }}>
        {claim.verification_method}
      </p>
      <p
        style={{
          fontSize: '0.85rem',
          color: claim.currently_supported ? '#28a745' : '#dc3545',
          marginBottom: '8px',
        }}
      >
        {claim.currently_supported ? 'Supported' : 'Unsupported'}
      </p>
      
      <div style={{ display: 'flex', gap: '8px', justifyContent: 'flex-end' }}>
        <button
          onClick={handlePark}
          style={{
            padding: '4px 12px',
            fontSize: '0.85rem',
            cursor: 'pointer',
            backgroundColor: parked ? '#28a745' : '#6c757d',
            color: 'white',
            border: 'none',
            borderRadius: '4px',
          }}
          title="Park this claim to Parking Lot"
        >
          {parked ? '✓ Parked' : '📌 Park'}
        </button>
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
          onClick={onDelete}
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
