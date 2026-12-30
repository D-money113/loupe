package app.loupe;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.speech.RecognitionListener;
import android.speech.RecognizerIntent;
import android.speech.SpeechRecognizer;
import java.util.List;

/**
 * Listens for a request, on the phone only.
 *
 * Android has no wake-word service for ordinary apps, so this restarts the speech
 * recogniser again and again. It uses the on-device recogniser and never falls back
 * to the online one, which would stream everything said nearby to a server.
 */
final class Voice implements RecognitionListener {
    interface Events {
        void onRequest();

        void onUnavailable(String reason);
    }

    private final Context context;
    private final Events events;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable listen = this::listen;
    private SpeechRecognizer recognizer;
    private boolean on;
    private int failures;

    Voice(Context context, Events events) {
        this.context = context;
        this.events = events;
    }

    static boolean available(Context context) {
        return SpeechRecognizer.isOnDeviceRecognitionAvailable(context);
    }

    void start() {
        if (on) return;
        on = true;
        failures = 0;
        again(0);
    }

    void stop() {
        on = false;
        main.removeCallbacks(listen);
        if (recognizer != null) {
            recognizer.destroy();
            recognizer = null;
        }
    }

    private void again(long delay) {
        main.removeCallbacks(listen);
        if (on) main.postDelayed(listen, delay);
    }

    private void listen() {
        if (!on) return;
        if (recognizer == null) {
            recognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(context);
            recognizer.setRecognitionListener(this);
        }
        Intent intent = new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US")
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true);
        recognizer.startListening(intent);
    }

    private boolean heard(Bundle results) {
        List<String> texts = results.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION);
        if (!on || texts == null) return false;
        for (String text : texts) {
            if (Phrases.isRequest(text)) {
                stop(); // the service starts listening again after it has answered
                events.onRequest();
                return true;
            }
        }
        return false;
    }

    @Override public void onPartialResults(Bundle results) {
        heard(results);
    }

    @Override public void onResults(Bundle results) {
        failures = 0;
        if (!heard(results)) again(150);
    }

    @Override public void onError(int error) {
        if (!on) return;
        switch (error) {
            case SpeechRecognizer.ERROR_NO_MATCH:
            case SpeechRecognizer.ERROR_SPEECH_TIMEOUT: // silence, which is normal
                failures = 0;
                again(150);
                return;
            case SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS:
                stop();
                events.onUnavailable("Loupe is not allowed to use the microphone.");
                return;
            case SpeechRecognizer.ERROR_LANGUAGE_NOT_SUPPORTED:
            case SpeechRecognizer.ERROR_LANGUAGE_UNAVAILABLE:
                stop();
                events.onUnavailable("Download English (US) for offline speech recognition in your phone's settings.");
                return;
            default: // busy, or another app has the microphone: wait longer each time
                if (++failures > 8) {
                    stop();
                    events.onUnavailable("Speech recognition keeps stopping on this phone.");
                    return;
                }
                recognizer.destroy();
                recognizer = null;
                again(500L * failures);
        }
    }

    @Override public void onReadyForSpeech(Bundle params) {}
    @Override public void onBeginningOfSpeech() {}
    @Override public void onRmsChanged(float rms) {}
    @Override public void onBufferReceived(byte[] buffer) {}
    @Override public void onEndOfSpeech() {}
    @Override public void onEvent(int type, Bundle params) {}
}
