package app.loupe;

import android.Manifest;
import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Stays running while Loupe is on: waits for a request, checks the screen, says the answer. */
public final class ListenService extends Service implements Voice.Events {
    static final String START = "app.loupe.START", CHECK = "app.loupe.CHECK", STOP = "app.loupe.STOP";
    static final String CONSENT_CODE = "code", CONSENT = "consent";
    private static final int RUNNING_ID = 1, ANSWER_ID = 2;

    /** Read by MainActivity to show the right button. */
    static volatile boolean running;

    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService background = Executors.newSingleThreadExecutor();
    private NotificationManager notifications;
    private MediaProjection projection;
    private ScreenGrabber grabber;
    private Voice voice;
    private TextToSpeech speech;
    private boolean canSpeak, checking, voiceWorks;
    private String status = "";

    private final BroadcastReceiver screen = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (Intent.ACTION_SCREEN_OFF.equals(intent.getAction())) voice.stop(); // save battery
            else listen();
        }
    };

    @Override public void onCreate() {
        super.onCreate();
        notifications = getSystemService(NotificationManager.class);
        notifications.createNotificationChannel(
                new NotificationChannel("running", "Loupe is on", NotificationManager.IMPORTANCE_LOW));
        notifications.createNotificationChannel(
                new NotificationChannel("answers", "Answers", NotificationManager.IMPORTANCE_HIGH));
        voice = new Voice(this, this);
        speech = new TextToSpeech(this, result -> {
            canSpeak = result == TextToSpeech.SUCCESS;
            if (!canSpeak) return;
            speech.setLanguage(Locale.US);
            speech.setOnUtteranceProgressListener(new UtteranceProgressListener() {
                @Override public void onStart(String id) {}
                @Override public void onDone(String id) { main.post(ListenService.this::listen); }
                @Override public void onError(String id) { main.post(ListenService.this::listen); }
            });
        });
        IntentFilter filter = new IntentFilter(Intent.ACTION_SCREEN_OFF);
        filter.addAction(Intent.ACTION_SCREEN_ON);
        registerReceiver(screen, filter);
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        String action = intent == null ? null : intent.getAction();
        if (START.equals(action) && projection == null) begin(intent);
        else if (CHECK.equals(action) && grabber != null) check(900); // time for the shade to slide away
        else if (STOP.equals(action) || projection == null) stopSelf();
        return START_NOT_STICKY; // the screen permission cannot survive a restart
    }

    private void begin(Intent intent) {
        boolean mic = checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED;
        voiceWorks = mic && Voice.available(this);
        status = voiceWorks ? "Say \"Is this real?\" or tap Check now"
                : mic ? "Voice is not available on this phone. Tap Check now" : "Tap Check now. Voice needs the microphone";
        int types = ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION
                | (voiceWorks ? ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE : 0);
        startForeground(RUNNING_ID, runningNotification(), types); // must come before getMediaProjection
        running = true;

        Intent consent = intent.getParcelableExtra(CONSENT);
        projection = getSystemService(MediaProjectionManager.class)
                .getMediaProjection(intent.getIntExtra(CONSENT_CODE, 0), consent);
        if (projection == null) {
            stopSelf();
            return;
        }
        projection.registerCallback(new MediaProjection.Callback() {
            @Override public void onStop() { // newer Android versions do this whenever the phone locks
                if (!running) return; // the person turned Loupe off, so there is nothing to explain
                answer("Loupe was turned off", "Screen access ended. Android does this when the phone locks. Tap to turn Loupe on again.");
                stopSelf();
            }
        }, main);
        grabber = new ScreenGrabber(this, projection, main);
        listen();
    }

    private void listen() {
        if (running && voiceWorks && !checking && grabber != null) voice.start();
    }

    @Override public void onRequest() {
        check(0);
    }

    @Override public void onUnavailable(String reason) {
        voiceWorks = false;
        status = reason + " Tap Check now instead";
        notifications.notify(RUNNING_ID, runningNotification());
    }

    private void check(long delay) {
        if (checking) return;
        checking = true;
        voice.stop();
        String address = MainActivity.savedAddress(this);
        String key = MainActivity.savedKey(this);
        ScreenGrabber source = grabber;
        main.postDelayed(() -> background.execute(() -> {
            Server.Answer answer;
            try {
                List<byte[]> pictures = source.grab();
                answer = pictures.isEmpty()
                        ? new Server.Answer("The screen could not be captured", "Turn Loupe off and on again.", "I couldn't see the screen.")
                        : Server.check(address, key, pictures);
            } catch (Exception e) {
                answer = new Server.Answer("The screen could not be captured", "Turn Loupe off and on again.", "I couldn't see the screen.");
            }
            Server.Answer done = answer;
            main.post(() -> finish(done));
        }), delay);
    }

    private void finish(Server.Answer result) {
        checking = false;
        if (!running) return;
        answer(result.title, result.detail);
        // Listening starts again after speaking, so Loupe never hears itself.
        if (!canSpeak || speech.speak(result.spoken, TextToSpeech.QUEUE_FLUSH, null, "answer") != TextToSpeech.SUCCESS) listen();
    }

    private PendingIntent open(Class<?> activity) {
        return PendingIntent.getActivity(this, activity.hashCode(),
                new Intent(this, activity).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK), PendingIntent.FLAG_IMMUTABLE);
    }

    private Notification runningNotification() {
        PendingIntent stop = PendingIntent.getService(this, 1,
                new Intent(this, ListenService.class).setAction(STOP), PendingIntent.FLAG_IMMUTABLE);
        return new Notification.Builder(this, "running")
                .setSmallIcon(R.drawable.ic_status)
                .setColor(getColor(R.color.action))
                .setContentTitle("Loupe is on")
                .setContentText(status)
                .setStyle(new Notification.BigTextStyle().bigText(status))
                .setContentIntent(open(MainActivity.class))
                .setOngoing(true)
                .setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
                .addAction(new Notification.Action.Builder(null, "Check now", open(CheckActivity.class)).build())
                .addAction(new Notification.Action.Builder(null, "Turn off", stop).build())
                .build();
    }

    private void answer(String title, String text) {
        notifications.notify(ANSWER_ID, new Notification.Builder(this, "answers")
                .setSmallIcon(R.drawable.ic_status)
                .setColor(getColor(R.color.action))
                .setContentTitle(title)
                .setContentText(text)
                .setStyle(new Notification.BigTextStyle().bigText(text))
                .setContentIntent(open(MainActivity.class))
                .setAutoCancel(true)
                .build());
    }

    @Override public void onDestroy() {
        running = false;
        unregisterReceiver(screen);
        voice.stop();
        speech.shutdown();
        background.shutdownNow();
        if (grabber != null) grabber.close();
        if (projection != null) projection.stop();
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) {
        return null;
    }
}
