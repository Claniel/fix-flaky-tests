package shop;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.net.Socket;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Set;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.TimeUnit;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/** Tests that look suspicious but are fine. The scripts must leave them alone. */
class HealthyTest {
    @Test
    void randomDataWhereAnyValueIsFine() {
        int quantity = ThreadLocalRandom.current().nextInt(1, 6);
        assertEquals(quantity * 10, Shop.total(quantity));
    }

    @Test
    void setComparedAsSet() {
        assertEquals(Set.of("sale", "new"), Shop.labels());
    }

    @Test
    void utc() {
        assertEquals("2026-06-01", Shop.receiptDateUtc(Instant.parse("2026-06-01T23:30:00Z")).toString());
    }

    @Test
    void waitsForTheResult() throws Exception {
        assertEquals("ready", Shop.makeThumbnail().get(60, TimeUnit.SECONDS));
    }

    @Test
    void freePort() throws Exception {
        try (var server = Shop.serve(0); var client = new Socket(server.getInetAddress(), server.getLocalPort())) {
            assertEquals(server.getLocalPort(), client.getPort());
        }
    }

    @Test
    void temporaryFolder(@TempDir Path folder) throws Exception {
        Shop.exportOrders(folder.resolve("orders.csv"), 3);
        assertEquals(3, Files.readAllLines(folder.resolve("orders.csv")).size());
    }

    @ParameterizedTest
    @ValueSource(ints = {1, 2})
    void smallOrders(int quantity) {
        assertEquals(quantity * 10, Shop.total(quantity));
    }
}
