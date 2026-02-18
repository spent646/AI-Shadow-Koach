import { useState, useEffect, useMemo } from 'react';
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  DragEndEvent,
} from '@dnd-kit/core';
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  rectSortingStrategy,
} from '@dnd-kit/sortable';
import { api } from './services/api';
import { TranscriptStream } from './services/transcript';
import { TranscriptEvent, AnalysisResult, ToolType } from './types';
import { ToolPanel } from './components/ToolPanel';
import { TranscriptPanel } from './components/TranscriptPanel';
import { ParkingLot, ParkedItem } from './components/ParkingLot';
import { ASKBadge } from './components/ASKBadge';
import { ClaimCard } from './components/ClaimCard';
import { useLocalStorage } from './hooks/useLocalStorage';
import './App.css';

function App() {
  const [transcriptEvents, setTranscriptEvents] = useState<TranscriptEvent[]>([]);
  const [audioRunning, setAudioRunning] = useState(false);
  const [results, setResults] = useState<Record<ToolType, AnalysisResult[]>>({
    socratic: [],
    factcheck: [],
    goodfaith: [],
    steelman: [],
    fallacy: [],
    changemind: [],
  });

  // Define tool configurations
  const toolConfigs = useMemo(() => [
    { id: 'socratic', name: 'socratic' as ToolType, title: 'Socratic Question' },
    { id: 'factcheck', name: 'factcheck' as ToolType, title: 'Fact-Check Extraction' },
    { id: 'goodfaith', name: 'goodfaith' as ToolType, title: 'Good Faith Analysis' },
    { id: 'steelman', name: 'steelman' as ToolType, title: 'Steelman + Crux' },
    { id: 'fallacy', name: 'fallacy' as ToolType, title: 'Fallacy & Repair' },
    { id: 'changemind', name: 'changemind' as ToolType, title: 'What Would Change Your Mind' },
  ], []);

  // LocalStorage state
  const [toolOrder, setToolOrder] = useLocalStorage<string[]>(
    'toolOrder',
    toolConfigs.map(t => t.id)
  );
  const [collapsedPanels, setCollapsedPanels] = useLocalStorage<Record<string, boolean>>(
    'collapsedPanels',
    {}
  );
  const [parkingLotItems, setParkingLotItems] = useLocalStorage<ParkedItem[]>(
    'parkingLotItems',
    []
  );
  const [parkingLotCollapsed, setParkingLotCollapsed] = useLocalStorage<boolean>(
    'parkingLotCollapsed',
    false
  );

  // Drag and drop sensors
  const sensors = useSensors(
    useSensor(PointerSensor),
    useSensor(KeyboardSensor, {
      coordinateGetter: sortableKeyboardCoordinates,
    })
  );

  // Ordered tools based on saved order
  const orderedTools = useMemo(() => {
    const orderMap = new Map(toolConfigs.map(t => [t.id, t]));
    return toolOrder
      .map(id => orderMap.get(id))
      .filter(Boolean) as typeof toolConfigs;
  }, [toolOrder, toolConfigs]);

  // Transcript stream
  useEffect(() => {
    const stream = new TranscriptStream((event) => {
      setTranscriptEvents((prev) => [...prev, event]);
    });

    stream.connect();

    return () => stream.disconnect();
  }, []);

  // Load results for a tool
  const loadResults = async (tool: ToolType) => {
    try {
      const data = await api.getResults(tool);
      setResults((prev) => ({ ...prev, [tool]: data }));
    } catch (err) {
      console.error(`Failed to load ${tool} results:`, err);
    }
  };

  // Start/stop audio
  const toggleAudio = async () => {
    try {
      if (audioRunning) {
        await api.stopAudio();
        setAudioRunning(false);
      } else {
        await api.startAudio();
        setAudioRunning(true);
      }
    } catch (err) {
      console.error('Audio toggle failed:', err);
    }
  };

  // Handle drag end
  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;

    if (over && active.id !== over.id) {
      const oldIndex = toolOrder.indexOf(active.id as string);
      const newIndex = toolOrder.indexOf(over.id as string);
      const newOrder = arrayMove(toolOrder, oldIndex, newIndex);
      setToolOrder(newOrder);
    }
  };

  // Toggle panel collapse
  const togglePanelCollapse = (toolId: string) => {
    setCollapsedPanels(prev => ({
      ...prev,
      [toolId]: !prev[toolId],
    }));
  };

  // Park an item
  const parkItem = (toolType: ToolType, result: AnalysisResult) => {
    const parkedItem: ParkedItem = {
      id: `${toolType}-${result.id}-${Date.now()}`,
      toolType,
      result,
    };
    setParkingLotItems(prev => [parkedItem, ...prev]);
  };

  // Park an individual claim from fact-check
  const parkClaim = (resultId: string, claim: any) => {
    // Find the original result to get metadata
    const originalResult = results.factcheck.find(r => r.id === resultId);
    if (!originalResult) return;

    const parkedItem: ParkedItem = {
      id: `factcheck-${resultId}-claim-${Date.now()}`,
      toolType: 'factcheck',
      result: originalResult,
      claimContent: claim,
    };
    setParkingLotItems(prev => [parkedItem, ...prev]);
  };

  // Delete an individual claim from a fact-check result
  const deleteClaim = (resultId: string, claimIndex: number) => {
    setResults(prev => {
      const factcheckResults = [...prev.factcheck];
      const resultIndex = factcheckResults.findIndex(r => r.id === resultId);
      
      if (resultIndex === -1) return prev;

      const result = { ...factcheckResults[resultIndex] };
      const updatedClaims = result.result.claims.filter((_: any, idx: number) => idx !== claimIndex);
      
      // If no claims left, remove the entire result
      if (updatedClaims.length === 0) {
        factcheckResults.splice(resultIndex, 1);
      } else {
        result.result = { ...result.result, claims: updatedClaims };
        factcheckResults[resultIndex] = result;
      }

      return { ...prev, factcheck: factcheckResults };
    });
  };

  // Remove from parking lot
  const removeFromParkingLot = (id: string) => {
    setParkingLotItems(prev => prev.filter(item => item.id !== id));
  };

  // Helper function to get render function for each tool
  const getRenderFunction = (toolName: ToolType) => {
    switch (toolName) {
      case 'socratic':
        return (result: any) => (
          <div>
            <p style={{ fontSize: '1.1rem', fontWeight: 'bold', marginBottom: '8px' }}>
              {result.question || 'No question generated'}
            </p>
            {result.targets && result.targets.length > 0 && (
              <p style={{ fontSize: '0.9rem', color: '#aaa' }}>
                Targets: {result.targets.join(', ')}
              </p>
            )}
            {result.speaker && (
              <p style={{ fontSize: '0.9rem', color: '#aaa' }}>
                Speaker: {result.speaker === 'A' ? 'A (Mic)' : result.speaker === 'B' ? 'B (Loopback)' : result.speaker}
              </p>
            )}
          </div>
        );

      case 'factcheck':
        return (result: any, fullResult?: AnalysisResult) => (
          <div>
            {result.claims && result.claims.length > 0 ? (
              result.claims.map((claim: any, idx: number) => (
                <ClaimCard
                  key={idx}
                  claim={claim}
                  onDelete={() => fullResult && deleteClaim(fullResult.id, idx)}
                  onPark={() => fullResult && parkClaim(fullResult.id, claim)}
                />
              ))
            ) : (
              <p>No claims found</p>
            )}
          </div>
        );

      case 'goodfaith':
        return (result: any) => (
          <div>
            {result.speakers && (
              <>
                {['A', 'B'].map((speaker) => {
                  const data = result.speakers[speaker];
                  if (!data) return null;
                  const speakerLabel = speaker === 'A' ? 'A (Mic)' : 'B (Loopback)';
                  return (
                    <div key={speaker} style={{ marginBottom: '16px' }}>
                      <h4 style={{ marginBottom: '8px' }}>Speaker {speakerLabel}</h4>
                      <p>Honesty Score: {data.honesty_score}/10</p>
                      {data.good_faith_indicators && data.good_faith_indicators.length > 0 && (
                        <div>
                          <p style={{ fontSize: '0.9rem', fontWeight: 'bold', color: '#28a745' }}>Good Faith:</p>
                          <ul style={{ margin: '4px 0', paddingLeft: '20px' }}>
                            {data.good_faith_indicators.map((ind: string, idx: number) => (
                              <li key={idx}>{ind}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                      {data.bad_faith_indicators && data.bad_faith_indicators.length > 0 && (
                        <div>
                          <p style={{ fontSize: '0.9rem', fontWeight: 'bold', color: '#dc3545' }}>Bad Faith:</p>
                          <ul style={{ margin: '4px 0', paddingLeft: '20px' }}>
                            {data.bad_faith_indicators.map((ind: string, idx: number) => (
                              <li key={idx}>{ind}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  );
                })}
              </>
            )}
          </div>
        );

      case 'steelman':
        return (result: any) => (
          <div>
            {result.speakers && (
              <>
                {['A', 'B'].map((speaker) => {
                  const data = result.speakers[speaker];
                  if (!data) return null;
                  const speakerLabel = speaker === 'A' ? 'A (Mic)' : 'B (Loopback)';
                  return (
                    <div key={speaker} style={{ marginBottom: '16px' }}>
                      <h4>Speaker {speakerLabel}</h4>
                      <p style={{ fontSize: '0.9rem' }}><strong>Steelman:</strong> {data.steelman}</p>
                      <p style={{ fontSize: '0.9rem' }}><strong>Core Claim:</strong> {data.core_claim}</p>
                    </div>
                  );
                })}
              </>
            )}
            {result.crux && (
              <p style={{ fontSize: '0.9rem', marginTop: '12px' }}>
                <strong>Crux:</strong> {result.crux}
              </p>
            )}
            {result.resolution_condition && (
              <p style={{ fontSize: '0.9rem' }}>
                <strong>Resolution:</strong> {result.resolution_condition}
              </p>
            )}
          </div>
        );

      case 'fallacy':
        return (result: any) => (
          <div>
            {result.issues && result.issues.length > 0 ? (
              result.issues.map((issue: any, idx: number) => {
                const speakerLabel = issue.speaker === 'A' ? 'A (Mic)' : issue.speaker === 'B' ? 'B (Loopback)' : issue.speaker;
                return (
                  <div key={idx} style={{ marginBottom: '12px', paddingBottom: '12px', borderBottom: '1px solid #333' }}>
                    <p style={{ fontWeight: 'bold', color: '#dc3545' }}>
                      {issue.fallacy_type} (Speaker {speakerLabel})
                    </p>
                    <p style={{ fontSize: '0.9rem', fontStyle: 'italic', color: '#aaa' }}>
                      "{issue.quote}"
                    </p>
                    <p style={{ fontSize: '0.9rem', marginTop: '8px' }}>
                      <strong>Repair:</strong> {issue.repair_suggestion}
                    </p>
                  </div>
                );
              })
            ) : (
              <p>No issues found</p>
            )}
          </div>
        );

      case 'changemind':
        return (result: any) => (
          <div>
            {result.speakers && (
              <>
                {['A', 'B'].map((speaker) => {
                  const data = result.speakers[speaker];
                  if (!data) return null;
                  const speakerLabel = speaker === 'A' ? 'A (Mic)' : 'B (Loopback)';
                  return (
                    <div key={speaker} style={{ marginBottom: '16px' }}>
                      <h4>Speaker {speakerLabel}</h4>
                      <p style={{ fontSize: '0.9rem' }}><strong>Core Claim:</strong> {data.core_claim}</p>
                      <p style={{ fontSize: '0.9rem' }}><strong>Key Assumption:</strong> {data.key_assumption}</p>
                      <p style={{ fontSize: '0.9rem' }}><strong>Update Condition:</strong> {data.update_condition}</p>
                      <p style={{ fontSize: '0.9rem' }}><strong>Test Question:</strong> {data.test_question}</p>
                    </div>
                  );
                })}
              </>
            )}
            {result.shared_crux && (
              <p style={{ fontSize: '0.9rem', marginTop: '12px' }}>
                <strong>Shared Crux:</strong> {result.shared_crux}
              </p>
            )}
            {result.convergence_question && (
              <p style={{ fontSize: '0.9rem' }}>
                <strong>Convergence Question:</strong> {result.convergence_question}
              </p>
            )}
          </div>
        );

      default:
        return () => <div>Unknown tool</div>;
    }
  };

  return (
    <div style={{ minHeight: '100vh', backgroundColor: '#0a0a0a', color: 'white', padding: '20px' }}>
      <header style={{
        display: 'flex',
        justifyContent: 'space-between',
        alignItems: 'center',
        marginBottom: '30px',
        paddingBottom: '20px',
        borderBottom: '1px solid #333',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <ASKBadge />
          <h1 style={{ margin: 0 }}>AI Shadow Koach</h1>
        </div>
        <button
          onClick={toggleAudio}
          style={{
            padding: '10px 20px',
            fontSize: '1rem',
            fontWeight: 'bold',
            backgroundColor: audioRunning ? '#dc3545' : '#28a745',
            color: 'white',
            border: 'none',
            borderRadius: '6px',
            cursor: 'pointer',
          }}
        >
          {audioRunning ? 'Stop Audio' : 'Start Audio'}
        </button>
      </header>

      {/* Parking Lot */}
      <ParkingLot
        items={parkingLotItems}
        onRemove={removeFromParkingLot}
        isCollapsed={parkingLotCollapsed}
        onToggleCollapse={() => setParkingLotCollapsed(!parkingLotCollapsed)}
        renderFunction={(toolType, result) => getRenderFunction(toolType)(result, undefined)}
      />

      {/* Tool Panels in 2-column grid with drag-and-drop */}
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={handleDragEnd}
      >
        <SortableContext items={toolOrder} strategy={rectSortingStrategy}>
          <div
            className="tools-grid"
            style={{
              display: 'grid',
              gap: '20px',
              marginBottom: '30px',
            }}
          >
            {orderedTools.map((tool) => (
              <ToolPanel
                key={tool.id}
                id={tool.id}
                toolName={tool.name}
                title={tool.title}
                results={results[tool.name]}
                onResultsChange={() => loadResults(tool.name)}
                renderResult={getRenderFunction(tool.name)}
                isCollapsed={collapsedPanels[tool.id] || false}
                onToggleCollapse={() => togglePanelCollapse(tool.id)}
                onParkItem={(result) => parkItem(tool.name, result)}
              />
            ))}
          </div>
        </SortableContext>
      </DndContext>

      {/* Transcript Panel */}
      <TranscriptPanel events={transcriptEvents} />
    </div>
  );
}

export default App;
