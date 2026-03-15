const DEFAULT_LANG = "zh-TW";

type SpeechRecognitionAlternativeLike = {
  transcript: string;
};

type SpeechRecognitionResultLike = {
  isFinal: boolean;
  length: number;
  [index: number]: SpeechRecognitionAlternativeLike;
};

type SpeechRecognitionResultListLike = {
  length: number;
  [index: number]: SpeechRecognitionResultLike;
};

type SpeechRecognitionEventLike = Event & {
  resultIndex: number;
  results: SpeechRecognitionResultListLike;
};

type SpeechRecognitionErrorEventLike = Event & {
  error: string;
};

type SpeechRecognitionLike = {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onstart: ((event: Event) => void) | null;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: ((event: Event) => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
};

type SpeechRecognitionConstructor = new () => SpeechRecognitionLike;

declare global {
  interface Window {
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  }
}

export interface CreateSpeechRecognitionOptions {
  lang?: string;
  interimResults?: boolean;
  continuous?: boolean;
  onStart?: () => void;
  onInterimResult?: (text: string) => void;
  onFinalResult?: (text: string) => void;
  onEnd?: (finalTranscript: string) => void;
  onError?: (error: string) => void;
}

export interface SpeechRecognitionController {
  start: () => void;
  stop: () => void;
  abort: () => void;
}

export interface SpeakTextOptions {
  lang?: string;
  rate?: number;
  pitch?: number;
  volume?: number;
  voiceName?: string;
  onStart?: () => void;
  onEnd?: () => void;
  onError?: () => void;
}

function getSpeechRecognitionConstructor(): SpeechRecognitionConstructor | null {
  if (typeof window === "undefined") {
    return null;
  }

  const speechWindow = window as Window & {
    SpeechRecognition?: SpeechRecognitionConstructor;
    webkitSpeechRecognition?: SpeechRecognitionConstructor;
  };

  return speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition || null;
}

function findVoice(lang: string, voiceName?: string): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis.getVoices();
  if (!voices.length) {
    return null;
  }

  if (voiceName) {
    const exactByName = voices.find((voice) => voice.name === voiceName);
    if (exactByName) {
      return exactByName;
    }
  }

  const normalizedLang = lang.toLowerCase();
  return (
    voices.find((voice) => voice.lang.toLowerCase() === normalizedLang) ||
    voices.find((voice) => voice.lang.toLowerCase().startsWith("zh-tw")) ||
    voices.find((voice) => voice.lang.toLowerCase().startsWith("zh")) ||
    null
  );
}

export function isSpeechRecognitionSupported(): boolean {
  return getSpeechRecognitionConstructor() !== null;
}

export function isSpeechSynthesisSupported(): boolean {
  return typeof window !== "undefined" && "speechSynthesis" in window && "SpeechSynthesisUtterance" in window;
}

export function createSpeechRecognition(options: CreateSpeechRecognitionOptions = {}): SpeechRecognitionController | null {
  const Recognition = getSpeechRecognitionConstructor();
  if (!Recognition) {
    return null;
  }

  const recognition = new Recognition();
  recognition.lang = options.lang ?? DEFAULT_LANG;
  recognition.interimResults = options.interimResults ?? true;
  recognition.continuous = options.continuous ?? false;

  let finalTranscript = "";

  recognition.onstart = () => {
    options.onStart?.();
  };

  recognition.onresult = (event) => {
    let interimTranscript = "";

    for (let index = event.resultIndex; index < event.results.length; index += 1) {
      const chunk = event.results[index]?.[0]?.transcript ?? "";
      if (!chunk) {
        continue;
      }

      if (event.results[index].isFinal) {
        finalTranscript = `${finalTranscript} ${chunk}`.trim();
      } else {
        interimTranscript = `${interimTranscript} ${chunk}`.trim();
      }
    }

    if (interimTranscript) {
      options.onInterimResult?.(interimTranscript);
    }

    if (finalTranscript) {
      options.onFinalResult?.(finalTranscript);
    }
  };

  recognition.onerror = (event) => {
    options.onError?.(event.error || "unknown");
  };

  recognition.onend = () => {
    options.onEnd?.(finalTranscript.trim());
  };

  return {
    start: () => {
      finalTranscript = "";
      recognition.start();
    },
    stop: () => {
      recognition.stop();
    },
    abort: () => {
      recognition.abort();
    },
  };
}

export function speakText(text: string, options: SpeakTextOptions = {}): SpeechSynthesisUtterance | null {
  if (!isSpeechSynthesisSupported() || !text.trim()) {
    return null;
  }

  stopSpeaking();

  const utterance = new SpeechSynthesisUtterance(text.trim());
  utterance.lang = options.lang ?? DEFAULT_LANG;
  utterance.rate = options.rate ?? 0.9;
  utterance.pitch = options.pitch ?? 1.0;
  utterance.volume = options.volume ?? 1.0;

  const preferredVoice = findVoice(utterance.lang, options.voiceName);
  if (preferredVoice) {
    utterance.voice = preferredVoice;
  }

  if (options.onStart) {
    utterance.onstart = () => options.onStart?.();
  }

  if (options.onEnd) {
    utterance.onend = () => options.onEnd?.();
  }

  if (options.onError) {
    utterance.onerror = () => options.onError?.();
  }

  window.speechSynthesis.speak(utterance);
  return utterance;
}

export function stopSpeaking(): void {
  if (!isSpeechSynthesisSupported()) {
    return;
  }

  window.speechSynthesis.cancel();
}
