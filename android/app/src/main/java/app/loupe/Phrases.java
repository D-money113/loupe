package app.loupe;

import java.util.Locale;
import java.util.regex.Pattern;

/** Decides whether something that was heard is a request to check the screen. */
final class Phrases {
    private Phrases() {}

    // "Loupe" is often heard as "loop" or "lube". Everyday questions work without the name.
    private static final Pattern WANTED = Pattern.compile(
            "\\b(is|was) (this|that|it) (video |photo |picture |image |clip )?(real|fake|ai|ai generated|ai made|made by ai|legit)\\b"
            + "|\\b(loupe|loop|lube|loup) check\\b"
            + "|\\bcheck (this|the|my) (video|photo|picture|image|screen|clip)\\b"
            + "|\\breality check\\b");

    static boolean isRequest(String heard) {
        if (heard == null) return false;
        String s = heard.toLowerCase(Locale.ROOT).replaceAll("[^a-z ]", " ").replaceAll("\\s+", " ").trim();
        s = s.replaceAll("\\ba i\\b", "ai");
        return WANTED.matcher(s).find();
    }
}
