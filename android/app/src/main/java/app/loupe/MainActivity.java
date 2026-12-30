package app.loupe;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.media.projection.MediaProjectionConfig;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Bundle;
import android.text.InputType;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.util.ArrayList;
import java.util.List;

/** One screen: the server address and an on/off button. */
public final class MainActivity extends Activity {
    private static final int PERMISSIONS = 1, SCREEN = 2;

    private EditText address, key;
    private TextView problem;
    private Button power;

    static String savedAddress(Context context) {
        return context.getSharedPreferences("loupe", MODE_PRIVATE).getString("server", BuildConfig.SERVER_URL);
    }

    static String savedKey(Context context) {
        return context.getSharedPreferences("loupe", MODE_PRIVATE).getString("key", "");
    }

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        int edge = dp(20);
        page.setPadding(edge, edge, edge, edge);

        page.addView(text("Is it real, or made by AI?", 30, R.color.ink, 0));
        page.addView(text("Turn Loupe on, then open any app. When you see a photo or video, say \u201cIs this real?\u201d", 18, R.color.soft, 12));

        page.addView(text("Server address", 17, R.color.ink, 28));
        address = new EditText(this);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setSingleLine(true);
        address.setHint("https://");
        address.setContentDescription("Server address");
        address.setText(savedAddress(this));
        page.addView(address);
        page.addView(text("Access key, if the server has one", 17, R.color.ink, 16));
        key = new EditText(this);
        key.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
        key.setSingleLine(true);
        key.setContentDescription("Access key");
        key.setText(savedKey(this));
        page.addView(key);
        problem = text("", 17, R.color.gold, 4);
        problem.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        page.addView(problem);

        power = new Button(this);
        power.setAllCaps(false);
        power.setTextSize(18);
        power.setTextColor(getColor(R.color.ink));
        power.setBackgroundTintList(getColorStateList(R.color.action));
        power.setMinHeight(dp(56));
        power.setOnClickListener(v -> toggle());
        LinearLayout.LayoutParams wide = new LinearLayout.LayoutParams(-1, -2);
        wide.topMargin = dp(12);
        page.addView(power, wide);

        page.addView(text("Before you turn it on", 20, R.color.ink, 32));
        page.addView(text("When you ask, Loupe takes up to six pictures of your screen and sends them to the server above. "
                + "They can show anything on the screen, so close private messages first. The server deletes them after the check.\n\n"
                + "While Loupe is on, the microphone stays on and uses battery. Speech is recognised on your phone and is not sent anywhere.\n\n"
                + "Android turns Loupe off when the phone locks on newer versions. Banking and streaming apps show up blank.\n\n"
                + "Results are estimates, not proof.", 17, R.color.soft, 8));

        ScrollView scroll = new ScrollView(this);
        scroll.addView(page);
        scroll.setFitsSystemWindows(false);
        scroll.setOnApplyWindowInsetsListener((v, insets) -> {
            android.graphics.Insets bars = insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.ime());
            v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
            return WindowInsets.CONSUMED;
        });
        setContentView(scroll);
    }

    @Override protected void onResume() {
        super.onResume();
        show(ListenService.running);
    }

    private void show(boolean on) {
        power.setText(on ? "Turn Loupe off" : "Turn Loupe on");
        address.setEnabled(!on);
        key.setEnabled(!on);
    }

    private void toggle() {
        if (ListenService.running) {
            stopService(new Intent(this, ListenService.class));
            show(false);
            return;
        }
        String server = ServerAddress.clean(address.getText().toString());
        if (server == null) {
            problem.setText("Enter your server's full address, starting with https://");
            return;
        }
        String secret = key.getText().toString().trim();
        if (!secret.matches("[!-~]*")) {
            problem.setText("The access key can only contain plain letters, numbers and symbols, without spaces.");
            return;
        }
        problem.setText("");
        address.setText(server);
        getSharedPreferences("loupe", MODE_PRIVATE).edit().putString("server", server).putString("key", secret).apply();

        List<String> ask = new ArrayList<>();
        ask.add(Manifest.permission.RECORD_AUDIO);
        if (Build.VERSION.SDK_INT >= 33) ask.add(Manifest.permission.POST_NOTIFICATIONS);
        ask.removeIf(p -> checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED);
        if (ask.isEmpty()) askForScreen();
        else requestPermissions(ask.toArray(new String[0]), PERMISSIONS);
    }

    @Override public void onRequestPermissionsResult(int code, String[] names, int[] results) {
        super.onRequestPermissionsResult(code, names, results);
        if (code == PERMISSIONS) askForScreen(); // works without them too, with fewer features
    }

    private void askForScreen() {
        MediaProjectionManager manager = getSystemService(MediaProjectionManager.class);
        // Ask for the whole screen, because sharing a single app would miss every other app.
        startActivityForResult(Build.VERSION.SDK_INT >= 34
                ? manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
                : manager.createScreenCaptureIntent(), SCREEN);
    }

    @Override protected void onActivityResult(int code, int result, Intent data) {
        super.onActivityResult(code, result, data);
        if (code != SCREEN) return;
        if (result != RESULT_OK || data == null) {
            problem.setText("Loupe needs screen access to work. Tap the button to try again.");
            return;
        }
        startForegroundService(new Intent(this, ListenService.class).setAction(ListenService.START)
                .putExtra(ListenService.CONSENT_CODE, result).putExtra(ListenService.CONSENT, data));
        show(true);
    }

    private TextView text(String words, int size, int colour, int top) {
        TextView v = new TextView(this);
        v.setText(words);
        v.setTextSize(size);
        v.setTextColor(getColor(colour));
        v.setPadding(0, dp(top), 0, 0);
        return v;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }
}
