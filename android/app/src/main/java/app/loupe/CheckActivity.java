package app.loupe;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/** The "Check now" button. Shows nothing: it only closes the notification shade and starts a check. */
public final class CheckActivity extends Activity {
    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        if (ListenService.running) startService(new Intent(this, ListenService.class).setAction(ListenService.CHECK));
        finish();
    }
}
