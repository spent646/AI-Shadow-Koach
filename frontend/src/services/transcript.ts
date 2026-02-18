import { TranscriptEvent } from '../types';

export class TranscriptStream {
  private eventSource: EventSource | null = null;
  private onEvent: (event: TranscriptEvent) => void;

  constructor(onEvent: (event: TranscriptEvent) => void) {
    this.onEvent = onEvent;
  }

  connect() {
    if (this.eventSource) {
      return;
    }

    this.eventSource = new EventSource('/transcript/stream');

    this.eventSource.onmessage = (e) => {
      try {
        const data = JSON.parse(e.data);
        this.onEvent(data);
      } catch (err) {
        console.error('Failed to parse transcript event:', err);
      }
    };

    this.eventSource.onerror = (err) => {
      console.error('Transcript stream error:', err);
      // Auto-reconnect on error
      this.disconnect();
      setTimeout(() => this.connect(), 5000);
    };
  }

  disconnect() {
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
    }
  }
}
