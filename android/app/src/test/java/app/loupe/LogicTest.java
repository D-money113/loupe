package app.loupe;

import static org.junit.Assert.*;

import java.util.List;
import org.junit.Test;

public class LogicTest {
    @Test public void hearsRequests() {
        for (String s : List.of("Is this real?", "hey is this video real", "is this A.I.", "is that AI generated",
                "loop check", "please check this video", "check my screen", "Reality check"))
            assertTrue(s, Phrases.isRequest(s));
        for (String s : List.of("", "this is really nice", "is this seat taken", "check please", "a real problem", "air quality"))
            assertFalse(s, Phrases.isRequest(s));
        assertFalse(Phrases.isRequest(null));
    }

    @Test public void cleansAddresses() {
        assertEquals("https://loupe.example.com", ServerAddress.clean(" loupe.example.com/ "));
        assertEquals("http://192.168.1.20:8000", ServerAddress.clean("192.168.1.20:8000"));
        assertEquals("http://10.0.0.2:8000", ServerAddress.clean("http://10.0.0.2:8000/x"));
        for (String s : List.of("", "http://loupe.example.com", "ftp://a.example", "https://u:p@a.example", "http://192.168.1.1.example.com"))
            assertNull(s, ServerAddress.clean(s));
    }

    @Test public void packsFrames() throws Exception {
        byte[] b = Server.pack(List.of(new byte[] {7}, new byte[] {8, 9}));
        assertArrayEquals(new byte[] {'L', 'O', 'U', 'P', 'E', '1', 0, 0, 0, 1, 7, 0, 0, 0, 2, 8, 9}, b);
    }
}
