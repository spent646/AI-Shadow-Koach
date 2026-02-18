export interface TranscriptEvent {
  ts: number;
  stream: 'A' | 'B';
  text: string;
  is_final: boolean;
}

export interface AnalysisRequest {
  lookback_minutes: number;
  speaker_filter?: 'A' | 'B' | null;
}

export interface AnalysisMeta {
  total_events_available?: number;
  lookback_minutes_requested?: number;
  speaker_filter?: string | null;
  earliest_ts?: number;
  latest_ts?: number;
  window_start_ts?: number;
  window_end_ts?: number;
  window_events?: number;
  final_events_in_buffer?: number;
  events_count?: number;
  full_tokens?: number;
  compressed_tokens?: number;
  was_compressed?: boolean;
}

export interface AnalysisResult {
  id: string;
  tool: string;
  timestamp: number;
  lookback_minutes: number;
  speaker_filter?: 'A' | 'B' | null;
  result: any;
  meta?: AnalysisMeta;
  error?: string;
}

export type ToolType = 'socratic' | 'factcheck' | 'goodfaith' | 'steelman' | 'fallacy' | 'changemind';

export interface SocraticResult {
  question: string;
  targets: string[];
  speaker: 'A' | 'B' | null;
}

export interface FactCheckResult {
  claims: Array<{
    claim: string;
    speaker: 'A' | 'B';
    verifiability: 'High' | 'Medium' | 'Low';
    verification_method: string;
    currently_supported: boolean;
  }>;
}

export interface GoodFaithResult {
  speakers: {
    A: {
      honesty_score: number;
      good_faith_indicators: string[];
      bad_faith_indicators: string[];
    };
    B: {
      honesty_score: number;
      good_faith_indicators: string[];
      bad_faith_indicators: string[];
    };
  };
}

export interface SteelmanResult {
  speakers: {
    A: {
      steelman: string;
      core_claim: string;
    };
    B: {
      steelman: string;
      core_claim: string;
    };
  };
  crux: string;
  resolution_condition: string;
}

export interface FallacyResult {
  issues: Array<{
    speaker: 'A' | 'B';
    quote: string;
    fallacy_type: string;
    repair_suggestion: string;
  }>;
}

export interface ChangeMindResult {
  speakers: {
    A: {
      core_claim: string;
      key_assumption: string;
      update_condition: string;
      test_question: string;
    };
    B: {
      core_claim: string;
      key_assumption: string;
      update_condition: string;
      test_question: string;
    };
  };
  shared_crux: string | null;
  convergence_question: string | null;
}
