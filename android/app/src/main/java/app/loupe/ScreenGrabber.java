package app.loupe;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.os.Handler;
import android.view.Display;
import java.io.ByteArrayOutputStream;
import java.nio.ByteBuffer;
import java.util.ArrayList;
import java.util.List;

/**
 * Takes pictures of the screen, only when asked.
 *
 * Android allows one virtual display per consent, so it stays open for the whole
 * session. Between checks it has no surface to draw on, so nothing is captured.
 */
final class ScreenGrabber {
    private static final int FRAMES = 6;
    private static final int GAP_MS = 500;

    private final Display screen;
    private final int density;
    private final VirtualDisplay display;
    private int width, height;

    ScreenGrabber(Context context, MediaProjection projection, Handler handler) {
        screen = context.getSystemService(DisplayManager.class).getDisplay(Display.DEFAULT_DISPLAY);
        density = context.getResources().getDisplayMetrics().densityDpi;
        Point size = size();
        width = size.x;
        height = size.y;
        display = projection.createVirtualDisplay("Loupe", width, height, density,
                DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, null, null, handler);
    }

    /** Runs on a background thread. Returns JPEGs taken over about three seconds. */
    List<byte[]> grab() throws InterruptedException {
        Point size = size();
        if (size.x != width || size.y != height) { // the phone was rotated or unfolded
            width = size.x;
            height = size.y;
            display.resize(width, height, density);
        }
        List<byte[]> jpegs = new ArrayList<>();
        try (ImageReader reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3)) {
            display.setSurface(reader.getSurface());
            try {
                for (int i = 0; i < FRAMES; i++) {
                    Thread.sleep(GAP_MS);
                    try (Image image = reader.acquireLatestImage()) {
                        // Null means nothing on the screen changed since the last picture.
                        if (image != null) jpegs.add(jpeg(image));
                    }
                }
            } finally {
                display.setSurface(null);
            }
        }
        return jpegs;
    }

    void close() {
        display.release();
    }

    private Point size() {
        Point p = new Point();
        screen.getRealSize(p);
        return p;
    }

    private static byte[] jpeg(Image image) {
        Image.Plane plane = image.getPlanes()[0];
        ByteBuffer pixels = plane.getBuffer();
        int w = image.getWidth(), h = image.getHeight();
        int padded = plane.getRowStride() / plane.getPixelStride(); // rows can be wider than the picture
        // The last row may arrive without its padding, so copy into a full-size buffer first.
        ByteBuffer full = ByteBuffer.allocate(padded * h * 4);
        full.put(pixels);
        full.rewind();
        Bitmap raw = Bitmap.createBitmap(padded, h, Bitmap.Config.ARGB_8888);
        raw.copyPixelsFromBuffer(full);
        Bitmap exact = Bitmap.createBitmap(raw, 0, 0, w, h);
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        exact.compress(Bitmap.CompressFormat.JPEG, 95, out); // high quality keeps the traces detectors need
        if (exact != raw) exact.recycle();
        raw.recycle();
        return out.toByteArray();
    }
}
