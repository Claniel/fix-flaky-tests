package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;

class SharedTest {
    // region timing
    @Test
    void thumbnailIsReady() throws Exception {
        var thumbnail = Shop.makeThumbnail();
        Thread.sleep(400);
        assertTrue(thumbnail.isDone());
    }
    // endregion

    // region port
    @Test
    void serverStarts() throws Exception {
        try (var server = Shop.serve(18768)) {
            Thread.sleep(2500); // stands for a few real requests
            assertEquals(18768, server.getLocalPort());
        }
    }
    // endregion

    // region file
    @Test
    void export() throws Exception {
        Path path = Path.of(System.getProperty("java.io.tmpdir"), "orders-export-java.csv");
        Shop.exportOrders(path, 100);
        assertEquals(100, Files.readAllLines(path).size());
        Files.delete(path);
    }
    // endregion

    // region network
    @Test
    void exchangeRateServiceAnswers() throws Exception {
        var connection = (HttpURLConnection) URI.create("http://example.com").toURL().openConnection();
        connection.setConnectTimeout(10_000);
        assertEquals(200, connection.getResponseCode());
    }
    // endregion
}
