// Web Speech API (Chrome, Safari on Mac and Android work; iOS Safari can be flaky; Firefox has no
// support). Needs HTTPS (localhost counts).
const recognitionClass = () => window.SpeechRecognition || window.webkitSpeechRecognition;

export const voiceSupported = () => Boolean(recognitionClass());

// Listens for one phrase.
//   onInterim(text)         the phrase so far, while the speaker is still talking
//   onResult(alternatives)  the final phrase, once the recogniser decided it is over
//   onEnd()                 listening stopped (after a result, an error or abort())
// The final result only comes after a pause (about a second): there is no setting to shorten
// it, so callers that want to be quicker act on onInterim and call abort().
export function listen(lang, { onInterim, onResult, onError, onEnd }) {
  const recognition = new (recognitionClass())();
  recognition.lang = lang;
  recognition.interimResults = true;
  recognition.maxAlternatives = 3;
  recognition.onresult = (event) => {
    for (let i = event.resultIndex; i < event.results.length; i++) {
      const result = event.results[i];
      const alternatives = Array.from(result, (alternative) => alternative.transcript);
      if (result.isFinal) onResult(alternatives);
      else onInterim?.(alternatives[0]);
    }
  };
  recognition.onerror = (event) => onError(event.error);
  recognition.onend = onEnd;
  recognition.start();
  return { stop: () => recognition.stop(), abort: () => recognition.abort() };
}
