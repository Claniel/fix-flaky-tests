package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sun.net.httpserver.HttpServer;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class SharedTest {
    // region timing
    @Test
    void thumbnailIsReady() throws Exception {
        var thumbnail = Shop.makeThumbnail();
        assertEquals("ready", thumbnail.get(60, TimeUnit.SECONDS)); // returns as soon as it is done
    }
    // endregion

    // region port
    @Test
    void serverStarts() throws Exception {
        try (var server = Shop.serve(0)) { // the system picks a free port
            Thread.sleep(1200);
            assertTrue(server.getLocalPort() > 0);
        }
    }
    // endregion

    // region file
    @Test
    void export(@TempDir Path folder) throws Exception { // a new folder for every test
        Path path = folder.resolve("orders-export.csv");
        Shop.exportOrders(path, 100);
        assertEquals(100, Files.readAllLines(path).size());
    }
    // endregion

    // region network
    @Test
    void exchangeRateServiceAnswers() throws Exception {
        var service = HttpServer.create(new InetSocketAddress(InetAddress.getLoopbackAddress(), 0), 0);
        service.createContext("/", exchange -> {
            exchange.sendResponseHeaders(200, -1);
            exchange.close();
        });
        service.start();
        try {
            var uri = URI.create("http://127.0.0.1:" + service.getAddress().getPort());
            var connection = (HttpURLConnection) uri.toURL().openConnection();
            assertEquals(200, connection.getResponseCode());
        } finally {
            service.stop(0);
        }
    }
    // endregion
}
