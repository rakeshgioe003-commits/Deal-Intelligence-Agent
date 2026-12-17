// Pure Browser Web Speech API Controller (SpeechRecognition + SpeechSynthesis)
(function () {
  class VoiceCopilotController {
    constructor() {
      this.SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition || null;
      this.ttsSupported = 'speechSynthesis' in window;
      this.sttSupported = Boolean(this.SpeechRecognition);
      this.recognition = null;
      this.status = 'idle'; // idle | listening | processing | speaking
      this.language = 'en-US';
      this.interimTranscript = '';
      this.finalTranscript = '';
      this.error = '';
      this.onStateChange = null;
      this.onFinalTranscript = null;
    }

    setStatus(next) {
      this.status = next;
      if (this.onStateChange) this.onStateChange(this);
    }

    setLanguage(lang) {
      this.language = lang || 'en-US';
    }

    stopSpeaking() {
      if (this.ttsSupported) {
        window.speechSynthesis.cancel();
      }
      if (this.status === 'speaking') {
        this.setStatus('idle');
      }
    }

    stopListening() {
      if (this.recognition) {
        try {
          this.recognition.stop();
        } catch (_) {}
      }
      if (this.status === 'listening') {
        this.setStatus('idle');
      }
    }

    speak(text, langOverride) {
      if (!this.ttsSupported || !text || !text.trim()) return;
      window.speechSynthesis.cancel();

      const utter = new SpeechSynthesisUtterance(text);
      const targetLang = langOverride || this.language;
      utter.lang = targetLang;
      utter.rate = 1.0;
      utter.pitch = 1.0;

      const voices = window.speechSynthesis.getVoices() || [];
      const exact = voices.find((v) => v.lang.toLowerCase() === targetLang.toLowerCase());
      const prefix = voices.find((v) =>
        v.lang.toLowerCase().startsWith(targetLang.split('-')[0].toLowerCase())
      );
      if (exact) utter.voice = exact;
      else if (prefix) utter.voice = prefix;

      utter.onstart = () => this.setStatus('speaking');
      utter.onend = () => this.setStatus('idle');
      utter.onerror = () => this.setStatus('idle');

      window.speechSynthesis.speak(utter);
    }

    async startListening(onTranscriptCallback) {
      this.error = '';
      if (onTranscriptCallback) this.onFinalTranscript = onTranscriptCallback;

      if (!this.sttSupported) {
        this.error =
          'SpeechRecognition is not supported in this browser. Please use Google Chrome or Microsoft Edge, or use the text prompt below.';
        this.setStatus('idle');
        return;
      }

      this.stopSpeaking();

      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          stream.getTracks().forEach((t) => t.stop());
        } catch (err) {
          this.error =
            err && err.name === 'NotAllowedError'
              ? 'Microphone permission denied. Please allow microphone access in your browser.'
              : `Microphone access failed: ${(err && err.message) || 'Unknown error'}`;
          this.setStatus('idle');
          return;
        }
      }

      try {
        const rec = new this.SpeechRecognition();
        rec.lang = this.language;
        rec.interimResults = true;
        rec.continuous = false;
        rec.maxAlternatives = 1;

        let captured = '';

        rec.onstart = () => {
          this.interimTranscript = '';
          this.finalTranscript = '';
          this.setStatus('listening');
        };

        rec.onresult = (event) => {
          let interim = '';
          let finalStr = '';
          for (let i = event.resultIndex; i < event.results.length; i++) {
            const chunk = event.results[i][0].transcript;
            if (event.results[i].isFinal) finalStr += chunk;
            else interim += chunk;
          }
          this.interimTranscript = interim;
          if (finalStr) {
            captured = `${captured} ${finalStr}`.trim();
            this.finalTranscript = captured;
            this.interimTranscript = '';
          }
          if (this.onStateChange) this.onStateChange(this);
        };

        rec.onerror = (event) => {
          const code = event && event.error;
          if (code === 'not-allowed' || code === 'service-not-allowed') {
            this.error = 'Microphone permission denied. Enable mic access in browser settings.';
          } else if (code === 'no-speech') {
            this.error = 'No speech detected. Click the microphone and speak clearly.';
          } else if (code !== 'aborted') {
            this.error = `Speech recognition error: ${code || 'Unknown error'}`;
          }
          this.setStatus('idle');
        };

        rec.onend = () => {
          const finalTxt = captured.trim();
          if (finalTxt && this.onFinalTranscript) {
            this.setStatus('processing');
            this.onFinalTranscript(finalTxt);
          } else if (this.status === 'listening') {
            this.setStatus('idle');
          }
        };

        this.recognition = rec;
        rec.start();
      } catch (err) {
        this.error = (err && err.message) || 'Could not start speech recognition.';
        this.setStatus('idle');
      }
    }
  }

  window.VoiceCopilot = new VoiceCopilotController();
})();
