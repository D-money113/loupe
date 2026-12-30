package app.loupe;

import java.io.ByteArrayOutputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.List;
import org.json.JSONObject;

/** Sends screenshots to the Loupe server and reads the answer. */
final class Server {
    static final class Answer {
        final String title, detail, spoken;

        Answer(String title, String detail, String spoken) {
            this.title = title;
            this.detail = detail;
            this.spoken = spoken;
        }
    }

    private Server() {}

    /** "LOUPE1", then each JPEG with its length in front. backend/app/screen.py reads this. */
    static byte[] pack(List<byte[]> jpegs) throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        DataOutputStream out = new DataOutputStream(bytes);
        out.writeBytes("LOUPE1");
        for (byte[] jpeg : jpegs) {
            out.writeInt(jpeg.length);
            out.write(jpeg);
        }
        return bytes.toByteArray();
    }

    static Answer check(String address, String key, List<byte[]> jpegs) {
        HttpURLConnection c = null;
        try {
            byte[] body = pack(jpegs);
            c = (HttpURLConnection) new URL(address + "/api/screen").openConnection();
            c.setRequestMethod("POST");
            c.setConnectTimeout(15_000);
            c.setReadTimeout(60_000);
            c.setDoOutput(true);
            c.setFixedLengthStreamingMode(body.length);
            c.setRequestProperty("Content-Type", "application/octet-stream");
            if (!key.isEmpty()) c.setRequestProperty("Authorization", "Bearer " + key);
            c.getOutputStream().write(body);
            boolean ok = c.getResponseCode() == 200;
            JSONObject json = new JSONObject(read(ok ? c.getInputStream() : c.getErrorStream()));
            if (ok) return new Answer(json.getString("summary"), json.getString("explanation"), json.getString("spoken"));
            JSONObject e = json.getJSONObject("error");
            return new Answer(e.getString("message"), e.optString("hint"), e.getString("message"));
        } catch (IOException e) {
            return new Answer("The server could not be reached", "Check your connection and the server address in Loupe.",
                    "I can't reach the Loupe server.");
        } catch (Exception e) {
            return new Answer("The server sent an unexpected answer", "Check the server address in Loupe.",
                    "The server sent an unexpected answer.");
        } finally {
            if (c != null) c.disconnect();
        }
    }

    private static String read(InputStream in) throws IOException {
        if (in == null) return "";
        try (InputStream s = in) {
            return new String(s.readAllBytes(), StandardCharsets.UTF_8);
        }
    }
}
