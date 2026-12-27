# TWIGGY AI — Voice & JARVIS Frontend (`TWIGGY_VOICE_IMPLEMENTATION.md`)

## Unified Voice + Text Pipeline
Twiggy routes both spoken browser voice commands and typed text through the same authenticated `/api/v1/agent/chat/stream` SSE pipeline and NLU/Safety engine.

### Multilingual Support (`English`, `Tamil`, `Tanglish`, `Hindi`, `Hinglish`)
- **Language Detection & Normalization**: `backend/app/innovations/food_intelligence.py` + `backend/app/agent/language.py` identify Tamil script (`[\u0B80-\u0BFF]`), Tanglish markers (`saapadu`, `verkadalai`, `kaaram kammi`, `rupai`, `nimisham`, `saivam`, etc.), Devanagari Hindi (`[\u0900-\u097F]`), Hinglish markers, and English (`en-IN`).
- **Spoken Formatting**: Currency symbols and Markdown (`**`, `` ` ``) are stripped by `clean_spoken_text` (`₹300` -> `300 rupees` / `300 ரூபாய்` / `300 रुपये`) for natural speech synthesis.

### Frontend Hooks & Components
- **`frontend/src/hooks/useVoiceInput.ts`**: Wraps Web Speech API `SpeechRecognition` / `webkitSpeechRecognition` with `en-IN`, `ta-IN`, `hi-IN` language selection, interim transcript preview, clean permission/unsupported fallback messages, and unmount cleanup.
- **`frontend/src/hooks/useVoiceOutput.ts`**: Wraps `window.speechSynthesis` with locale voice matching (`ta-IN`, `hi-IN`, `en-IN`), active speech interruption (`cancel()`), and speaking state tracking.
- **`frontend/src/hooks/useTwiggy.ts`**: Streams SSE `status` (`thinking` / `executing`), early `voice_chunk` playback, progressive `token` typing, `ApprovalCard` confirm/cancel state transitions, and live `CartPanel` synchronization (`refreshCart()`).
- **`frontend/src/components/twiggy/`**: `TwiggyOrb`, `TwiggyAssistant`, `AgentStatus`, `ChatMessages`, `ChatInput`, `VoiceButton`, `FoodCards`, `ApprovalCard`.
- **Browser Capability Note**: Web Speech recognition availability depends on the visitor's browser (Chrome, Edge, Safari) and device microphone access; unsupported browsers display a non-blocking prompt falling back to text input. Future real-time wake-word / full-duplex audio upgrades should connect via a dedicated WebRTC/LiveKit media server rather than browser background tabs.
