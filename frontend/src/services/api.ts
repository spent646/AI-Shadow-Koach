import { AnalysisRequest, AnalysisResult, ToolType } from '../types';

// API_BASE not needed with Vite proxy

export const api = {
  // Analysis endpoints
  async runAnalysis(tool: ToolType, request: AnalysisRequest): Promise<AnalysisResult> {
    const response = await fetch(`/analyze/${tool}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    });
    
    if (!response.ok) {
      throw new Error(`Analysis failed: ${response.statusText}`);
    }
    
    return response.json();
  },

  // Result management
  async getResults(tool: ToolType): Promise<AnalysisResult[]> {
    const response = await fetch(`/analyze/${tool}`);
    const data = await response.json();
    return data.results || [];
  },

  async deleteResult(tool: ToolType, resultId: string): Promise<void> {
    const response = await fetch(`/analyze/${tool}/${resultId}`, {
      method: 'DELETE',
    });
    
    if (!response.ok) {
      throw new Error(`Delete failed: ${response.statusText}`);
    }
  },

  async clearResults(tool: ToolType): Promise<void> {
    const response = await fetch(`/analyze/${tool}`, {
      method: 'DELETE',
    });
    
    if (!response.ok) {
      throw new Error(`Clear failed: ${response.statusText}`);
    }
  },

  // Audio control
  async startAudio(): Promise<any> {
    const response = await fetch('/audio/start', { method: 'POST' });
    return response.json();
  },

  async stopAudio(): Promise<any> {
    const response = await fetch('/audio/stop', { method: 'POST' });
    return response.json();
  },

  async getAudioStatus(): Promise<any> {
    const response = await fetch('/audio/status');
    return response.json();
  },
};
