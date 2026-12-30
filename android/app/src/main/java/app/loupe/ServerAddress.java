package app.loupe;

import java.net.URI;

/** Cleans up the server address and refuses unencrypted connections over the internet. */
final class ServerAddress {
    private ServerAddress() {}

    /** Returns the tidy address, or null if it cannot be used. */
    static String clean(String typed) {
        if (typed == null) return null;
        String s = typed.trim();
        if (s.isEmpty()) return null;
        if (!s.contains("://")) s = (isLocal(s.split("[:/]")[0]) ? "http://" : "https://") + s;
        try {
            URI uri = new URI(s);
            String host = uri.getHost(), scheme = uri.getScheme();
            if (host == null || uri.getUserInfo() != null) return null;
            // Screenshots can show private things, so outside your own network only https is allowed.
            if (!"https".equalsIgnoreCase(scheme) && !("http".equalsIgnoreCase(scheme) && isLocal(host))) return null;
            return scheme.toLowerCase() + "://" + host + (uri.getPort() > 0 ? ":" + uri.getPort() : "");
        } catch (Exception e) {
            return null;
        }
    }

    static boolean isLocal(String host) {
        return host.equals("localhost") || host.endsWith(".local")
                || host.matches("(10|127)(\\.\\d{1,3}){3}|192\\.168(\\.\\d{1,3}){2}|172\\.(1[6-9]|2\\d|3[01])(\\.\\d{1,3}){2}");
    }
}
